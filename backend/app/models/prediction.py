from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.models.types import PostGISGeometry


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PredictionRequest(Base):
    __tablename__ = "prediction_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    study_area_id: Mapped[int] = mapped_column(ForeignKey("study_areas.id"), nullable=False, index=True)
    model_config_id: Mapped[int] = mapped_column(ForeignKey("model_configurations.id"), nullable=False, index=True)
    training_run_id: Mapped[Optional[int]] = mapped_column(ForeignKey("model_training_runs.id"), nullable=True)
    observation_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    horizon_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False, index=True)  # pending, running, completed, failed
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="prediction_requests")
    study_area = relationship("StudyArea", back_populates="prediction_requests")
    result = relationship("PredictionResult", back_populates="request", uselist=False, cascade="all, delete-orphan")


class PredictionResult(Base):
    __tablename__ = "prediction_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    prediction_request_id: Mapped[int] = mapped_column(ForeignKey("prediction_requests.id"), unique=True, nullable=False, index=True)
    model_version: Mapped[str] = mapped_column(String(50), nullable=False)
    raster_path: Mapped[str] = mapped_column(String(500), nullable=False)
    heatmap_png_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    mean_lst_c: Mapped[float] = mapped_column(Float, nullable=False)
    min_lst_c: Mapped[float] = mapped_column(Float, nullable=False)
    max_lst_c: Mapped[float] = mapped_column(Float, nullable=False)
    std_lst_c: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reference_lst_c: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    uhi_intensity_c: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bounds_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    request = relationship("PredictionRequest", back_populates="result")
    hotspots = relationship("HotspotRegion", back_populates="prediction_result", cascade="all, delete-orphan")


class HotspotRegion(Base):
    __tablename__ = "hotspot_regions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    prediction_result_id: Mapped[int] = mapped_column(ForeignKey("prediction_results.id"), nullable=False, index=True)
    cluster_id: Mapped[int] = mapped_column(Integer, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # Low, Moderate, High, Severe
    area_km2: Mapped[float] = mapped_column(Float, nullable=False)
    mean_temp_c: Mapped[float] = mapped_column(Float, nullable=False)
    max_temp_c: Mapped[float] = mapped_column(Float, nullable=False)
    anomaly_c: Mapped[float] = mapped_column(Float, nullable=False)
    centroid_lat: Mapped[float] = mapped_column(Float, nullable=False)
    centroid_lon: Mapped[float] = mapped_column(Float, nullable=False)
    polygon_geom: Mapped[Optional[str]] = mapped_column(PostGISGeometry("POLYGON", srid=4326), nullable=True)
    geojson_feature: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    prediction_result = relationship("PredictionResult", back_populates="hotspots")


class GeneratedReport(Base):
    __tablename__ = "generated_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    study_area_id: Mapped[int] = mapped_column(ForeignKey("study_areas.id"), nullable=False)
    prediction_result_id: Mapped[Optional[int]] = mapped_column(ForeignKey("prediction_results.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    report_format: Mapped[str] = mapped_column(String(20), nullable=False)  # pdf, csv, geojson
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user = relationship("User", back_populates="generated_reports")
