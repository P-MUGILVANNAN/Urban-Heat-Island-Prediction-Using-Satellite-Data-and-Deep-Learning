import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from rasterio.windows import from_bounds
import requests

logger = logging.getLogger(__name__)

PC_STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
PC_SAS_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token"
OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

# Landsat Collection 2 Level-2 asset keys on Planetary Computer STAC
LANDSAT_BAND_MAP = {
    "green": "green",      # SR_B3
    "red": "red",          # SR_B4
    "nir": "nir08",        # SR_B5
    "swir1": "swir16",     # SR_B6
    "lwir11": "lwir11",    # ST_B10 (Surface Temperature in Kelvin * 0.00341802 + 149.0)
    "qa_pixel": "qa_pixel",
}

SENTINEL2_BAND_MAP = {
    "green": "B03",
    "red": "B04",
    "nir": "B08",
    "swir1": "B11",
    "scl": "SCL",
}


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _request_with_retry(method: str, url: str, retries: int = 3, backoff: float = 2.0, **kwargs) -> requests.Response:
    last_exc: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.request(method, url, timeout=kwargs.pop("timeout", 60), **kwargs)
            resp.raise_for_status()
            return resp
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(backoff * attempt)
    raise RuntimeError(f"Request failed after {retries} attempts for {url}: {last_exc}")


def _get_sas_token(collection: str) -> str:
    resp = _request_with_retry("GET", f"{PC_SAS_URL}/{collection}")
    return resp.json()["token"]


def _crop_cog_to_bbox(
    signed_url: str,
    bbox_wgs84: Tuple[float, float, float, float],
    out_path: Path,
) -> Dict[str, Any]:
    """Read only the study-area window from a remote Cloud-Optimized GeoTIFF."""
    min_lon, min_lat, max_lon, max_lat = bbox_wgs84
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.TIF"):
        with rasterio.open(signed_url) as src:
            transformer = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
            left, bottom = transformer.transform(min_lon, min_lat)
            right, top = transformer.transform(max_lon, max_lat)

            win = from_bounds(left, bottom, right, top, transform=src.transform)
            win = win.round_offsets().round_lengths()
            # Clamp window to raster dimensions
            col_off = max(0, int(win.col_off))
            row_off = max(0, int(win.row_off))
            width = min(src.width - col_off, int(win.width))
            height = min(src.height - row_off, int(win.height))
            if width <= 0 or height <= 0:
                raise ValueError(f"BBox does not overlap raster {signed_url}")

            clamped_win = rasterio.windows.Window(col_off, row_off, width, height)
            data = src.read(1, window=clamped_win)
            transform = src.window_transform(clamped_win)
            profile = src.profile.copy()
            profile.update(
                driver="GTiff",
                height=height,
                width=width,
                count=1,
                transform=transform,
                compress="deflate",
            )
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with rasterio.open(out_path, "w", **profile) as dst:
                dst.write(data, 1)

            return {
                "width": width,
                "height": height,
                "crs": str(src.crs),
                "res": [float(src.res[0]), float(src.res[1])],
                "dtype": str(data.dtype),
                "nodata": src.nodata,
            }


