import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.colors as mcolors
import numpy as np
from PIL import Image
import rasterio
from rasterio.transform import Affine
from rasterio.warp import Resampling, calculate_default_transform, reproject
import torch

from ml.models.baseline import RandomForestLSTModel
from ml.models.cnn import SpatialLSTCNN
from ml.models.cnn_lstm import TemporalLSTCNNLSTM
from ml.training.trainer import resolve_device


# Continuous UHI temperature colormap: Blue -> Green -> Yellow -> Orange -> Red
UHI_COLORMAP = mcolors.LinearSegmentedColormap.from_list(
    "uhi_thermal",
    ["#1d4ed8", "#10b981", "#facc15", "#f97316", "#dc2626"],
    N=256,
)


def render_geotiff_and_png(
    lst_grid: np.ndarray,
    valid_mask: np.ndarray,
    src_crs: str,
    src_transform: Affine,
    out_tif_path: Path,
    out_png_path: Path,
) -> Dict[str, Any]:
    """Save georeferenced LST GeoTIFF and reprojected EPSG:4326 RGBA PNG overlay for Leaflet."""
    out_tif_path.parent.mkdir(parents=True, exist_ok=True)
    out_png_path.parent.mkdir(parents=True, exist_ok=True)

    masked_arr = np.where(valid_mask, lst_grid, -9999.0).astype(np.float32)
    h, w = masked_arr.shape

    with rasterio.open(
        out_tif_path,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype="float32",
        crs=src_crs,
        transform=src_transform,
        nodata=-9999.0,
        compress="deflate",
    ) as dst:
        dst.write(masked_arr, 1)

    # Reproject to EPSG:4326 so Leaflet ImageOverlay aligns accurately with lat/lon bounds
    with rasterio.open(out_tif_path) as src:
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
        west = dst_transform.c
        north = dst_transform.f
        east = west + dst_w * dst_transform.a
        south = north + dst_h * dst_transform.e

    valid_4326 = dst_arr > -9000.0
    if not np.any(valid_4326):
        vmin, vmax = 20.0, 45.0
    else:
        vmin = float(np.percentile(dst_arr[valid_4326], 2))
        vmax = float(np.percentile(dst_arr[valid_4326], 98))
        if vmax - vmin < 1.0:
            vmax = vmin + 1.0

    norm = np.clip((dst_arr - vmin) / (vmax - vmin), 0.0, 1.0)
    rgba = (UHI_COLORMAP(norm) * 255).astype(np.uint8)
    rgba[~valid_4326, 3] = 0
    rgba[valid_4326, 3] = 205

    Image.fromarray(rgba, mode="RGBA").save(out_png_path)

    return {
        "bounds_wgs84": {"south": south, "west": west, "north": north, "east": east},
        "legend_min_c": round(vmin, 2),
        "legend_max_c": round(vmax, 2),
    }


def run_lst_prediction(
    architecture: str,
    checkpoint_path: Path,
    feature_meta_path: Path,
    dataset_npz_path: Path,
    out_dir: Path,
    scene_index: int = -1,
    reference_bbox: Optional[Dict[str, Any]] = None,
    device_str: str = "auto",
) -> Dict[str, Any]:
    """Run actual model inference on prepared satellite+climate features."""
    meta = json.loads(feature_meta_path.read_text(encoding="utf-8"))
    data = np.load(dataset_npz_path)
    X = data["X"]                  # (T, C, H, W)
    mask = data["mask"].astype(bool)

    t_total = X.shape[0]
    if scene_index < 0:
        idx = t_total + scene_index
    else:
        idx = scene_index
    if idx < 0 or idx >= t_total:
        raise IndexError(f"Scene index {scene_index} out of range for {t_total} scenes.")

    valid_mask = mask[idx]

    if architecture == "random_forest":
        model = RandomForestLSTModel.load(checkpoint_path)
        pred_lst = model.predict_raster(X[idx])
    elif architecture == "cnn":
        device = resolve_device(device_str)
        ckpt = torch.load(checkpoint_path, map_location=device, weights_only=True)
        model = SpatialLSTCNN(
            in_channels=ckpt["in_channels"],
            base_channels=ckpt.get("base_channels", 32),
        ).to(device)
        model.load_state_dict(ckpt["state_dict"])
        model.eval()
        with torch.no_grad():
            inp = torch.from_numpy(X[idx : idx + 1]).float().to(device)
            pred_lst = model(inp).squeeze(0).squeeze(0).cpu().numpy()
    elif architecture == "cnn_lstm":
        device = resolve_device(device_str)
        ckpt = torch.load(checkpoint_path, map_location=device, weights_only=True)
        seq_len = ckpt.get("sequence_length", 3)
        model = TemporalLSTCNNLSTM(
            in_channels=ckpt["in_channels"],
            hidden_dim=ckpt.get("hidden_dim", 64),
        ).to(device)
        model.load_state_dict(ckpt["state_dict"])
        model.eval()
        start_idx = max(0, idx - seq_len + 1)
        seq_slice = X[start_idx : idx + 1]
        if seq_slice.shape[0] < seq_len:
            pad_count = seq_len - seq_slice.shape[0]
            pad = np.repeat(seq_slice[:1], pad_count, axis=0)
            seq_slice = np.concatenate([pad, seq_slice], axis=0)
        with torch.no_grad():
            inp = torch.from_numpy(seq_slice[None, ...]).float().to(device)
            pred_lst = model(inp).squeeze(0).squeeze(0).cpu().numpy()
    else:
        raise ValueError(f"Unsupported architecture: {architecture}")

    crs = meta["crs"]
    transform = Affine(*meta["transform"])
    out_tif = out_dir / "predicted_lst.tif"
    out_png = out_dir / "predicted_lst_overlay.png"
    render_info = render_geotiff_and_png(pred_lst, valid_mask, crs, transform, out_tif, out_png)

    valid_vals = pred_lst[valid_mask]
    mean_lst = float(np.mean(valid_vals))
    min_lst = float(np.min(valid_vals))
    max_lst = float(np.max(valid_vals))
    std_lst = float(np.std(valid_vals))

    # Surface UHI Intensity: Urban Mean LST - Non-urban Reference LST (20th percentile vegetated/peri-urban baseline)
    # Also uses NDVI from raw features if available for vegetated reference pixels
    X_raw = data["X_raw"]
    ndvi_grid = X_raw[idx, 0]
    veg_ref_mask = valid_mask & (ndvi_grid >= 0.35)
    if np.sum(veg_ref_mask) >= 50:
        ref_lst = float(np.mean(pred_lst[veg_ref_mask]))
        ref_method = "vegetated_reference_ndvi_gte_0.35"
    else:
        ref_lst = float(np.percentile(valid_vals, 20))
        ref_method = "study_area_20th_percentile_baseline"
    uhi_intensity = mean_lst - ref_lst

    return {
        "raster_path": str(out_tif),
        "heatmap_png_path": str(out_png),
        "mean_lst_c": round(mean_lst, 2),
        "min_lst_c": round(min_lst, 2),
        "max_lst_c": round(max_lst, 2),
        "std_lst_c": round(std_lst, 2),
        "reference_lst_c": round(ref_lst, 2),
        "uhi_intensity_c": round(uhi_intensity, 2),
        "reference_method": ref_method,
        "bounds_json": render_info["bounds_wgs84"],
        "legend_min_c": render_info["legend_min_c"],
        "legend_max_c": render_info["legend_max_c"],
        "observation_date": meta["dates"][idx],
        "grid_shape": [int(pred_lst.shape[0]), int(pred_lst.shape[1])],
    }
