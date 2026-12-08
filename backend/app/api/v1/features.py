from datetime import datetime, timezone
import json
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
import matplotlib
matplotlib.use("Agg")
import matplotlib.colors as mcolors
import numpy as np
from PIL import Image
from pydantic import BaseModel
import rasterio
from rasterio.warp import Resampling, calculate_default_transform, reproject
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.database import SessionLocal, get_db
from backend.app.core.deps import get_current_user, record_audit, require_admin
from backend.app.models import Dataset, FeatureExtractionJob, FeatureSet, PreprocessingJob, User
from ml.features.extractor import extract_features_from_preprocessed

router = APIRouter(prefix="/features", tags=["Features"])
settings = get_settings()


class ExtractFeaturesRequest(BaseModel):
    dataset_id: int
    patch_size: int = 64
    features_requested: List[str] = ["NDVI", "NDBI", "NDWI", "LST"]


def _run_feature_job(job_id: int, dataset_id: int, patch_size: int) -> None:
    db = SessionLocal()
    try:
        job = db.query(FeatureExtractionJob).filter(FeatureExtractionJob.id == job_id).first()
        prep = (
            db.query(PreprocessingJob)
            .filter(PreprocessingJob.dataset_id == dataset_id, PreprocessingJob.status == "completed")
            .order_by(PreprocessingJob.created_at.desc())
            .first()
        )
        if not job or not prep or not prep.output_dir:
            if job:
                job.status = "failed"
                job.error_message = "No completed preprocessing job found for dataset."
                db.commit()
            return

        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        job.progress_pct = 20.0
        db.commit()

        prep_meta = Path(prep.output_dir) / "preprocessed_metadata.json"
        out_dir = settings.data_path / "features" / f"dataset_{dataset_id}"
        res = extract_features_from_preprocessed(prep_meta, out_dir, patch_size=patch_size)

        fs = FeatureSet(
            dataset_id=dataset_id,
            name=f"Features Dataset #{dataset_id}",
            version="1.0.0",
            feature_dir=str(out_dir),
            ndvi_path=res["latest_ndvi_tif"],
            ndbi_path=res["latest_ndbi_tif"],
            ndwi_path=res["latest_ndwi_tif"],
            lst_path=res["latest_lst_tif"],
            stats_json={"scenes": res["scenes"], "dates": res["dates"]},
            split_metadata_json=res["split_metadata"],
        )
        db.add(fs)
        job.status = "completed"
        job.progress_pct = 100.0
        job.stats_json = res["split_metadata"]
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:
        if job:
            job.status = "failed"
            job.error_message = str(exc)
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()


def _render_index_overlay(tif_path: Path, png_path: Path, cmap_colors: List[str], vmin: float, vmax: float) -> dict:
    with rasterio.open(tif_path) as src:
        dst_transform, dst_w, dst_h = calculate_default_transform(
            src.crs, "EPSG:4326", src.width, src.height, *src.bounds
        )
        dst_arr = np.full((dst_h, dst_w), -9999.0, dtype=np.float32)
        reproject(
            source=rasterio.band(src, 1),
            destination=dst_arr,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=dst_transform,
            dst_crs="EPSG:4326",
            resampling=Resampling.bilinear,
            src_nodata=-9999.0,
            dst_nodata=-9999.0,
        )
        west, north = dst_transform.c, dst_transform.f
        east = west + dst_w * dst_transform.a
        south = north + dst_h * dst_transform.e

    valid = dst_arr > -9000.0
    cmap = mcolors.LinearSegmentedColormap.from_list("idx_cmap", cmap_colors, N=256)
    norm = np.clip((dst_arr - vmin) / (vmax - vmin), 0.0, 1.0)
    rgba = (cmap(norm) * 255).astype(np.uint8)
    rgba[~valid, 3] = 0
    rgba[valid, 3] = 200
    png_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(png_path)
    return {"south": south, "west": west, "north": north, "east": east}


@router.post("/extract", status_code=status.HTTP_202_ACCEPTED)
def extract_features(
    payload: ExtractFeaturesRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    ds = db.query(Dataset).filter(Dataset.id == payload.dataset_id).first()
    if not ds:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    job = FeatureExtractionJob(
        dataset_id=ds.id,
        features_requested=payload.features_requested,
        status="pending",
        progress_pct=0.0,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    background_tasks.add_task(_run_feature_job, job.id, ds.id, payload.patch_size)
    record_audit(db, admin_user.id, "features.extract", "feature_job", str(job.id), request=request)
    return {"id": job.id, "dataset_id": ds.id, "status": job.status}


@router.get("/{dataset_id}")
def get_features(
    dataset_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    fs = (
        db.query(FeatureSet)
        .filter(FeatureSet.dataset_id == dataset_id)
        .order_by(FeatureSet.created_at.desc())
        .first()
    )
    if not fs:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feature set not found for dataset")
    return {
        "id": fs.id,
        "dataset_id": fs.dataset_id,
        "name": fs.name,
        "version": fs.version,
        "feature_dir": fs.feature_dir,
        "stats_json": fs.stats_json,
        "split_metadata_json": fs.split_metadata_json,
        "created_at": fs.created_at,
    }


@router.get("/{dataset_id}/ndvi")
def get_ndvi_layer(
    dataset_id: int,
    as_image: bool = False,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    fs = db.query(FeatureSet).filter(FeatureSet.dataset_id == dataset_id).order_by(FeatureSet.created_at.desc()).first()
    if not fs or not fs.ndvi_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="NDVI layer not found")
    png_path = Path(fs.feature_dir) / "ndvi_overlay.png"
    bounds = _render_index_overlay(Path(fs.ndvi_path), png_path, ["#a16207", "#facc15", "#22c55e", "#15803d"], -0.2, 0.7)
    if as_image:
        return FileResponse(png_path, media_type="image/png")
    return {"dataset_id": dataset_id, "layer": "NDVI", "bounds": bounds, "vmin": -0.2, "vmax": 0.7, "image_url": f"/api/v1/features/{dataset_id}/ndvi?as_image=true"}


@router.get("/{dataset_id}/ndbi")
def get_ndbi_layer(
    dataset_id: int,
    as_image: bool = False,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    fs = db.query(FeatureSet).filter(FeatureSet.dataset_id == dataset_id).order_by(FeatureSet.created_at.desc()).first()
    if not fs or not fs.ndbi_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="NDBI layer not found")
    png_path = Path(fs.feature_dir) / "ndbi_overlay.png"
    bounds = _render_index_overlay(Path(fs.ndbi_path), png_path, ["#0284c7", "#e2e8f0", "#f97316", "#991b1b"], -0.4, 0.4)
    if as_image:
        return FileResponse(png_path, media_type="image/png")
    return {"dataset_id": dataset_id, "layer": "NDBI", "bounds": bounds, "vmin": -0.4, "vmax": 0.4, "image_url": f"/api/v1/features/{dataset_id}/ndbi?as_image=true"}
