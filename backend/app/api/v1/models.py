from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import threading

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from backend.app.core.config import get_settings
from backend.app.core.database import SessionLocal, get_db
from backend.app.core.deps import get_current_user, record_audit, require_admin
from backend.app.models import (
    FeatureSet,
    ModelCheckpoint,
    ModelConfiguration,
    ModelEvaluation,
    ModelTrainingRun,
    User,
)
from ml.evaluation.evaluator import evaluate_checkpoint
from ml.training.trainer import train_baseline_model, train_cnn_lstm_model, train_cnn_model

router = APIRouter(prefix="/models", tags=["Models"])
settings = get_settings()
_cancel_flags: dict[int, threading.Event] = {}


class TrainModelRequest(BaseModel):
    model_config_id: int
    feature_set_id: int
    epochs: int = Field(default=25, ge=1, le=200)
    batch_size: int = Field(default=8, ge=1, le=64)
    learning_rate: float = Field(default=0.005, gt=0.0, le=0.5)
    sequence_length: int = Field(default=3, ge=1, le=12)
    device: str = "auto"


class EvaluateRequest(BaseModel):
    feature_set_id: Optional[int] = None


def _run_training_task(run_id: int, payload: TrainModelRequest) -> None:
    db = SessionLocal()
    cancel_evt = _cancel_flags.setdefault(run_id, threading.Event())
    try:
        run = db.query(ModelTrainingRun).filter(ModelTrainingRun.id == run_id).first()
        cfg = db.query(ModelConfiguration).filter(ModelConfiguration.id == payload.model_config_id).first()
        fs = db.query(FeatureSet).filter(FeatureSet.id == payload.feature_set_id).first()
        if not run or not cfg or not fs:
            return

        run.status = "running"
        run.started_at = datetime.now(timezone.utc)
        db.commit()

        npz_path = Path(fs.feature_dir) / "feature_dataset.npz"
        ckpt_dir = settings.artifacts_path / "models" / f"run_{run.id}_{cfg.architecture}"

        def progress_cb(epoch: int, tr_loss: float, val_loss: float) -> bool:
            r = db.query(ModelTrainingRun).filter(ModelTrainingRun.id == run_id).first()
            if r:
                r.current_epoch = epoch
                r.train_loss = round(tr_loss, 4)
                r.val_loss = round(val_loss, 4)
                if r.best_val_loss is None or val_loss < r.best_val_loss:
                    r.best_val_loss = round(val_loss, 4)
                db.commit()
            return not cancel_evt.is_set()

        if cfg.architecture == "random_forest":
            hp = cfg.hyperparameters_json or {}
            res = train_baseline_model(
                npz_path,
                ckpt_dir,
                n_estimators=int(hp.get("n_estimators", 100)),
                max_depth=int(hp.get("max_depth", 16)),
                seed=settings.RANDOM_SEED,
            )
        elif cfg.architecture == "cnn":
            res = train_cnn_model(
                npz_path,
                ckpt_dir,
                epochs=payload.epochs,
                batch_size=payload.batch_size,
                learning_rate=payload.learning_rate,
                device_str=payload.device,
                seed=settings.RANDOM_SEED,
                progress_cb=progress_cb,
            )
        elif cfg.architecture == "cnn_lstm":
            res = train_cnn_lstm_model(
                npz_path,
                ckpt_dir,
                sequence_length=payload.sequence_length,
                epochs=payload.epochs,
                batch_size=payload.batch_size,
                learning_rate=payload.learning_rate,
                device_str=payload.device,
                seed=settings.RANDOM_SEED,
                progress_cb=progress_cb,
            )
        else:
            raise ValueError(f"Unsupported architecture: {cfg.architecture}")

        run.status = "cancelled" if cancel_evt.is_set() else "completed"
        run.device = res["device"]
        run.current_epoch = res["epochs_completed"]
        run.train_loss = res["train_loss"]
        run.val_loss = res["val_loss"]
        run.best_val_loss = res["best_val_loss"]
        run.history_json = res["history"]
        run.logs = f"Completed {res['epochs_completed']} epochs on {res['device']}. Best val_loss={res['best_val_loss']}"
        run.completed_at = datetime.now(timezone.utc)

        db.add(
            ModelCheckpoint(
                training_run_id=run.id,
                epoch=res["epochs_completed"],
                file_path=res["best_checkpoint_path"],
                checksum_sha256=res["checksum_sha256"],
                val_loss=res["best_val_loss"],
                is_best=True,
            )
        )
        db.commit()
    except Exception as exc:
        if run:
            run.status = "failed"
            run.error_message = str(exc)
            run.completed_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        _cancel_flags.pop(run_id, None)
        db.close()


