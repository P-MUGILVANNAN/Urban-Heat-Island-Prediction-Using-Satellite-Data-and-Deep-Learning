import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject

logger = logging.getLogger(__name__)

# Landsat Collection 2 Level-2 Official Scaling Factors
# Surface Reflectance: DN * 0.0000275 - 0.2
SR_SCALE = 0.0000275
SR_OFFSET = -0.2
# Surface Temperature (ST_B10 in Kelvin): DN * 0.00341802 + 149.0
ST_SCALE = 0.00341802
ST_OFFSET = 149.0
KELVIN_TO_CELSIUS = 273.15

# Landsat C2 L2 QA_PIXEL bitmask: Fill(0), DilatedCloud(1), Cirrus(2), Cloud(3), CloudShadow(4), Snow(5)
QA_INVALID_MASK = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4) | (1 << 5)


def scale_surface_reflectance(dn: np.ndarray) -> np.ndarray:
    sr = dn.astype(np.float32) * SR_SCALE + SR_OFFSET
    return np.clip(sr, 0.0, 1.0)


def scale_landsat_lst_celsius(dn: np.ndarray) -> np.ndarray:
    lst_k = dn.astype(np.float32) * ST_SCALE + ST_OFFSET
    lst_c = lst_k - KELVIN_TO_CELSIUS
    return lst_c


def compute_cloud_mask(qa_pixel: np.ndarray) -> np.ndarray:
    """Returns boolean mask where True = VALID (clear) pixel, False = cloud/shadow/fill."""
    return (qa_pixel.astype(np.uint16) & QA_INVALID_MASK) == 0


def align_scene_to_grid(
    scene: Dict[str, Any],
    target_crs: str,
    target_transform: Any,
    target_height: int,
    target_width: int,
) -> Dict[str, np.ndarray]:
    """Reproject and align all bands of a Landsat scene onto a common target grid."""
    aligned: Dict[str, np.ndarray] = {}
    bands = scene["bands"]

    for band_name in ("green", "red", "nir", "swir1", "lwir11", "qa_pixel"):
        band_path = bands[band_name]
        with rasterio.open(band_path) as src:
            src_data = src.read(1)
            dst_dtype = np.uint16 if band_name == "qa_pixel" else np.float32
            dst_arr = np.zeros((target_height, target_width), dtype=dst_dtype)
            resampling = Resampling.nearest if band_name == "qa_pixel" else Resampling.bilinear

            reproject(
                source=src_data,
                destination=dst_arr,
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=target_transform,
                dst_crs=target_crs,
                resampling=resampling,
            )
            aligned[band_name] = dst_arr

    return aligned


def match_climate_to_timestamp(
    acquisition_iso: str,
    climate_df: pd.DataFrame,
) -> Dict[str, float]:
    """Match a satellite observation to the nearest non-future climate record."""
    if climate_df.empty:
        return {
            "air_temp_c": 30.0,
            "relative_humidity_pct": 65.0,
            "wind_speed_ms": 3.0,
            "precipitation_mm": 0.0,
            "solar_radiation_wm2": 220.0,
        }

    acq_dt = pd.to_datetime(acquisition_iso, utc=True)
    df = climate_df.copy()
    df["dt"] = pd.to_datetime(df["observed_at"], utc=True)
    past_or_same = df[df["dt"] <= acq_dt]
    if past_or_same.empty:
        row = df.iloc[(df["dt"] - acq_dt).abs().argsort()[:1]].iloc[0]
    else:
        row = past_or_same.sort_values("dt").iloc[-1]

    return {
        "air_temp_c": float(row.get("air_temp_c", 30.0)),
        "relative_humidity_pct": float(row.get("relative_humidity_pct", 65.0)),
        "wind_speed_ms": float(row.get("wind_speed_ms", 3.0)),
        "precipitation_mm": float(row.get("precipitation_mm", 0.0)),
        "solar_radiation_wm2": float(row.get("solar_radiation_wm2", 220.0)),
    }


