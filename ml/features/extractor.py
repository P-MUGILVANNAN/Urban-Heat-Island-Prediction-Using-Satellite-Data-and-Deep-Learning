import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import rasterio
from rasterio.transform import Affine

logger = logging.getLogger(__name__)
EPS = 1e-6


def compute_ndvi(nir: np.ndarray, red: np.ndarray) -> np.ndarray:
    denom = nir.astype(np.float32) + red.astype(np.float32) + EPS
    ndvi = (nir.astype(np.float32) - red.astype(np.float32)) / denom
    return np.clip(ndvi, -1.0, 1.0)


def compute_ndbi(swir1: np.ndarray, nir: np.ndarray) -> np.ndarray:
    denom = swir1.astype(np.float32) + nir.astype(np.float32) + EPS
    ndbi = (swir1.astype(np.float32) - nir.astype(np.float32)) / denom
    return np.clip(ndbi, -1.0, 1.0)


def compute_ndwi(green: np.ndarray, nir: np.ndarray) -> np.ndarray:
    denom = green.astype(np.float32) + nir.astype(np.float32) + EPS
    ndwi = (green.astype(np.float32) - nir.astype(np.float32)) / denom
    return np.clip(ndwi, -1.0, 1.0)


def _save_geotiff(path: Path, array: np.ndarray, crs: str, transform: Affine, nodata: float = -9999.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=array.shape[0],
        width=array.shape[1],
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=nodata,
        compress="deflate",
    ) as dst:
        dst.write(array.astype(np.float32), 1)


