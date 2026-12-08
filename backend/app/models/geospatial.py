from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.models.types import PostGISGeometry


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class StudyArea(Base):
    __tablename__ = "study_areas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    crs: Mapped[str] = mapped_column(String(32), default="EPSG:4326", nullable=False)
    min_lat: Mapped[float] = mapped_column(Float, nullable=False)
    max_lat: Mapped[float] = mapped_column(Float, nullable=False)
    min_lon: Mapped[float] = mapped_column(Float, nullable=False)
    max_lon: Mapped[float] = mapped_column(Float, nullable=False)
    center_lat: Mapped[float] = mapped_column(Float, nullable=False)
    center_lon: Mapped[float] = mapped_column(Float, nullable=False)
    area_km2: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    boundary_geom: Mapped[Optional[str]] = mapped_column(PostGISGeometry("POLYGON", srid=4326), nullable=True)
    reference_bbox: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    datasets = relationship("Dataset", back_populates="study_area")
    climate_observations = relationship("ClimateObservation", back_populates="study_area")
    geospatial_layers = relationship("GeospatialLayer", back_populates="study_area")
    prediction_requests = relationship("PredictionRequest", back_populates="study_area")


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    study_area_id: Mapped[int] = mapped_column(ForeignKey("study_areas.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False)  # landsat_8, landsat_9, sentinel_2, era5_land, geographical
    dataset_type: Mapped[str] = mapped_column(String(50), nullable=False)  # satellite, weather, geographical
    version: Mapped[str] = mapped_column(String(50), default="1.0.0", nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    checksum_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    file_size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="imported", nullable=False)  # imported, validated, failed, preprocessed
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    observation_start: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    observation_end: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    study_area = relationship("StudyArea", back_populates="datasets")
    satellite_scenes = relationship("SatelliteScene", back_populates="dataset", cascade="all, delete-orphan")
    preprocessing_jobs = relationship("PreprocessingJob", back_populates="dataset")
    feature_jobs = relationship("FeatureExtractionJob", back_populates="dataset")
    feature_sets = relationship("FeatureSet", back_populates="dataset")


class SatelliteScene(Base):
    __tablename__ = "satellite_scenes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"), nullable=False, index=True)
    scene_id: Mapped[str] = mapped_column(String(150), unique=True, nullable=False, index=True)
    satellite: Mapped[str] = mapped_column(String(50), nullable=False)  # Landsat-8, Landsat-9, Sentinel-2
    product_level: Mapped[str] = mapped_column(String(50), nullable=False)  # C2_L2, L2A
    acquisition_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    cloud_cover_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    crs: Mapped[str] = mapped_column(String(32), nullable=False)
    spatial_resolution_m: Mapped[float] = mapped_column(Float, nullable=False)
    bands_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    footprint_geom: Mapped[Optional[str]] = mapped_column(PostGISGeometry("POLYGON", srid=4326), nullable=True)
    qa_passed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    dataset = relationship("Dataset", back_populates="satellite_scenes")


class ClimateObservation(Base):
    __tablename__ = "climate_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    study_area_id: Mapped[int] = mapped_column(ForeignKey("study_areas.id"), nullable=False, index=True)
    dataset_id: Mapped[Optional[int]] = mapped_column(ForeignKey("datasets.id"), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False)  # ERA5-Land, Open-Meteo-ERA5
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    air_temp_c: Mapped[float] = mapped_column(Float, nullable=False)
    relative_humidity_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    wind_speed_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    precipitation_mm: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    solar_radiation_wm2: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    location_geom: Mapped[Optional[str]] = mapped_column(PostGISGeometry("POINT", srid=4326), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    study_area = relationship("StudyArea", back_populates="climate_observations")


class GeospatialLayer(Base):
    __tablename__ = "geospatial_layers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    study_area_id: Mapped[int] = mapped_column(ForeignKey("study_areas.id"), nullable=False, index=True)
    layer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    layer_type: Mapped[str] = mapped_column(String(50), nullable=False)  # boundary, land_cover, water_bodies, elevation, ndvi, ndbi, lst, hotspot
    format: Mapped[str] = mapped_column(String(20), nullable=False)  # GeoJSON, GeoTIFF
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    crs: Mapped[str] = mapped_column(String(32), default="EPSG:4326", nullable=False)
    bounds_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    stats_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    captured_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    study_area = relationship("StudyArea", back_populates="geospatial_layers")