@router.get("")
def list_models(
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    configs = db.query(ModelConfiguration).order_by(ModelConfiguration.id.asc()).all()
    out = []
    for cfg in configs:
        latest_run = (
            db.query(ModelTrainingRun)
            .filter(ModelTrainingRun.model_config_id == cfg.id)
            .order_by(ModelTrainingRun.created_at.desc())
            .first()
        )
        latest_eval = None
        if latest_run:
            latest_eval = (
                db.query(ModelEvaluation)
                .filter(ModelEvaluation.training_run_id == latest_run.id)
                .order_by(ModelEvaluation.evaluated_at.desc())
                .first()
            )
        out.append(
            {
                "id": cfg.id,
                "name": cfg.name,
                "architecture": cfg.architecture,
                "task_type": cfg.task_type,
                "in_channels": cfg.in_channels,
                "sequence_length": cfg.sequence_length,
                "prediction_horizon_days": cfg.prediction_horizon_days,
                "hyperparameters_json": cfg.hyperparameters_json,
                "is_deployed": cfg.is_deployed,
                "latest_run": {
                    "id": latest_run.id,
                    "version": latest_run.version,
                    "status": latest_run.status,
                    "best_val_loss": latest_run.best_val_loss,
                    "current_epoch": latest_run.current_epoch,
                    "total_epochs": latest_run.total_epochs,
                    "completed_at": latest_run.completed_at,
                }
                if latest_run
                else None,
                "latest_evaluation": {
                    "mae": latest_eval.mae,
                    "rmse": latest_eval.rmse,
                    "r2_score": latest_eval.r2_score,
                    "bias_mean_error": latest_eval.bias_mean_error,
                    "is_best_overall": latest_eval.is_best_overall,
                }
                if latest_eval
                else None,
            }
        )
    return out


@router.post("/train", status_code=status.HTTP_202_ACCEPTED)
def start_training(
    payload: TrainModelRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    cfg = db.query(ModelConfiguration).filter(ModelConfiguration.id == payload.model_config_id).first()
    if not cfg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model configuration not found")
    fs = db.query(FeatureSet).filter(FeatureSet.id == payload.feature_set_id).first()
    if not fs:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feature set not found")

    version = f"v{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    run = ModelTrainingRun(
        model_config_id=cfg.id,
        feature_set_id=fs.id,
        version=version,
        status="pending",
        total_epochs=1 if cfg.architecture == "random_forest" else payload.epochs,
        current_epoch=0,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    background_tasks.add_task(_run_training_task, run.id, payload)
    record_audit(db, admin_user.id, "model.train", "training_run", str(run.id), request=request)
    return {"id": run.id, "version": run.version, "status": run.status, "architecture": cfg.architecture}


@router.get("/training/{run_id}")
def get_training_status(
    run_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    run = (
        db.query(ModelTrainingRun)
        .options(joinedload(ModelTrainingRun.model_config), joinedload(ModelTrainingRun.checkpoints))
        .filter(ModelTrainingRun.id == run_id)
        .first()
    )
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training run not found")
    return {
        "id": run.id,
        "model_name": run.model_config.name,
        "architecture": run.model_config.architecture,
        "version": run.version,
        "status": run.status,
        "device": run.device,
        "total_epochs": run.total_epochs,
        "current_epoch": run.current_epoch,
        "train_loss": run.train_loss,
        "val_loss": run.val_loss,
        "best_val_loss": run.best_val_loss,
        "history_json": run.history_json,
        "logs": run.logs,
        "error_message": run.error_message,
        "checkpoints": [{"id": c.id, "file_path": c.file_path, "val_loss": c.val_loss, "is_best": c.is_best} for c in run.checkpoints],
        "started_at": run.started_at,
        "completed_at": run.completed_at,
    }


@router.post("/training/{run_id}/cancel")
def cancel_training(
    run_id: int,
    db: Session = Depends(get_db),
    _admin_user: User = Depends(require_admin),
):
    if run_id in _cancel_flags:
        _cancel_flags[run_id].set()
        return {"id": run_id, "message": "Cancellation requested"}
    run = db.query(ModelTrainingRun).filter(ModelTrainingRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training run not found")
    return {"id": run_id, "status": run.status}


@router.post("/evaluate")
def evaluate_models(
    payload: EvaluateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    configs = db.query(ModelConfiguration).all()
    evaluated = []
    for cfg in configs:
        run = (
            db.query(ModelTrainingRun)
            .filter(ModelTrainingRun.model_config_id == cfg.id, ModelTrainingRun.status == "completed")
            .order_by(ModelTrainingRun.completed_at.desc())
            .first()
        )
        if not run:
            continue
        ckpt = (
            db.query(ModelCheckpoint)
            .filter(ModelCheckpoint.training_run_id == run.id, ModelCheckpoint.is_best.is_(True))
            .first()
        )
        fs_id = payload.feature_set_id or run.feature_set_id
        fs = db.query(FeatureSet).filter(FeatureSet.id == fs_id).first()
        if not ckpt or not fs:
            continue
        npz_path = Path(fs.feature_dir) / "feature_dataset.npz"
        metrics = evaluate_checkpoint(cfg.architecture, Path(ckpt.file_path), npz_path, device_str=settings.DEFAULT_DEVICE)

        ev = ModelEvaluation(
            training_run_id=run.id,
            split_name="test",
            task_type=metrics["task_type"],
            mae=metrics["mae"],
            rmse=metrics["rmse"],
            r2_score=metrics["r2_score"],
            bias_mean_error=metrics["bias_mean_error"],
            sample_count=metrics["sample_count"],
            details_json=metrics["details"],
            is_best_overall=False,
        )
        db.add(ev)
        db.flush()
        evaluated.append((ev, cfg.name, cfg.architecture))

    if evaluated:
        # Primary metric: lowest RMSE
        best_ev, _, _ = min(evaluated, key=lambda x: x[0].rmse)
        best_ev.is_best_overall = True
    db.commit()
    record_audit(db, admin_user.id, "model.evaluate", "evaluation", str(len(evaluated)), request=request)
    return {
        "evaluated_count": len(evaluated),
        "results": [
            {
                "model_name": name,
                "architecture": arch,
                "mae": ev.mae,
                "rmse": ev.rmse,
                "r2_score": ev.r2_score,
                "is_best_overall": ev.is_best_overall,
            }
            for ev, name, arch in evaluated
        ],
    }


@router.get("/comparison")
def get_model_comparison(
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    configs = db.query(ModelConfiguration).order_by(ModelConfiguration.id.asc()).all()
    rows = []
    for cfg in configs:
        run = (
            db.query(ModelTrainingRun)
            .filter(ModelTrainingRun.model_config_id == cfg.id, ModelTrainingRun.status == "completed")
            .order_by(ModelTrainingRun.completed_at.desc())
            .first()
        )
        if not run:
            rows.append(
                {
                    "model_config_id": cfg.id,
                    "model_name": cfg.name,
                    "architecture": cfg.architecture,
                    "task_type": cfg.task_type,
                    "status": "Not Trained",
                    "mae": None,
                    "rmse": None,
                    "r2_score": None,
                    "bias_mean_error": None,
                    "is_best_overall": False,
                    "is_deployed": cfg.is_deployed,
                    "details_json": None,
                    "history_json": None,
                }
            )
            continue

        ev = (
            db.query(ModelEvaluation)
            .filter(ModelEvaluation.training_run_id == run.id)
            .order_by(ModelEvaluation.evaluated_at.desc())
            .first()
        )
        if not ev:
            rows.append(
                {
                    "model_config_id": cfg.id,
                    "model_name": cfg.name,
                    "architecture": cfg.architecture,
                    "task_type": cfg.task_type,
                    "status": "Not Evaluated",
                    "mae": None,
                    "rmse": None,
                    "r2_score": None,
                    "bias_mean_error": None,
                    "is_best_overall": False,
                    "is_deployed": cfg.is_deployed,
                    "details_json": None,
                    "history_json": run.history_json,
                }
            )
            continue

        rows.append(
            {
                "model_config_id": cfg.id,
                "model_name": cfg.name,
                "architecture": cfg.architecture,
                "task_type": ev.task_type,
                "status": "Evaluated",
                "mae": ev.mae,
                "rmse": ev.rmse,
                "r2_score": ev.r2_score,
                "bias_mean_error": ev.bias_mean_error,
                "sample_count": ev.sample_count,
                "is_best_overall": ev.is_best_overall,
                "is_deployed": cfg.is_deployed,
                "details_json": ev.details_json,
                "history_json": run.history_json,
                "version": run.version,
            }
        )
    return {"primary_metric": "rmse", "models": rows}


@router.post("/{config_id}/deploy")
def deploy_model(
    config_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    cfg = db.query(ModelConfiguration).filter(ModelConfiguration.id == config_id).first()
    if not cfg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model configuration not found")
    db.query(ModelConfiguration).update({ModelConfiguration.is_deployed: False})
    cfg.is_deployed = True
    db.commit()
    record_audit(db, admin_user.id, "model.deploy", "model_config", str(config_id), request=request)
    return {"id": cfg.id, "name": cfg.name, "is_deployed": True}
