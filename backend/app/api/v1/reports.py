import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.deps import get_current_user, record_audit
from backend.app.models import (
    Dataset,
    FeatureSet,
    GeneratedReport,
    HotspotRegion,
    ModelConfiguration,
    ModelEvaluation,
    ModelTrainingRun,
    PredictionRequest,
    StudyArea,
    User,
)
from ml.evaluation.reporter import generate_csv_report, generate_pdf_report

router = APIRouter(prefix="/reports", tags=["Reports"])
settings = get_settings()


class GenerateReportRequest(BaseModel):
    study_area_id: int
    prediction_id: Optional[int] = None
    report_format: str = "pdf"  # pdf, csv, geojson
    title: Optional[str] = None


@router.get("")
def list_reports(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(GeneratedReport)
    if current_user.role.name != "admin":
        q = q.filter(GeneratedReport.user_id == current_user.id)
    reports = q.order_by(GeneratedReport.created_at.desc()).all()
    return [
        {
            "id": r.id,
            "study_area_id": r.study_area_id,
            "prediction_result_id": r.prediction_result_id,
            "title": r.title,
            "report_format": r.report_format,
            "created_at": r.created_at,
        }
        for r in reports
    ]


@router.post("/generate", status_code=status.HTTP_201_CREATED)
def generate_report(
    payload: GenerateReportRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    fmt = payload.report_format.lower()
    if fmt not in ("pdf", "csv", "geojson"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Format must be pdf, csv, or geojson")

    area = db.query(StudyArea).filter(StudyArea.id == payload.study_area_id).first()
    if not area:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study area not found")

    pred_req = None
    if payload.prediction_id:
        pred_req = (
            db.query(PredictionRequest)
            .options(joinedload(PredictionRequest.result))
            .filter(PredictionRequest.id == payload.prediction_id)
            .first()
        )
    else:
        pred_req = (
            db.query(PredictionRequest)
            .options(joinedload(PredictionRequest.result))
            .filter(PredictionRequest.study_area_id == area.id, PredictionRequest.status == "completed")
            .order_by(PredictionRequest.created_at.desc())
            .first()
        )

    pred_summary = None
    hotspots = []
    heatmap_png = None
    pred_result_id = None
    if pred_req and pred_req.result:
        res = pred_req.result
        pred_result_id = res.id
        heatmap_png = Path(res.heatmap_png_path) if res.heatmap_png_path else None
        pred_summary = {
            "study_area": area.name,
            "observation_date": str(pred_req.observation_date),
            "model_version": res.model_version,
            "mean_lst_c": res.mean_lst_c,
            "min_lst_c": res.min_lst_c,
            "max_lst_c": res.max_lst_c,
            "reference_lst_c": res.reference_lst_c,
            "uhi_intensity_c": res.uhi_intensity_c,
        }
        hs_rows = db.query(HotspotRegion).filter(HotspotRegion.prediction_result_id == res.id).all()
        hotspots = [
            {
                "cluster_id": h.cluster_id,
                "severity": h.severity,
                "area_km2": h.area_km2,
                "mean_temp_c": h.mean_temp_c,
                "max_temp_c": h.max_temp_c,
                "anomaly_c": h.anomaly_c,
                "centroid_lat": h.centroid_lat,
                "centroid_lon": h.centroid_lon,
                "geojson_feature": h.geojson_feature,
            }
            for h in hs_rows
        ]

    title = payload.title or f"Urban Heat Island Research Report - {area.city}"
    reports_dir = settings.artifacts_path / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    ts = int(pred_req.id if pred_req else 0)
    out_file = reports_dir / f"uhi_report_area{area.id}_pred{ts}_{current_user.id}_{len(db.query(GeneratedReport).all()) + 1}.{fmt}"

    if fmt == "csv":
        generate_csv_report(out_file, pred_summary or {"study_area": area.name}, hotspots)
    elif fmt == "geojson":
        fc = {"type": "FeatureCollection", "features": [h["geojson_feature"] for h in hotspots]}
        out_file.write_text(json.dumps(fc, indent=2), encoding="utf-8")
    else:
        evals = []
        for cfg in db.query(ModelConfiguration).all():
            run = (
                db.query(ModelTrainingRun)
                .filter(ModelTrainingRun.model_config_id == cfg.id, ModelTrainingRun.status == "completed")
                .order_by(ModelTrainingRun.completed_at.desc())
                .first()
            )
            ev = (
                db.query(ModelEvaluation)
                .filter(ModelEvaluation.training_run_id == run.id)
                .order_by(ModelEvaluation.evaluated_at.desc())
                .first()
                if run
                else None
            )
            evals.append(
                {
                    "model_name": cfg.name,
                    "task_type": cfg.task_type,
                    "mae": ev.mae if ev else "Not Evaluated",
                    "rmse": ev.rmse if ev else "Not Evaluated",
                    "r2_score": ev.r2_score if ev else "Not Evaluated",
                    "sample_count": ev.sample_count if ev else "-",
                }
            )

        fs = (
            db.query(FeatureSet)
            .join(Dataset, FeatureSet.dataset_id == Dataset.id)
            .filter(Dataset.study_area_id == area.id)
            .order_by(FeatureSet.created_at.desc())
            .first()
        )
        feat_stats = None
        if fs and fs.stats_json and fs.stats_json.get("scenes"):
            feat_stats = fs.stats_json["scenes"][-1].get("stats")

        generate_pdf_report(
            out_path=out_file,
            title=title,
            study_area={
                "name": area.name,
                "city": area.city,
                "state": area.state,
                "country": area.country,
                "crs": area.crs,
                "min_lat": area.min_lat,
                "max_lat": area.max_lat,
                "min_lon": area.min_lon,
                "max_lon": area.max_lon,
            },
            prediction_summary=pred_summary,
            evaluations=evals,
            hotspots=hotspots,
            feature_stats=feat_stats,
            heatmap_png_path=heatmap_png,
        )

    rep = GeneratedReport(
        user_id=current_user.id,
        study_area_id=area.id,
        prediction_result_id=pred_result_id,
        title=title,
        report_format=fmt,
        file_path=str(out_file),
    )
    db.add(rep)
    db.commit()
    db.refresh(rep)
    record_audit(db, current_user.id, "report.generate", "report", str(rep.id), request=request)
    return {"id": rep.id, "title": rep.title, "report_format": rep.report_format, "download_url": f"/api/v1/reports/{rep.id}/download"}


@router.get("/{report_id}")
def get_report(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rep = db.query(GeneratedReport).filter(GeneratedReport.id == report_id).first()
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    if current_user.role.name != "admin" and rep.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return {
        "id": rep.id,
        "title": rep.title,
        "report_format": rep.report_format,
        "created_at": rep.created_at,
        "download_url": f"/api/v1/reports/{rep.id}/download",
    }


@router.get("/{report_id}/download")
def download_report(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rep = db.query(GeneratedReport).filter(GeneratedReport.id == report_id).first()
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    if current_user.role.name != "admin" and rep.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    p = Path(rep.file_path)
    if not p.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report file missing on disk")
    media_map = {"pdf": "application/pdf", "csv": "text/csv", "geojson": "application/geo+json"}
    return FileResponse(p, media_type=media_map.get(rep.report_format, "application/octet-stream"), filename=p.name)
