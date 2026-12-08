from typing import List
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.deps import get_current_user, record_audit, require_admin
from backend.app.models import StudyArea, User
from backend.app.schemas.study_area import StudyAreaCreate, StudyAreaOut, StudyAreaUpdate

router = APIRouter(prefix="/study-areas", tags=["Study Areas"])


@router.get("", response_model=List[StudyAreaOut])
def list_study_areas(
    active_only: bool = True,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    query = db.query(StudyArea)
    if active_only:
        query = query.filter(StudyArea.is_active.is_(True))
    return query.order_by(StudyArea.id.asc()).all()


@router.post("", response_model=StudyAreaOut, status_code=status.HTTP_201_CREATED)
def create_study_area(
    payload: StudyAreaCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    if payload.min_lat >= payload.max_lat or payload.min_lon >= payload.max_lon:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid bounding box coordinates")
    if db.query(StudyArea).filter(StudyArea.name == payload.name).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Study area name already exists")

    wkt_poly = (
        f"POLYGON(({payload.min_lon} {payload.min_lat}, {payload.max_lon} {payload.min_lat}, "
        f"{payload.max_lon} {payload.max_lat}, {payload.min_lon} {payload.max_lat}, "
        f"{payload.min_lon} {payload.min_lat}))"
    )
    area = StudyArea(
        **payload.model_dump(),
        center_lat=(payload.min_lat + payload.max_lat) / 2.0,
        center_lon=(payload.min_lon + payload.max_lon) / 2.0,
        boundary_geom=wkt_poly,
    )
    db.add(area)
    db.commit()
    db.refresh(area)
    record_audit(db, admin_user.id, "study_area.create", "study_area", str(area.id), request=request)
    return area


@router.get("/{study_area_id}", response_model=StudyAreaOut)
def get_study_area(
    study_area_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    area = db.query(StudyArea).filter(StudyArea.id == study_area_id).first()
    if not area:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study area not found")
    return area


@router.patch("/{study_area_id}", response_model=StudyAreaOut)
def update_study_area(
    study_area_id: int,
    payload: StudyAreaUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    area = db.query(StudyArea).filter(StudyArea.id == study_area_id).first()
    if not area:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study area not found")

    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(area, k, v)
    area.center_lat = (area.min_lat + area.max_lat) / 2.0
    area.center_lon = (area.min_lon + area.max_lon) / 2.0
    area.boundary_geom = (
        f"POLYGON(({area.min_lon} {area.min_lat}, {area.max_lon} {area.min_lat}, "
        f"{area.max_lon} {area.max_lat}, {area.min_lon} {area.max_lat}, {area.min_lon} {area.min_lat}))"
    )
    db.commit()
    db.refresh(area)
    record_audit(db, admin_user.id, "study_area.update", "study_area", str(area.id), request=request)
    return area