def preprocess_landsat_manifest(
    manifest_path: Path,
    bbox_wgs84: Tuple[float, float, float, float],
    output_dir: Path,
    climate_csv_path: Optional[Path] = None,
    grid_size: Tuple[int, int] = (256, 256),
    pipeline_version: str = "1.0.0",
) -> Dict[str, Any]:
    """Run full cleaning, cloud masking, alignment, and temporal matching."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    scenes = manifest.get("scenes", [])
    if not scenes:
        raise ValueError("Manifest contains no satellite scenes.")

    # Deduplicate scenes by scene_id and sort chronologically
    seen_ids = set()
    unique_scenes = []
    for s in sorted(scenes, key=lambda x: x["acquisition_date"]):
        if s["scene_id"] not in seen_ids:
            seen_ids.add(s["scene_id"])
            unique_scenes.append(s)

    climate_df = pd.read_csv(climate_csv_path) if climate_csv_path and climate_csv_path.exists() else pd.DataFrame()
    if not climate_df.empty:
        climate_df = climate_df.drop_duplicates(subset=["observed_at"]).dropna(subset=["air_temp_c"])

    # Determine common projected CRS from first valid scene
    first_crs = unique_scenes[0]["crs"]
    min_lon, min_lat, max_lon, max_lat = bbox_wgs84
    transformer = Transformer.from_crs("EPSG:4326", first_crs, always_xy=True)
    left, bottom = transformer.transform(min_lon, min_lat)
    right, top = transformer.transform(max_lon, max_lat)

    target_h, target_w = grid_size
    target_transform = from_bounds(left, bottom, right, top, target_w, target_h)

    output_dir.mkdir(parents=True, exist_ok=True)
    processed_scenes: List[Dict[str, Any]] = []
    quality_reports: List[Dict[str, Any]] = []

    for scene in unique_scenes:
        scene_id = scene["scene_id"]
        try:
            aligned = align_scene_to_grid(scene, first_crs, target_transform, target_h, target_w)
            qa_valid = compute_cloud_mask(aligned["qa_pixel"])
            lst_c = scale_landsat_lst_celsius(aligned["lwir11"])
            sr_green = scale_surface_reflectance(aligned["green"])
            sr_red = scale_surface_reflectance(aligned["red"])
            sr_nir = scale_surface_reflectance(aligned["nir"])
            sr_swir1 = scale_surface_reflectance(aligned["swir1"])

            valid_mask = (
                qa_valid
                & (aligned["lwir11"] > 0)
                & (aligned["red"] > 0)
                & (aligned["nir"] > 0)
                & (lst_c >= -10.0)
                & (lst_c <= 75.0)
            )
            valid_pct = float(np.mean(valid_mask) * 100.0)
            if valid_pct < 10.0:
                quality_reports.append(
                    {"scene_id": scene_id, "status": "rejected", "reason": f"Low valid pixel ratio ({valid_pct:.1f}%)"}
                )
                continue

            climate_ctx = match_climate_to_timestamp(scene["acquisition_date"], climate_df)

            out_npz = output_dir / f"{scene_id}_aligned.npz"
            np.savez_compressed(
                out_npz,
                green=sr_green,
                red=sr_red,
                nir=sr_nir,
                swir1=sr_swir1,
                lst_c=lst_c,
                valid_mask=valid_mask.astype(np.uint8),
            )

            valid_lst = lst_c[valid_mask]
            report = {
                "scene_id": scene_id,
                "acquisition_date": scene["acquisition_date"],
                "status": "accepted",
                "valid_pixel_pct": round(valid_pct, 2),
                "cloud_masked_pct": round(100.0 - valid_pct, 2),
                "lst_min_c": round(float(np.min(valid_lst)), 2),
                "lst_max_c": round(float(np.max(valid_lst)), 2),
                "lst_mean_c": round(float(np.mean(valid_lst)), 2),
                "climate": climate_ctx,
            }
            quality_reports.append(report)
            processed_scenes.append(
                {
                    "scene_id": scene_id,
                    "acquisition_date": scene["acquisition_date"],
                    "satellite": scene["satellite"],
                    "original_resolution_m": scene["spatial_resolution_m"],
                    "npz_path": str(out_npz),
                    "climate": climate_ctx,
                    "valid_pixel_pct": round(valid_pct, 2),
                }
            )
        except Exception as exc:
            logger.error("Preprocessing failed for scene %s: %s", scene_id, exc)
            quality_reports.append({"scene_id": scene_id, "status": "failed", "reason": str(exc)})

    if not processed_scenes:
        raise RuntimeError("No scenes passed preprocessing validation.")

    meta = {
        "pipeline_version": pipeline_version,
        "crs": first_crs,
        "bbox_wgs84": list(bbox_wgs84),
        "bounds_projected": [left, bottom, right, top],
        "transform": list(target_transform)[:6],
        "grid_height": target_h,
        "grid_width": target_w,
        "processed_at": datetime.now(timezone.utc).isoformat(),
        "scenes": processed_scenes,
        "quality_report": quality_reports,
    }
    meta_path = output_dir / "preprocessed_metadata.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta
