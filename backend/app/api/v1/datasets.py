import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile, status
import pandas as pd
from pydantic import BaseModel
import rasterio
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.deps import get_current_user, record_audit, require_admin
from backend.app.models import ClimateObservation, Dataset, SatelliteScene, StudyArea, User

router = APIRouter(prefix="/datasets", tags=["Datasets"])
settings = get_settings()

ALLOWED_EXTENSIONS = {".tif", ".tiff", ".csv", ".json", ".geojson"}


class DatasetImportRequest(BaseModel):
    study_area_id: int
    name: str
    source: str  # landsat_8_9, sentinel_2, era5_land
    dataset_type: str  # satellite, weather, geographical
    manifest_or_file_path: str


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@router.get("")
def list_datasets(
    study_area_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    q = db.query(Dataset)
    if study_area_id is not None:
        q = q.filter(Dataset.study_area_id == study_area_id)
    datasets = q.order_by(Dataset.created_at.desc()).all()
    return [
        {
            "id": d.id,
            "study_area_id": d.study_area_id,
            "name": d.name,
            "source": d.source,
            "dataset_type": d.dataset_type,
            "version": d.version,
            "file_path": d.file_path,
            "checksum_sha256": d.checksum_sha256,
            "file_size_bytes": d.file_size_bytes,
            "status": d.status,
            "metadata_json": d.metadata_json,
            "observation_start": d.observation_start,
            "observation_end": d.observation_end,
            "created_at": d.created_at,
            "scene_count": len(d.satellite_scenes),
        }
        for d in datasets
    ]


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    request: Request,
    study_area_id: int = Form(...),
    name: str = Form(...),
    source: str = Form(...),
    dataset_type: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    area = db.query(StudyArea).filter(StudyArea.id == study_area_id).first()
    if not area:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study area not found")

    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported file extension '{ext}'")

    raw_bytes = await file.read()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File exceeds upload limit")
    if len(raw_bytes) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")

    checksum = _sha256_bytes(raw_bytes)
    existing = db.query(Dataset).filter(Dataset.checksum_sha256 == checksum).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Duplicate dataset already exists (id={existing.id})")

    safe_name = Path(file.filename or f"upload{ext}").name
    dest_dir = settings.data_path / "raw" / "uploads" / f"area_{study_area_id}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / f"{checksum[:10]}_{safe_name}"
    dest_path.write_bytes(raw_bytes)

    meta = {"original_filename": safe_name}
    if ext in {".tif", ".tiff"}:
        try:
            with rasterio.open(dest_path) as src:
                meta.update({"crs": str(src.crs), "width": src.width, "height": src.height, "count": src.count})
        except Exception as exc:
            dest_path.unlink(missing_ok=True)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid GeoTIFF file: {exc}")
    elif ext == ".csv":
        try:
            df = pd.read_csv(dest_path)
            meta.update({"rows": len(df), "columns": list(df.columns)})
        except Exception as exc:
            dest_path.unlink(missing_ok=True)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid CSV file: {exc}")

    ds = Dataset(
        study_area_id=study_area_id,
        name=name,
        source=source,
        dataset_type=dataset_type,
        file_path=str(dest_path),
        checksum_sha256=checksum,
        file_size_bytes=len(raw_bytes),
        status="validated",
        metadata_json=meta,
        created_by=admin_user.id,
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)
    record_audit(db, admin_user.id, "dataset.upload", "dataset", str(ds.id), request=request)
    return {"id": ds.id, "name": ds.name, "status": ds.status, "checksum_sha256": ds.checksum_sha256, "metadata_json": meta}


@router.post("/import", status_code=status.HTTP_201_CREATED)
def import_dataset(
    payload: DatasetImportRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    area = db.query(StudyArea).filter(StudyArea.id == payload.study_area_id).first()
    if not area:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study area not found")

    src_path = Path(payload.manifest_or_file_path)
    if not src_path.is_absolute():
        src_path = settings.data_path.parent / src_path
    if not src_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"File not found: {src_path}")

    checksum = _sha256_bytes(src_path.read_bytes())
    ds = Dataset(
        study_area_id=payload.study_area_id,
        name=payload.name,
        source=payload.source,
        dataset_type=payload.dataset_type,
        file_path=str(src_path),
        checksum_sha256=checksum,
        file_size_bytes=src_path.stat().st_size,
        status="validated",
        created_by=admin_user.id,
    )
    db.add(ds)
    db.flush()

    scenes_imported = 0
    climate_imported = 0

    if src_path.name.endswith(".json"):
        manifest = json.loads(src_path.read_text(encoding="utf-8"))
        ds.metadata_json = {"provider": manifest.get("provider"), "scene_count": manifest.get("scene_count", 0)}
        dates = []
        for sc in manifest.get("scenes", []):
            acq = datetime.fromisoformat(sc["acquisition_date"].replace("Z", "+00:00"))
            dates.append(acq)
            if not db.query(SatelliteScene).filter(SatelliteScene.scene_id == sc["scene_id"]).first():
                db.add(
                    SatelliteScene(
                        dataset_id=ds.id,
                        scene_id=sc["scene_id"],
                        satellite=sc["satellite"],
                        product_level=sc["product_level"],
                        acquisition_date=acq,
                        cloud_cover_pct=sc.get("cloud_cover_pct"),
                        crs=sc["crs"],
                        spatial_resolution_m=float(sc["spatial_resolution_m"]),
                        bands_json=sc["bands"],
                        qa_passed=True,
                        metadata_json=sc.get("band_metadata"),
                    )
                )
                scenes_imported += 1
        if dates:
            ds.observation_start = min(dates)
            ds.observation_end = max(dates)
    elif src_path.name.endswith(".csv"):
        df = pd.read_csv(src_path)
        ds.metadata_json = {"rows": len(df), "columns": list(df.columns)}
        if "observed_at" in df.columns and "air_temp_c" in df.columns:
            for _, row in df.iterrows():
                obs_dt = datetime.fromisoformat(str(row["observed_at"]).replace("Z", "+00:00"))
                db.add(
                    ClimateObservation(
                        study_area_id=payload.study_area_id,
                        dataset_id=ds.id,
                        source=payload.source,
                        observed_at=obs_dt,
                        air_temp_c=float(row["air_temp_c"]),
                        relative_humidity_pct=float(row["relative_humidity_pct"]) if pd.notna(row.get("relative_humidity_pct")) else None,
                        wind_speed_ms=float(row["wind_speed_ms"]) if pd.notna(row.get("wind_speed_ms")) else None,
                        precipitation_mm=float(row["precipitation_mm"]) if pd.notna(row.get("precipitation_mm")) else None,
                        solar_radiation_wm2=float(row["solar_radiation_wm2"]) if pd.notna(row.get("solar_radiation_wm2")) else None,
                    )
                )
                climate_imported += 1

    db.commit()
    db.refresh(ds)
    record_audit(db, admin_user.id, "dataset.import", "dataset", str(ds.id), request=request)
    return {
        "id": ds.id,
        "name": ds.name,
        "status": ds.status,
        "scenes_imported": scenes_imported,
        "climate_records_imported": climate_imported,
    }


@router.get("/{dataset_id}")
def get_dataset(
    dataset_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    return {
        "id": ds.id,
        "study_area_id": ds.study_area_id,
        "name": ds.name,
        "source": ds.source,
        "dataset_type": ds.dataset_type,
        "version": ds.version,
        "file_path": ds.file_path,
        "checksum_sha256": ds.checksum_sha256,
        "status": ds.status,
        "metadata_json": ds.metadata_json,
        "observation_start": ds.observation_start,
        "observation_end": ds.observation_end,
        "created_at": ds.created_at,
        "scenes": [
            {
                "id": s.id,
                "scene_id": s.scene_id,
                "satellite": s.satellite,
                "product_level": s.product_level,
                "acquisition_date": s.acquisition_date,
                "cloud_cover_pct": s.cloud_cover_pct,
                "crs": s.crs,
                "spatial_resolution_m": s.spatial_resolution_m,
            }
            for s in ds.satellite_scenes
        ],
    }
