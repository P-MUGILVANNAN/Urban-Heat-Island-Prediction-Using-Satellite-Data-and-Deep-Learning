from fastapi import APIRouter

from backend.app.api.v1 import (
    admin,
    auth,
    dashboard,
    datasets,
    features,
    hotspots,
    models,
    predictions,
    preprocessing,
    reports,
    study_areas,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(study_areas.router)
api_router.include_router(datasets.router)
api_router.include_router(preprocessing.router)
api_router.include_router(features.router)
api_router.include_router(models.router)
api_router.include_router(predictions.router)
api_router.include_router(hotspots.router)
api_router.include_router(reports.router)
api_router.include_router(admin.router)
