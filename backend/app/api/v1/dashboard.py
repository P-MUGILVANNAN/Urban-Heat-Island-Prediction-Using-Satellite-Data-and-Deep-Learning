from typing import Optional
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.deps import get_current_user
from backend.app.models import (
    ClimateObservation,
    Dataset,
    FeatureSet,
    HotspotRegion,
    PredictionRequest,
    PredictionResult,
    SatelliteScene,
    StudyArea,
    User,
)

router = APIRouter(prefix="/dashboard", tags=["User Dashboard"])


@router.get("/overview")
def get_user_overview(
    study_area_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    area = (
        db.query(StudyArea).filter(StudyArea.id == study_area_id).first()
        if study_area_id
        else db.query(StudyArea).filter(StudyArea.is_active.is_(True)).order_by(StudyArea.id.asc()).first()
    )
    if not area:
        return {"study_area": None, "has_data": False}

    latest_scene = (
        db.query(SatelliteScene)
        .join(Dataset, SatelliteScene.dataset_id == Dataset.id)
        .filter(Dataset.study_area_id == area.id)
        .order_by(SatelliteScene.acquisition_date.desc())
        .first()
    )
    latest_fs = (
        db.query(FeatureSet)
        .join(Dataset, FeatureSet.dataset_id == Dataset.id)
        .filter(Dataset.study_area_id == area.id)
        .order_by(FeatureSet.created_at.desc())
        .first()
    )
    latest_pred = (
        db.query(PredictionRequest)
        .filter(PredictionRequest.study_area_id == area.id, PredictionRequest.status == "completed")
        .order_by(PredictionRequest.created_at.desc())
        .first()
    )
    latest_result = (
        db.query(PredictionResult).filter(PredictionResult.prediction_request_id == latest_pred.id).first()
        if latest_pred
        else None
    )
    hotspot_count = (
        db.query(HotspotRegion).filter(HotspotRegion.prediction_result_id == latest_result.id).count()
        if latest_result
        else 0
    )

    climate_rows = (
        db.query(ClimateObservation)
        .filter(ClimateObservation.study_area_id == area.id)
        .order_by(ClimateObservation.observed_at.desc())
        .limit(30)
        .all()
    )

    scene_stats = None
    if latest_fs and latest_fs.stats_json and latest_fs.stats_json.get("scenes"):
        scene_stats = latest_fs.stats_json["scenes"][-1].get("stats")

    return {
        "study_area": {
            "id": area.id,
            "name": area.name,
            "city": area.city,
            "state": area.state,
            "country": area.country,
            "center_lat": area.center_lat,
            "center_lon": area.center_lon,
            "min_lat": area.min_lat,
            "max_lat": area.max_lat,
            "min_lon": area.min_lon,
            "max_lon": area.max_lon,
        },
        "latest_observation": {
            "scene_id": latest_scene.scene_id,
            "satellite": latest_scene.satellite,
            "acquisition_date": latest_scene.acquisition_date,
            "cloud_cover_pct": latest_scene.cloud_cover_pct,
        }
        if latest_scene
        else None,
        "temperature_summary": {
            "mean_lst_c": latest_result.mean_lst_c if latest_result else (scene_stats or {}).get("lst_mean_c"),
            "min_lst_c": latest_result.min_lst_c if latest_result else (scene_stats or {}).get("lst_min_c"),
            "max_lst_c": latest_result.max_lst_c if latest_result else (scene_stats or {}).get("lst_max_c"),
            "uhi_intensity_c": latest_result.uhi_intensity_c if latest_result else None,
        },
        "detected_hotspots": hotspot_count,
        "latest_prediction": {
            "id": latest_pred.id,
            "status": latest_pred.status,
            "model_version": latest_result.model_version if latest_result else None,
            "created_at": latest_pred.created_at,
        }
        if latest_pred
        else None,
        "climate_trend": [
            {
                "date": c.observed_at.strftime("%Y-%m-%d"),
                "air_temp_c": c.air_temp_c,
                "humidity_pct": c.relative_humidity_pct,
            }
            for c in reversed(climate_rows)
        ],
    }
