import json
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from pyproj import Transformer
import rasterio
from scipy.ndimage import label
from shapely.geometry import box, mapping


DEFAULT_THRESHOLDS = {
    "low_anomaly_c": 1.0,
    "moderate_anomaly_c": 2.0,
    "high_anomaly_c": 3.5,
    "severe_anomaly_c": 5.0,
    "min_cluster_area_km2": 0.05,
}


def _classify_severity(max_anomaly: float, thresholds: Dict[str, float]) -> str:
    if max_anomaly >= thresholds["severe_anomaly_c"]:
        return "Severe"
    if max_anomaly >= thresholds["high_anomaly_c"]:
        return "High"
    if max_anomaly >= thresholds["moderate_anomaly_c"]:
        return "Moderate"
    return "Low"


def detect_hotspots_from_raster(
    lst_tif_path: Path,
    out_dir: Path,
    thresholds: Dict[str, float] | None = None,
) -> Dict[str, Any]:
    """Identify spatial Urban Heat Island hotspot clusters from predicted LST GeoTIFF."""
    cfg = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    out_dir.mkdir(parents=True, exist_ok=True)

    with rasterio.open(lst_tif_path) as src:
        lst = src.read(1)
        nodata = src.nodata if src.nodata is not None else -9999.0
        transform = src.transform
        crs = src.crs
        pixel_area_m2 = abs(transform.a * transform.e)

    valid = lst > (nodata + 1.0)
    if not np.any(valid):
        return {"hotspot_count": 0, "total_area_km2": 0.0, "hotspots": [], "geojson_path": None}

    mean_lst = float(np.mean(lst[valid]))
    anomaly = np.where(valid, lst - mean_lst, 0.0)
    hotspot_mask = valid & (anomaly >= cfg["low_anomaly_c"])

    labeled, num_features = label(hotspot_mask)
    transformer = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)

    hotspots: List[Dict[str, Any]] = []
    features: List[Dict[str, Any]] = []

    for cid in range(1, num_features + 1):
        cluster_mask = labeled == cid
        pixel_count = int(np.sum(cluster_mask))
        area_km2 = (pixel_count * pixel_area_m2) / 1e6
        if area_km2 < cfg["min_cluster_area_km2"]:
            continue

        rows, cols = np.where(cluster_mask)
        r_min, r_max = int(rows.min()), int(rows.max())
        c_min, c_max = int(cols.min()), int(cols.max())

        # Bounding polygon in projected CRS -> transform to WGS84
        x_min, y_max = transform @ (c_min, r_min)
        x_max, y_min = transform @ (c_max + 1, r_max + 1)
        lon_min, lat_min = transformer.transform(x_min, y_min)
        lon_max, lat_max = transformer.transform(x_max, y_max)

        c_row, c_col = float(rows.mean()), float(cols.mean())
        cx, cy = transform @ (c_col, c_row)
        c_lon, c_lat = transformer.transform(cx, cy)

        c_temps = lst[cluster_mask]
        c_anoms = anomaly[cluster_mask]
        max_anom = float(np.max(c_anoms))
        severity = _classify_severity(max_anom, cfg)

        poly = box(lon_min, lat_min, lon_max, lat_max)
        geojson_feat = {
            "type": "Feature",
            "geometry": mapping(poly),
            "properties": {
                "cluster_id": cid,
                "severity": severity,
                "area_km2": round(area_km2, 3),
                "mean_temp_c": round(float(np.mean(c_temps)), 2),
                "max_temp_c": round(float(np.max(c_temps)), 2),
                "anomaly_c": round(max_anom, 2),
                "centroid_lat": round(c_lat, 5),
                "centroid_lon": round(c_lon, 5),
            },
        }
        features.append(geojson_feat)
        hotspots.append(
            {
                "cluster_id": cid,
                "severity": severity,
                "area_km2": round(area_km2, 3),
                "mean_temp_c": round(float(np.mean(c_temps)), 2),
                "max_temp_c": round(float(np.max(c_temps)), 2),
                "anomaly_c": round(max_anom, 2),
                "centroid_lat": round(c_lat, 5),
                "centroid_lon": round(c_lon, 5),
                "polygon_geom": poly.wkt,
                "geojson_feature": geojson_feat,
            }
        )

    # Sort by severity/max_temp descending and keep top 50
    hotspots.sort(key=lambda h: h["max_temp_c"], reverse=True)
    hotspots = hotspots[:50]

    geojson_collection = {"type": "FeatureCollection", "features": [h["geojson_feature"] for h in hotspots]}
    geojson_path = out_dir / "hotspots.geojson"
    geojson_path.write_text(json.dumps(geojson_collection, indent=2), encoding="utf-8")

    return {
        "hotspot_count": len(hotspots),
        "total_area_km2": round(sum(h["area_km2"] for h in hotspots), 3),
        "mean_lst_baseline_c": round(mean_lst, 2),
        "geojson_path": str(geojson_path),
        "hotspots": hotspots,
    }
