from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.deps import get_current_user
from backend.app.models import HotspotRegion, PredictionRequest, PredictionResult, User

router = APIRouter(prefix="/hotspots", tags=["Hotspots"])


@router.get("")
def list_hotspots(
    severity: Optional[str] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    q = db.query(HotspotRegion)
    if severity:
        q = q.filter(HotspotRegion.severity == severity)
    items = q.order_by(HotspotRegion.max_temp_c.desc()).limit(limit).all()
    return [
        {
            "id": h.id,
            "prediction_result_id": h.prediction_result_id,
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
        for h in items
    ]


@router.get("/statistics")
def hotspot_statistics(
    prediction_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    q = db.query(HotspotRegion)
    if prediction_id is not None:
        res = db.query(PredictionResult).filter(PredictionResult.prediction_request_id == prediction_id).first()
        if not res:
            return {"total_hotspots": 0, "total_area_km2": 0.0, "max_temp_c": None, "avg_temp_c": None, "by_severity": {}}
        q = q.filter(HotspotRegion.prediction_result_id == res.id)

    items = q.all()
    if not items:
        return {"total_hotspots": 0, "total_area_km2": 0.0, "max_temp_c": None, "avg_temp_c": None, "by_severity": {}}

    by_sev = {"Low": 0, "Moderate": 0, "High": 0, "Severe": 0}
    for h in items:
        by_sev[h.severity] = by_sev.get(h.severity, 0) + 1

    return {
        "total_hotspots": len(items),
        "total_area_km2": round(sum(h.area_km2 for h in items), 3),
        "max_temp_c": round(max(h.max_temp_c for h in items), 2),
        "avg_temp_c": round(sum(h.mean_temp_c for h in items) / len(items), 2),
        "by_severity": by_sev,
    }


@router.get("/{prediction_id}")
def get_prediction_hotspots(
    prediction_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    req = db.query(PredictionRequest).filter(PredictionRequest.id == prediction_id).first()
    if not req or not req.result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction result not found")
    items = (
        db.query(HotspotRegion)
        .filter(HotspotRegion.prediction_result_id == req.result.id)
        .order_by(HotspotRegion.max_temp_c.desc())
        .all()
    )
    return {
        "prediction_id": prediction_id,
        "hotspot_count": len(items),
        "geojson": {
            "type": "FeatureCollection",
            "features": [h.geojson_feature for h in items],
        },
        "hotspots": [
            {
                "id": h.id,
                "cluster_id": h.cluster_id,
                "severity": h.severity,
                "area_km2": h.area_km2,
                "mean_temp_c": h.mean_temp_c,
                "max_temp_c": h.max_temp_c,
                "anomaly_c": h.anomaly_c,
                "centroid_lat": h.centroid_lat,
                "centroid_lon": h.centroid_lon,
            }
            for h in items
        ],
    }