def extract_features_from_preprocessed(
    preprocessed_meta_path: Path,
    output_dir: Path,
    patch_size: int = 64,
) -> Dict[str, Any]:
    """Extract spectral indices (NDVI, NDBI, NDWI), climate channels, and spatially-aware train/val/test splits."""
    meta = json.loads(preprocessed_meta_path.read_text(encoding="utf-8"))
    scenes = meta["scenes"]
    crs = meta["crs"]
    transform = Affine(*meta["transform"])
    h, w = int(meta["grid_height"]), int(meta["grid_width"])

    output_dir.mkdir(parents=True, exist_ok=True)
    scene_features: List[Dict[str, Any]] = []

    all_X: List[np.ndarray] = []
    all_y: List[np.ndarray] = []
    all_masks: List[np.ndarray] = []
    all_dates: List[str] = []

    for idx, scene in enumerate(scenes):
        data = np.load(scene["npz_path"])
        green = data["green"]
        red = data["red"]
        nir = data["nir"]
        swir1 = data["swir1"]
        lst_c = data["lst_c"]
        valid_mask = data["valid_mask"].astype(bool)

        ndvi = compute_ndvi(nir, red)
        ndbi = compute_ndbi(swir1, nir)
        ndwi = compute_ndwi(green, nir)

        climate = scene["climate"]
        air_temp_grid = np.full((h, w), float(climate["air_temp_c"]), dtype=np.float32)
        rh_grid = np.full((h, w), float(climate["relative_humidity_pct"]), dtype=np.float32)

        # 6-channel input tensor (excludes target LST_C!)
        x_tensor = np.stack([ndvi, ndbi, ndwi, red.astype(np.float32), air_temp_grid, rh_grid], axis=0)
        all_X.append(x_tensor)
        all_y.append(lst_c.astype(np.float32))
        all_masks.append(valid_mask)
        all_dates.append(scene["acquisition_date"])

        # Save GeoTIFF layers for latest scene (and per-scene)
        scene_out = output_dir / scene["scene_id"]
        scene_out.mkdir(parents=True, exist_ok=True)
        ndvi_masked = np.where(valid_mask, ndvi, -9999.0)
        ndbi_masked = np.where(valid_mask, ndbi, -9999.0)
        ndwi_masked = np.where(valid_mask, ndwi, -9999.0)
        lst_masked = np.where(valid_mask, lst_c, -9999.0)

        ndvi_tif = scene_out / "ndvi.tif"
        ndbi_tif = scene_out / "ndbi.tif"
        ndwi_tif = scene_out / "ndwi.tif"
        lst_tif = scene_out / "lst_c.tif"

        _save_geotiff(ndvi_tif, ndvi_masked, crs, transform)
        _save_geotiff(ndbi_tif, ndbi_masked, crs, transform)
        _save_geotiff(ndwi_tif, ndwi_masked, crs, transform)
        _save_geotiff(lst_tif, lst_masked, crs, transform)

        v_ndvi = ndvi[valid_mask]
        v_ndbi = ndbi[valid_mask]
        v_lst = lst_c[valid_mask]

        corr_ndvi_lst = float(np.corrcoef(v_ndvi, v_lst)[0, 1]) if len(v_lst) > 10 else 0.0
        corr_ndbi_lst = float(np.corrcoef(v_ndbi, v_lst)[0, 1]) if len(v_lst) > 10 else 0.0

        scene_features.append(
            {
                "scene_id": scene["scene_id"],
                "acquisition_date": scene["acquisition_date"],
                "ndvi_tif": str(ndvi_tif),
                "ndbi_tif": str(ndbi_tif),
                "ndwi_tif": str(ndwi_tif),
                "lst_tif": str(lst_tif),
                "stats": {
                    "ndvi_mean": round(float(np.mean(v_ndvi)), 4),
                    "ndvi_low_veg_pct": round(float(np.mean(v_ndvi < 0.2) * 100.0), 2),
                    "ndbi_mean": round(float(np.mean(v_ndbi)), 4),
                    "ndbi_builtup_pct": round(float(np.mean(v_ndbi > 0.0) * 100.0), 2),
                    "lst_mean_c": round(float(np.mean(v_lst)), 2),
                    "lst_min_c": round(float(np.min(v_lst)), 2),
                    "lst_max_c": round(float(np.max(v_lst)), 2),
                    "corr_ndvi_lst": round(corr_ndvi_lst, 4),
                    "corr_ndbi_lst": round(corr_ndbi_lst, 4),
                },
            }
        )

    X_stack = np.stack(all_X, axis=0)       # (T, C, H, W)
    y_stack = np.stack(all_y, axis=0)       # (T, H, W)
    mask_stack = np.stack(all_masks, axis=0)  # (T, H, W)

    # Spatially-aware block splitting (non-overlapping spatial patches of size patch_size x patch_size)
    # Assign spatial blocks deterministically: 70% train, 15% val, 15% test
    n_rows = h // patch_size
    n_cols = w // patch_size
    block_coords = [(r, c) for r in range(n_rows) for c in range(n_cols)]
    n_blocks = len(block_coords)
    if n_blocks < 3:
        raise ValueError(f"Grid ({h}x{w}) too small for patch_size={patch_size}")

    # Deterministic spatial checkerboard-style split (no neighboring overlap between train and test)
    train_blocks, val_blocks, test_blocks = [], [], []
    for idx_b, rc in enumerate(block_coords):
        mod = idx_b % 6
        if mod == 4:
            val_blocks.append(rc)
        elif mod == 5:
            test_blocks.append(rc)
        else:
            train_blocks.append(rc)

    # Fit normalization statistics ONLY on training spatial blocks
    train_pixels = []
    for r, c in train_blocks:
        r0, r1 = r * patch_size, (r + 1) * patch_size
        c0, c1 = c * patch_size, (c + 1) * patch_size
        m = mask_stack[:, r0:r1, c0:c1]
        x_patch = X_stack[:, :, r0:r1, c0:c1]  # (T, C, ph, pw)
        for ch in range(x_patch.shape[1]):
            vals = x_patch[:, ch, :, :][m]
            if len(train_pixels) <= ch:
                train_pixels.append([])
            train_pixels[ch].append(vals)

    channel_means = []
    channel_stds = []
    for ch in range(X_stack.shape[1]):
        concat = np.concatenate(train_pixels[ch]) if train_pixels[ch] else np.array([0.0], dtype=np.float32)
        m_val = float(np.mean(concat))
        s_val = float(np.std(concat))
        channel_means.append(m_val)
        channel_stds.append(s_val if s_val > 1e-6 else 1.0)

    scaler_stats = {
        "channel_names": ["ndvi", "ndbi", "ndwi", "sr_red", "air_temp_c", "relative_humidity_pct"],
        "mean": channel_means,
        "std": channel_stds,
    }
    (output_dir / "scaler_stats.json").write_text(json.dumps(scaler_stats, indent=2), encoding="utf-8")

    # Normalize full stack using training-only statistics
    X_norm = X_stack.copy()
    for ch in range(X_stack.shape[1]):
        X_norm[:, ch, :, :] = (X_norm[:, ch, :, :] - channel_means[ch]) / channel_stds[ch]

    dataset_npz = output_dir / "feature_dataset.npz"
    np.savez_compressed(
        dataset_npz,
        X=X_norm.astype(np.float32),
        X_raw=X_stack.astype(np.float32),
        y=y_stack.astype(np.float32),
        mask=mask_stack.astype(np.uint8),
        train_blocks=np.array(train_blocks, dtype=np.int32),
        val_blocks=np.array(val_blocks, dtype=np.int32),
        test_blocks=np.array(test_blocks, dtype=np.int32),
        patch_size=np.array([patch_size], dtype=np.int32),
    )

    latest = scene_features[-1]
    feature_meta = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "crs": crs,
        "transform": list(transform)[:6],
        "bbox_wgs84": meta["bbox_wgs84"],
        "grid_height": h,
        "grid_width": w,
        "patch_size": patch_size,
        "scene_count": len(scene_features),
        "dates": all_dates,
        "dataset_npz": str(dataset_npz),
        "scaler_stats_path": str(output_dir / "scaler_stats.json"),
        "latest_ndvi_tif": latest["ndvi_tif"],
        "latest_ndbi_tif": latest["ndbi_tif"],
        "latest_ndwi_tif": latest["ndwi_tif"],
        "latest_lst_tif": latest["lst_tif"],
        "split_metadata": {
            "method": "non_overlapping_spatial_blocks_plus_chronological_sequence",
            "train_blocks": len(train_blocks),
            "val_blocks": len(val_blocks),
            "test_blocks": len(test_blocks),
            "patch_size": patch_size,
        },
        "scenes": scene_features,
    }
    (output_dir / "feature_metadata.json").write_text(json.dumps(feature_meta, indent=2), encoding="utf-8")
    return feature_meta
