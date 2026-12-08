from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ModelConfiguration(Base):
    __tablename__ = "model_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    architecture: Mapped[str] = mapped_column(String(50), nullable=False)  # cnn, cnn_lstm, random_forest, persistence
    task_type: Mapped[str] = mapped_column(String(50), nullable=False)  # spatial_estimation, temporal_forecasting
    in_channels: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    sequence_length: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    prediction_horizon_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    hyperparameters_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    is_deployed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    training_runs = relationship("ModelTrainingRun", back_populates="model_config")


class ModelTrainingRun(Base):
    __tablename__ = "model_training_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    model_config_id: Mapped[int] = mapped_column(ForeignKey("model_configurations.id"), nullable=False, index=True)
    feature_set_id: Mapped[int] = mapped_column(ForeignKey("feature_sets.id"), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False, index=True)  # pending, running, completed, failed, cancelled
    device: Mapped[str] = mapped_column(String(30), default="cpu", nullable=False)
    total_epochs: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    current_epoch: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    train_loss: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    val_loss: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    best_val_loss: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    history_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    logs: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    model_config = relationship("ModelConfiguration", back_populates="training_runs")
    checkpoints = relationship("ModelCheckpoint", back_populates="training_run", cascade="all, delete-orphan")
    evaluations = relationship("ModelEvaluation", back_populates="training_run", cascade="all, delete-orphan")


class ModelCheckpoint(Base):
    __tablename__ = "model_checkpoints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    training_run_id: Mapped[int] = mapped_column(ForeignKey("model_training_runs.id"), nullable=False, index=True)
    epoch: Mapped[int] = mapped_column(Integer, nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    checksum_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    val_loss: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_best: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    training_run = relationship("ModelTrainingRun", back_populates="checkpoints")


class ModelEvaluation(Base):
    __tablename__ = "model_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    training_run_id: Mapped[int] = mapped_column(ForeignKey("model_training_runs.id"), nullable=False, index=True)
    split_name: Mapped[str] = mapped_column(String(30), default="test", nullable=False)
    task_type: Mapped[str] = mapped_column(String(50), nullable=False)
    mae: Mapped[float] = mapped_column(Float, nullable=False)
    rmse: Mapped[float] = mapped_column(Float, nullable=False)
    r2_score: Mapped[float] = mapped_column(Float, nullable=False)
    bias_mean_error: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    details_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    is_best_overall: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    training_run = relationship("ModelTrainingRun", back_populates="evaluations")
