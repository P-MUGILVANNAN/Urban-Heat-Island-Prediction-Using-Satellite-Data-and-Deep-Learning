import shutil
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session, joinedload
import torch

from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.deps import record_audit, require_admin
from backend.app.models import (
    AuditLog,
    Dataset,
    FeatureExtractionJob,
    ModelTrainingRun,
    PredictionRequest,
    PreprocessingJob,
    Role,
    SatelliteScene,
    SystemSetting,
    User,
)
from ml.datasets.downloader import check_restricted_credentials

router = APIRouter(prefix="/admin", tags=["Admin"])
settings = get_settings()


class UpdateUserAdminRequest(BaseModel):
    is_active: Optional[bool] = None
    role_name: Optional[str] = None


class UpdateSettingRequest(BaseModel):
    value_json: dict


@router.get("/dashboard")
def admin_dashboard(
    db: Session = Depends(get_db),
    _admin_user: User = Depends(require_admin),
):
    total_users = db.query(User).count()
    total_datasets = db.query(Dataset).count()
    total_scenes = db.query(SatelliteScene).count()
    total_trained_models = db.query(ModelTrainingRun).filter(ModelTrainingRun.status == "completed").count()
    total_predictions = db.query(PredictionRequest).count()

    failed_jobs = (
        db.query(PreprocessingJob).filter(PreprocessingJob.status == "failed").count()
        + db.query(FeatureExtractionJob).filter(FeatureExtractionJob.status == "failed").count()
        + db.query(ModelTrainingRun).filter(ModelTrainingRun.status == "failed").count()
        + db.query(PredictionRequest).filter(PredictionRequest.status == "failed").count()
    )

    recent_logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(15).all()
    return {
        "total_users": total_users,
        "total_datasets": total_datasets,
        "total_satellite_scenes": total_scenes,
        "total_trained_models": total_trained_models,
        "total_predictions": total_predictions,
        "failed_jobs": failed_jobs,
        "recent_activities": [
            {
                "id": l.id,
                "user_id": l.user_id,
                "action": l.action,
                "resource_type": l.resource_type,
                "resource_id": l.resource_id,
                "created_at": l.created_at,
            }
            for l in recent_logs
        ],
    }


@router.get("/users")
def list_users(
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    _admin_user: User = Depends(require_admin),
):
    q = db.query(User).options(joinedload(User.role))
    if search:
        like = f"%{search}%"
        q = q.filter((User.email.ilike(like)) | (User.username.ilike(like)) | (User.full_name.ilike(like)))
    users = q.order_by(User.id.asc()).all()
    return [
        {
            "id": u.id,
            "email": u.email,
            "username": u.username,
            "full_name": u.full_name,
            "role": u.role.name if u.role else "user",
            "is_active": u.is_active,
            "created_at": u.created_at,
            "last_login_at": u.last_login_at,
        }
        for u in users
    ]


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    payload: UpdateUserAdminRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if payload.is_active is not None:
        u.is_active = payload.is_active
    if payload.role_name is not None:
        role = db.query(Role).filter(Role.name == payload.role_name).first()
        if not role:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role name")
        u.role_id = role.id
    db.commit()
    record_audit(db, admin_user.id, "admin.update_user", "user", str(user_id), request=request)
    return {"id": u.id, "is_active": u.is_active}


@router.get("/jobs")
def list_all_jobs(
    db: Session = Depends(get_db),
    _admin_user: User = Depends(require_admin),
):
    prep = db.query(PreprocessingJob).order_by(PreprocessingJob.created_at.desc()).limit(25).all()
    feat = db.query(FeatureExtractionJob).order_by(FeatureExtractionJob.created_at.desc()).limit(25).all()
    train = db.query(ModelTrainingRun).options(joinedload(ModelTrainingRun.model_config)).order_by(ModelTrainingRun.created_at.desc()).limit(25).all()
    return {
        "preprocessing_jobs": [
            {"id": j.id, "dataset_id": j.dataset_id, "status": j.status, "progress_pct": j.progress_pct, "error_message": j.error_message, "created_at": j.created_at}
            for j in prep
        ],
        "feature_jobs": [
            {"id": j.id, "dataset_id": j.dataset_id, "status": j.status, "progress_pct": j.progress_pct, "error_message": j.error_message, "created_at": j.created_at}
            for j in feat
        ],
        "training_runs": [
            {"id": r.id, "model_name": r.model_config.name if r.model_config else "", "version": r.version, "status": r.status, "current_epoch": r.current_epoch, "total_epochs": r.total_epochs, "best_val_loss": r.best_val_loss, "error_message": r.error_message, "created_at": r.created_at}
            for r in train
        ],
    }


@router.get("/system-health")
def system_health(
    db: Session = Depends(get_db),
    _admin_user: User = Depends(require_admin),
):
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    usage = shutil.disk_usage(str(settings.data_path))
    return {
        "database_connected": db_ok,
        "database_dialect": db.bind.dialect.name if db.bind else "unknown",
        "torch_version": torch.__version__,
        "cuda_available": torch.cuda.is_available(),
        "disk_free_gb": round(usage.free / (1024**3), 2),
        "disk_total_gb": round(usage.total / (1024**3), 2),
        "data_sources": check_restricted_credentials(settings),
    }


@router.get("/settings")
def get_settings_list(
    db: Session = Depends(get_db),
    _admin_user: User = Depends(require_admin),
):
    rows = db.query(SystemSetting).order_by(SystemSetting.key.asc()).all()
    return [{"key": r.key, "value_json": r.value_json, "description": r.description, "updated_at": r.updated_at} for r in rows]


@router.patch("/settings/{key}")
def update_setting(
    key: str,
    payload: UpdateSettingRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Setting key not found")
    row.value_json = payload.value_json
    db.commit()
    record_audit(db, admin_user.id, "admin.update_setting", "setting", key, request=request)
    return {"key": row.key, "value_json": row.value_json}
