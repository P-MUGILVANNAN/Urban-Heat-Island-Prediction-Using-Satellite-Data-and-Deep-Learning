from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.database import SessionLocal, get_db
from backend.app.core.deps import get_current_user, record_audit, require_admin
from backend.app.models import Dataset, PreprocessingJob, StudyArea, User
from ml.preprocessing.pipeline import preprocess_landsat_manifest

router = APIRouter(prefix="/preprocessing", tags=["Preprocessing"])
settings = get_settings()


class StartPreprocessingRequest(BaseModel):
    dataset_id: int
    climate_csv_path: Optional[str] = None
    grid_size: int = 256
    pipeline_version: str = "1.0.0"


def _run_preprocessing_job(job_id: int, dataset_id: int, climate_csv: Optional[str], grid_size: int, pipeline_version: str) -> None:
    db = SessionLocal()
    try:
        job = db.query(PreprocessingJob).filter(PreprocessingJob.id == job_id).first()
        ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
        if not job or not ds:
            return
        area = db.query(StudyArea).filter(StudyArea.id == ds.study_area_id).first()
        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        job.progress_pct = 15.0
        db.commit()

        bbox = (area.min_lon, area.min_lat, area.max_lon, area.max_lat)
        out_dir = settings.data_path / "processed" / f"dataset_{ds.id}"
        c_path = Path(climate_csv) if climate_csv else next((settings.data_path / "raw" / "chennai" / "climate").glob("era5_climate_*.csv"), None)

        meta = preprocess_landsat_manifest(
            manifest_path=Path(ds.file_path),
            bbox_wgs84=bbox,
            output_dir=out_dir,
            climate_csv_path=c_path,
            grid_size=(grid_size, grid_size),
            pipeline_version=pipeline_version,
        )
        job.status = "completed"
        job.progress_pct = 100.0
        job.output_dir = str(out_dir)
        job.quality_report_json = {"scenes_processed": len(meta["scenes"]), "quality_report": meta["quality_report"]}
        job.logs = f"Preprocessed {len(meta['scenes'])} valid scenes into {out_dir}"
        job.completed_at = datetime.now(timezone.utc)
        ds.status = "preprocessed"
        db.commit()
    except Exception as exc:
        if job:
            job.status = "failed"
            job.error_message = str(exc)
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()


@router.post("/start", status_code=status.HTTP_202_ACCEPTED)
def start_preprocessing(
    payload: StartPreprocessingRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    ds = db.query(Dataset).filter(Dataset.id == payload.dataset_id).first()
    if not ds:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    job = PreprocessingJob(
        dataset_id=ds.id,
        pipeline_version=payload.pipeline_version,
        status="pending",
        progress_pct=0.0,
        config_json={"grid_size": payload.grid_size, "climate_csv_path": payload.climate_csv_path},
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    background_tasks.add_task(
        _run_preprocessing_job,
        job.id,
        ds.id,
        payload.climate_csv_path,
        payload.grid_size,
        payload.pipeline_version,
    )
    record_audit(db, admin_user.id, "preprocessing.start", "preprocessing_job", str(job.id), request=request)
    return {"id": job.id, "dataset_id": job.dataset_id, "status": job.status, "progress_pct": job.progress_pct}


@router.get("/jobs")
def list_preprocessing_jobs(
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    jobs = db.query(PreprocessingJob).order_by(PreprocessingJob.created_at.desc()).all()
    return [
        {
            "id": j.id,
            "dataset_id": j.dataset_id,
            "pipeline_version": j.pipeline_version,
            "status": j.status,
            "progress_pct": j.progress_pct,
            "output_dir": j.output_dir,
            "quality_report_json": j.quality_report_json,
            "error_message": j.error_message,
            "created_at": j.created_at,
            "completed_at": j.completed_at,
        }
        for j in jobs
    ]


@router.get("/jobs/{job_id}")
def get_preprocessing_job(
    job_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    job = db.query(PreprocessingJob).filter(PreprocessingJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preprocessing job not found")
    return {
        "id": job.id,
        "dataset_id": job.dataset_id,
        "pipeline_version": job.pipeline_version,
        "status": job.status,
        "progress_pct": job.progress_pct,
        "output_dir": job.output_dir,
        "quality_report_json": job.quality_report_json,
        "logs": job.logs,
        "error_message": job.error_message,
        "created_at": job.created_at,
        "completed_at": job.completed_at,
    }
