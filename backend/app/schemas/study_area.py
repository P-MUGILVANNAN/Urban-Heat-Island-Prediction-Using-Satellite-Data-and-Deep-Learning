from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class StudyAreaCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    country: str = Field(min_length=2, max_length=100)
    crs: str = "EPSG:4326"
    min_lat: float = Field(ge=-90.0, le=90.0)
    max_lat: float = Field(ge=-90.0, le=90.0)
    min_lon: float = Field(ge=-180.0, le=180.0)
    max_lon: float = Field(ge=-180.0, le=180.0)
    area_km2: Optional[float] = Field(default=None, gt=0)
    reference_bbox: Optional[dict] = None
    description: Optional[str] = None


class StudyAreaUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    min_lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    max_lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    min_lon: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    max_lon: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    reference_bbox: Optional[dict] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None


class StudyAreaOut(BaseModel):
    id: int
    name: str
    city: str
    state: str
    country: str
    crs: str
    min_lat: float
    max_lat: float
    min_lon: float
    max_lon: float
    center_lat: float
    center_lon: float
    area_km2: Optional[float] = None
    reference_bbox: Optional[dict] = None
    description: Optional[str] = None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}
