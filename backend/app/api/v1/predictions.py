from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
import numpy as np
from pydantic import BaseModel
from pyproj import Transformer
import rasterio
from sqlalchemy.orm import Session, joinedload

from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.deps import get_current_user, record_audit
from backend.app.models import (
    Dataset,
    FeatureSet,
    HotspotRegion,
    ModelCheckpoint,
    ModelConfiguration,
    ModelTrainingRun,
    PredictionRequest,
    PredictionResult,
    StudyArea,
    SystemSetting,
    User,
)
from ml.explainability.explainer import compute_cnn_gradcam, compute_rf_feature_importance
from ml.inference.hotspots import detect_hotspots_from_raster
from ml.inference.predictor import run_lst_prediction

router = APIRouter(prefix="/predictions", tags=["Predictions"])
settings = get_settings()


class CreatePredictionRequest(BaseModel):
    study_area_id: int
    model_config_id: int
    observation_date: Optional[str] = None
    horizon_days: int = 0


@router.post("", status_code=status.HTTP_201_CREATED)
def create_prediction(
    payload: CreatePredictionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    area = db.query(StudyArea).filter(StudyArea.id == payload.study_area_id).first()
    if not area:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study area not found")

    cfg = db.query(ModelConfiguration).filter(ModelConfiguration.id == payload.model_config_id).first()
    if not cfg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model configuration not found")

    if payload.horizon_days > 0 and cfg.architecture != "cnn_lstm":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Forecast horizon > 0 is only supported by CNN-LSTM temporal forecasting, not {cfg.name}.",
        )

    run = (
        db.query(ModelTrainingRun)
        .filter(ModelTrainingRun.model_config_id == cfg.id, ModelTrainingRun.status == "completed")
        .order_by(ModelTrainingRun.completed_at.desc())
        .first()
    )
    if not run:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Model '{cfg.name}' is not trained yet. Train the model in Admin Dashboard first.",
        )

    ckpt = (
        db.query(ModelCheckpoint)
        .filter(ModelCheckpoint.training_run_id == run.id, ModelCheckpoint.is_best.is_(True))
        .first()
    )
    if not ckpt or not Path(ckpt.file_path).exists():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Trained model checkpoint file not found")

    fs = (
        db.query(FeatureSet)
        .join(Dataset, FeatureSet.dataset_id == Dataset.id)
        .filter(Dataset.study_area_id == area.id)
        .order_by(FeatureSet.created_at.desc())
        .first()
    )
    if not fs:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No extracted feature set available for study area")

    feat_meta_path = Path(fs.feature_dir) / "feature_metadata.json"
    feat_npz_path = Path(fs.feature_dir) / "feature_dataset.npz"
    feat_meta = json.loads(feat_meta_path.read_text(encoding="utf-8"))
    dates = feat_meta.get("dates", [])
    if not dates:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No observation dates in feature set")

    scene_idx = -1
    if payload.observation_date:
        matches = [i for i, d in enumerate(dates) if d.startswith(payload.observation_date[:10])]
        if not matches:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Observation date '{payload.observation_date}' not available. Available: {[d[:10] for d in dates]}",
            )
        scene_idx = matches[0]

    obs_dt = datetime.fromisoformat(dates[scene_idx].replace("Z", "+00:00"))
    pred_req = PredictionRequest(
        user_id=current_user.id,
        study_area_id=area.id,
        model_config_id=cfg.id,
        training_run_id=run.id,
        observation_date=obs_dt,
        horizon_days=payload.horizon_days,
        status="running",
    )
    db.add(pred_req)
    db.commit()
    db.refresh(pred_req)

    try:
        out_dir = settings.artifacts_path / "predictions" / f"pred_{pred_req.id}"
        pred_info = run_lst_prediction(
            architecture=cfg.architecture,
            checkpoint_path=Path(ckpt.file_path),
            feature_meta_path=feat_meta_path,
            dataset_npz_path=feat_npz_path,
            out_dir=out_dir,
            scene_index=scene_idx,
            reference_bbox=area.reference_bbox,
            device_str=settings.DEFAULT_DEVICE,
        )

        result = PredictionResult(
            prediction_request_id=pred_req.id,
            model_version=f"{cfg.name}:{run.version}",
            raster_path=pred_info["raster_path"],
            heatmap_png_path=pred_info["heatmap_png_path"],
            mean_lst_c=pred_info["mean_lst_c"],
            min_lst_c=pred_info["min_lst_c"],
            max_lst_c=pred_info["max_lst_c"],
            std_lst_c=pred_info["std_lst_c"],
            reference_lst_c=pred_info["reference_lst_c"],
            uhi_intensity_c=pred_info["uhi_intensity_c"],
            bounds_json=pred_info["bounds_json"],
            metadata_json={
                "legend_min_c": pred_info["legend_min_c"],
                "legend_max_c": pred_info["legend_max_c"],
                "reference_method": pred_info["reference_method"],
                "observation_date": pred_info["observation_date"],
                "grid_shape": pred_info["grid_shape"],
            },
        )
        db.add(result)
        db.flush()

        thresh_setting = db.query(SystemSetting).filter(SystemSetting.key == "hotspot_thresholds").first()
        thresholds = thresh_setting.value_json if thresh_setting else None
        hs_info = detect_hotspots_from_raster(
            Path(pred_info["raster_path"]),
            out_dir / "hotspots",
            thresholds=thresholds,
        )
        for h in hs_info["hotspots"]:
            db.add(
                HotspotRegion(
                    prediction_result_id=result.id,
                    cluster_id=h["cluster_id"],
                    severity=h["severity"],
                    area_km2=h["area_km2"],
                    mean_temp_c=h["mean_temp_c"],
                    max_temp_c=h["max_temp_c"],
                    anomaly_c=h["anomaly_c"],
                    centroid_lat=h["centroid_lat"],
                    centroid_lon=h["centroid_lon"],
                    polygon_geom=h["polygon_geom"],
                    geojson_feature=h["geojson_feature"],
                )
            )

        pred_req.status = "completed"
        pred_req.completed_at = datetime.now(timezone.utc)
        db.commit()
        record_audit(db, current_user.id, "prediction.create", "prediction", str(pred_req.id), request=request)

        return {
            "id": pred_req.id,
            "result_id": result.id,
            "status": pred_req.status,
            "model_version": result.model_version,
            "observation_date": pred_info["observation_date"],
            "mean_lst_c": result.mean_lst_c,
            "min_lst_c": result.min_lst_c,
            "max_lst_c": result.max_lst_c,
            "uhi_intensity_c": result.uhi_intensity_c,
            "hotspot_count": hs_info["hotspot_count"],
            "bounds_json": result.bounds_json,
        }
    except Exception as exc:
        pred_req.status = "failed"
        pred_req.error_message = str(exc)
        pred_req.completed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Prediction failed: {exc}")


@router.get("")
def list_predictions(
    study_area_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(PredictionRequest).options(joinedload(PredictionRequest.result), joinedload(PredictionRequest.study_area))
    if current_user.role.name != "admin":
        q = q.filter(PredictionRequest.user_id == current_user.id)
    if study_area_id is not None:
        q = q.filter(PredictionRequest.study_area_id == study_area_id)
    reqs = q.order_by(PredictionRequest.created_at.desc()).all()
    return [
        {
            "id": r.id,
            "study_area_id": r.study_area_id,
            "study_area_name": r.study_area.name if r.study_area else "",
            "model_config_id": r.model_config_id,
            "observation_date": r.observation_date,
            "horizon_days": r.horizon_days,
            "status": r.status,
            "created_at": r.created_at,
            "result": {
                "id": r.result.id,
                "model_version": r.result.model_version,
                "mean_lst_c": r.result.mean_lst_c,
                "min_lst_c": r.result.min_lst_c,
                "max_lst_c": r.result.max_lst_c,
                "uhi_intensity_c": r.result.uhi_intensity_c,
                "bounds_json": r.result.bounds_json,
                "metadata_json": r.result.metadata_json,
                "hotspot_count": len(r.result.hotspots),
            }
            if r.result
            else None,
        }
        for r in reqs
    ]


@router.get("/{prediction_id}")
def get_prediction(
    prediction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    r = (
        db.query(PredictionRequest)
        .options(joinedload(PredictionRequest.result), joinedload(PredictionRequest.study_area))
        .filter(PredictionRequest.id == prediction_id)
        .first()
    )
    if not r:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction not found")
    if current_user.role.name != "admin" and r.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return {
        "id": r.id,
        "study_area_id": r.study_area_id,
        "study_area_name": r.study_area.name if r.study_area else "",
        "observation_date": r.observation_date,
        "horizon_days": r.horizon_days,
        "status": r.status,
        "error_message": r.error_message,
        "result": {
            "id": r.result.id,
            "model_version": r.result.model_version,
            "mean_lst_c": r.result.mean_lst_c,
            "min_lst_c": r.result.min_lst_c,
            "max_lst_c": r.result.max_lst_c,
            "std_lst_c": r.result.std_lst_c,
            "reference_lst_c": r.result.reference_lst_c,
            "uhi_intensity_c": r.result.uhi_intensity_c,
            "bounds_json": r.result.bounds_json,
            "metadata_json": r.result.metadata_json,
            "hotspot_count": len(r.result.hotspots),
        }
        if r.result
        else None,
    }


@router.get("/{prediction_id}/map")
def get_prediction_map(
    prediction_id: int,
    as_image: bool = False,
    lat: Optional[float] = Query(default=None),
    lon: Optional[float] = Query(default=None),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    r = db.query(PredictionRequest).options(joinedload(PredictionRequest.result)).filter(PredictionRequest.id == prediction_id).first()
    if not r or not r.result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction map not found")

    if lat is not None and lon is not None:
        with rasterio.open(r.result.raster_path) as src:
            transformer = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
            x, y = transformer.transform(lon, lat)
            row, col = src.index(x, y)
            if 0 <= row < src.height and 0 <= col < src.width:
                val = float(src.read(1)[row, col])
                if val < -9000.0:
                    return {"lat": lat, "lon": lon, "lst_c": None, "note": "Cloud-masked or outside valid area"}
                return {"lat": lat, "lon": lon, "lst_c": round(val, 2)}
            return {"lat": lat, "lon": lon, "lst_c": None, "note": "Coordinate outside raster bounds"}

    if as_image and r.result.heatmap_png_path and Path(r.result.heatmap_png_path).exists():
        return FileResponse(r.result.heatmap_png_path, media_type="image/png")

    return {
        "prediction_id": r.id,
        "bounds_json": r.result.bounds_json,
        "legend_min_c": (r.result.metadata_json or {}).get("legend_min_c", r.result.min_lst_c),
        "legend_max_c": (r.result.metadata_json or {}).get("legend_max_c", r.result.max_lst_c),
        "image_url": f"/api/v1/predictions/{r.id}/map?as_image=true",
    }


@router.get("/{prediction_id}/download")
def download_prediction_raster(
    prediction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    r = db.query(PredictionRequest).options(joinedload(PredictionRequest.result)).filter(PredictionRequest.id == prediction_id).first()
    if not r or not r.result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction result not found")
    if current_user.role.name != "admin" and r.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    raster = Path(r.result.raster_path)
    if not raster.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Predicted raster file not found")
    return FileResponse(raster, media_type="image/tiff", filename=f"predicted_lst_{prediction_id}.tif")


@router.get("/{prediction_id}/explain")
def explain_prediction(
    prediction_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    r = db.query(PredictionRequest).filter(PredictionRequest.id == prediction_id).first()
    if not r or not r.training_run_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction training run not found")
    cfg = db.query(ModelConfiguration).filter(ModelConfiguration.id == r.model_config_id).first()
    ckpt = db.query(ModelCheckpoint).filter(ModelCheckpoint.training_run_id == r.training_run_id, ModelCheckpoint.is_best.is_(True)).first()
    if not cfg or not ckpt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Checkpoint not found")

    if cfg.architecture == "random_forest":
        return compute_rf_feature_importance(Path(ckpt.file_path))

    if cfg.architecture == "cnn":
        run = db.query(ModelTrainingRun).filter(ModelTrainingRun.id == r.training_run_id).first()
        fs = db.query(FeatureSet).filter(FeatureSet.id == run.feature_set_id).first()
        data = np.load(Path(fs.feature_dir) / "feature_dataset.npz")
        cam = compute_cnn_gradcam(Path(ckpt.file_path), data["X"][-1])
        return {
            "method": "grad_cam_bottleneck",
            "cam_shape": list(cam.shape),
            "mean_activation": round(float(cam.mean()), 4),
            "max_activation": round(float(cam.max()), 4),
            "cam_grid": [[round(float(v), 3) for v in row] for row in cam[::2, ::2]],
        }

    return {"method": "temporal_lstm_attribution", "note": "Sequence-level spatial-temporal model"}