def download_landsat_stac(
    bbox_wgs84: Tuple[float, float, float, float],
    start_date: str,
    end_date: str,
    output_dir: Path,
    max_cloud_cover: float = 25.0,
    limit: int = 4,
) -> Dict[str, Any]:
    """Download real Landsat 8/9 Collection 2 Level-2 bands cropped to the study area."""
    output_dir.mkdir(parents=True, exist_ok=True)
    search_payload = {
        "collections": ["landsat-c2-l2"],
        "bbox": list(bbox_wgs84),
        "datetime": f"{start_date}T00:00:00Z/{end_date}T23:59:59Z",
        "query": {
            "eo:cloud_cover": {"lt": max_cloud_cover},
            "platform": {"in": ["landsat-8", "landsat-9"]},
        },
        "limit": limit * 3,
        "sortby": [{"field": "properties.datetime", "direction": "asc"}],
    }
    resp = _request_with_retry("POST", f"{PC_STAC_URL}/search", json=search_payload)
    features = resp.json().get("features", [])
    if not features:
        raise RuntimeError(
            f"No Landsat 8/9 C2 L2 scenes found for bbox={bbox_wgs84}, dates={start_date}..{end_date}, cloud<{max_cloud_cover}%"
        )

    sas_token = _get_sas_token("landsat-c2-l2")
    downloaded_scenes: List[Dict[str, Any]] = []

    for feat in features:
        if len(downloaded_scenes) >= limit:
            break
        scene_id = feat["id"]
        props = feat["properties"]
        assets = feat["assets"]

        if not all(k in assets for k in LANDSAT_BAND_MAP.values()):
            continue

        scene_dir = output_dir / scene_id
        scene_dir.mkdir(parents=True, exist_ok=True)
        band_files: Dict[str, str] = {}
        band_meta: Dict[str, Any] = {}

        try:
            for logical_name, asset_key in LANDSAT_BAND_MAP.items():
                out_tif = scene_dir / f"{logical_name}.tif"
                if not out_tif.exists():
                    href = assets[asset_key]["href"]
                    sep = "&" if "?" in href else "?"
                    signed = f"{href}{sep}{sas_token}"
                    meta = _crop_cog_to_bbox(signed, bbox_wgs84, out_tif)
                    band_meta[logical_name] = meta
                else:
                    with rasterio.open(out_tif) as src:
                        band_meta[logical_name] = {
                            "width": src.width,
                            "height": src.height,
                            "crs": str(src.crs),
                            "res": [float(src.res[0]), float(src.res[1])],
                            "dtype": str(src.dtypes[0]),
                            "nodata": src.nodata,
                        }
                band_files[logical_name] = str(out_tif)

            # Verify lwir11 has valid thermal pixels (> 0 after QA check)
            with rasterio.open(band_files["lwir11"]) as lwir_src:
                arr = lwir_src.read(1)
                valid_ratio = float(np.mean(arr > 0))
            if valid_ratio < 0.15:
                logger.warning("Skipping scene %s: insufficient valid thermal coverage (%.2f)", scene_id, valid_ratio)
                continue

            downloaded_scenes.append(
                {
                    "scene_id": scene_id,
                    "satellite": props.get("platform", "landsat").upper(),
                    "product_level": "C2_L2",
                    "acquisition_date": props.get("datetime"),
                    "cloud_cover_pct": float(props.get("eo:cloud_cover", 0.0)),
                    "crs": band_meta["red"]["crs"],
                    "spatial_resolution_m": float(band_meta["red"]["res"][0]),
                    "valid_thermal_ratio": valid_ratio,
                    "bands": band_files,
                    "band_metadata": band_meta,
                    "checksums": {k: compute_sha256(Path(v)) for k, v in band_files.items()},
                }
            )
        except Exception as exc:
            logger.warning("Failed downloading scene %s: %s", scene_id, exc)
            continue

    if not downloaded_scenes:
        raise RuntimeError("No Landsat scenes passed download and coverage validation.")

    manifest = {
        "source": "landsat-c2-l2",
        "provider": "USGS/NASA via Microsoft Planetary Computer STAC",
        "bbox_wgs84": list(bbox_wgs84),
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
        "scene_count": len(downloaded_scenes),
        "scenes": downloaded_scenes,
    }
    manifest_path = output_dir / "landsat_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def download_sentinel2_stac(
    bbox_wgs84: Tuple[float, float, float, float],
    start_date: str,
    end_date: str,
    output_dir: Path,
    max_cloud_cover: float = 20.0,
    limit: int = 2,
) -> Dict[str, Any]:
    """Download Sentinel-2 L2A optical/SWIR bands for NDVI/NDBI land-cover analysis (no thermal band)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    search_payload = {
        "collections": ["sentinel-2-l2a"],
        "bbox": list(bbox_wgs84),
        "datetime": f"{start_date}T00:00:00Z/{end_date}T23:59:59Z",
        "query": {"eo:cloud_cover": {"lt": max_cloud_cover}},
        "limit": limit * 2,
        "sortby": [{"field": "properties.datetime", "direction": "asc"}],
    }
    resp = _request_with_retry("POST", f"{PC_STAC_URL}/search", json=search_payload)
    features = resp.json().get("features", [])
    if not features:
        raise RuntimeError("No Sentinel-2 L2A scenes found for given parameters.")

    sas_token = _get_sas_token("sentinel-2-l2a")
    downloaded: List[Dict[str, Any]] = []

    for feat in features:
        if len(downloaded) >= limit:
            break
        scene_id = feat["id"]
        props = feat["properties"]
        assets = feat["assets"]
        if not all(k in assets for k in SENTINEL2_BAND_MAP.values()):
            continue

        scene_dir = output_dir / scene_id
        scene_dir.mkdir(parents=True, exist_ok=True)
        band_files: Dict[str, str] = {}
        try:
            for logical_name, asset_key in SENTINEL2_BAND_MAP.items():
                out_tif = scene_dir / f"{logical_name}.tif"
                if not out_tif.exists():
                    href = assets[asset_key]["href"]
                    sep = "&" if "?" in href else "?"
                    _crop_cog_to_bbox(f"{href}{sep}{sas_token}", bbox_wgs84, out_tif)
                band_files[logical_name] = str(out_tif)

            with rasterio.open(band_files["red"]) as src:
                crs_str = str(src.crs)
                res_m = float(src.res[0])

            downloaded.append(
                {
                    "scene_id": scene_id,
                    "satellite": "SENTINEL-2",
                    "product_level": "L2A",
                    "acquisition_date": props.get("datetime"),
                    "cloud_cover_pct": float(props.get("eo:cloud_cover", 0.0)),
                    "crs": crs_str,
                    "spatial_resolution_m": res_m,
                    "bands": band_files,
                    "note": "Optical/SWIR only; does not contain thermal infrared LST.",
                }
            )
        except Exception as exc:
            logger.warning("Failed downloading Sentinel-2 scene %s: %s", scene_id, exc)
            continue

    manifest = {
        "source": "sentinel-2-l2a",
        "provider": "Copernicus Sentinel-2 via Planetary Computer STAC",
        "bbox_wgs84": list(bbox_wgs84),
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
        "scene_count": len(downloaded),
        "scenes": downloaded,
    }
    (output_dir / "sentinel2_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def download_era5_open_meteo(
    latitude: float,
    longitude: float,
    start_date: str,
    end_date: str,
    output_dir: Path,
) -> Dict[str, Any]:
    """Download real ERA5-based meteorological reanalysis records via Open-Meteo Archive API."""
    output_dir.mkdir(parents=True, exist_ok=True)
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": start_date,
        "end_date": end_date,
        "daily": "temperature_2m_mean,relative_humidity_2m_mean,wind_speed_10m_mean,precipitation_sum,shortwave_radiation_sum",
        "timezone": "UTC",
    }
    resp = _request_with_retry("GET", OPEN_METEO_ARCHIVE_URL, params=params)
    payload = resp.json()
    daily = payload.get("daily", {})
    times = daily.get("time", [])
    if not times:
        raise RuntimeError("Open-Meteo returned empty climate series.")

    df = pd.DataFrame(
        {
            "observed_at": pd.to_datetime(times, utc=True).strftime("%Y-%m-%dT10:30:00Z"),
            "air_temp_c": daily.get("temperature_2m_mean"),
            "relative_humidity_pct": daily.get("relative_humidity_2m_mean"),
            "wind_speed_ms": [
                round(v / 3.6, 3) if v is not None else None
                for v in daily.get("wind_speed_10m_mean", [])
            ],
            "precipitation_mm": daily.get("precipitation_sum"),
            "solar_radiation_wm2": [
                round((v * 1e6) / 86400.0, 2) if v is not None else None
                for v in daily.get("shortwave_radiation_sum", [])
            ],
        }
    ).dropna(subset=["air_temp_c"])

    csv_path = output_dir / f"era5_climate_{start_date}_{end_date}.csv"
    df.to_csv(csv_path, index=False)

    manifest = {
        "source": "ERA5-Reanalysis (Open-Meteo Archive)",
        "latitude": latitude,
        "longitude": longitude,
        "start_date": start_date,
        "end_date": end_date,
        "row_count": len(df),
        "file_path": str(csv_path),
        "checksum_sha256": compute_sha256(csv_path),
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
    }
    (output_dir / "climate_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def check_restricted_credentials(settings: Any) -> Dict[str, Any]:
    return {
        "usgs_earthexplorer_configured": bool(getattr(settings, "USGS_USERNAME", "") and getattr(settings, "USGS_TOKEN", "")),
        "copernicus_dataspace_configured": bool(getattr(settings, "COPERNICUS_CLIENT_ID", "") and getattr(settings, "COPERNICUS_CLIENT_SECRET", "")),
        "copernicus_cds_configured": bool(getattr(settings, "CDSAPI_KEY", "")),
        "public_stac_and_open_meteo_available": True,
    }
