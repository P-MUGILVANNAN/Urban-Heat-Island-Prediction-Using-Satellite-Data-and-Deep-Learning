from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import torch
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

from ml.models.baseline import RandomForestLSTModel
from ml.models.cnn import SpatialLSTCNN
from ml.models.cnn_lstm import TemporalLSTCNNLSTM
from ml.training.trainer import _extract_sequence_patches, _extract_spatial_patches, resolve_device


def _compute_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, Any]:
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(root_mean_squared_error(y_true, y_pred))
    r2 = float(r2_score(y_true, y_pred))
    residuals = y_pred - y_true
    bias = float(np.mean(residuals))

    # Subsample scatter points for visualization (max 400 points)
    n = len(y_true)
    step = max(1, n // 400)
    scatter = [
        {"actual": round(float(a), 2), "predicted": round(float(p), 2)}
        for a, p in zip(y_true[::step][:400], y_pred[::step][:400])
    ]

    hist_counts, hist_edges = np.histogram(residuals, bins=12)
    residual_hist = [
        {
            "bin": f"{hist_edges[i]:.2f}..{hist_edges[i+1]:.2f}",
            "count": int(hist_counts[i]),
        }
        for i in range(len(hist_counts))
    ]

    return {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "r2_score": round(r2, 4),
        "bias_mean_error": round(bias, 4),
        "sample_count": int(n),
        "details": {
            "residual_std": round(float(np.std(residuals)), 4),
            "residual_p95_abs": round(float(np.percentile(np.abs(residuals), 95)), 4),
            "scatter_samples": scatter,
            "residual_histogram": residual_hist,
        },
    }


def evaluate_checkpoint(
    architecture: str,
    checkpoint_path: Path,
    dataset_npz_path: Path,
    device_str: str = "auto",
) -> Dict[str, Any]:
    data = np.load(dataset_npz_path)
    X, y, mask = data["X"], data["y"], data["mask"].astype(bool)
    test_blocks = data["test_blocks"]
    patch_size = int(data["patch_size"][0])

    if architecture == "random_forest":
        model = RandomForestLSTModel.load(checkpoint_path)
        X_te, y_te, m_te = _extract_spatial_patches(X, y, mask, test_blocks, patch_size)
        c = X_te.shape[1]
        X_flat = np.transpose(X_te, (0, 2, 3, 1))[m_te.astype(bool)].reshape(-1, c)
        y_flat = y_te[m_te.astype(bool)].reshape(-1)
        preds = model.predict(X_flat)
        metrics = _compute_metrics(y_flat, preds)
        metrics["task_type"] = "spatial_estimation"
        metrics["details"]["feature_importances"] = model.feature_importances()
        return metrics

    device = resolve_device(device_str)
    ckpt = torch.load(checkpoint_path, map_location=device, weights_only=True)

    if architecture == "cnn":
        model = SpatialLSTCNN(
            in_channels=ckpt["in_channels"],
            base_channels=ckpt.get("base_channels", 32),
        ).to(device)
        model.load_state_dict(ckpt["state_dict"])
        model.eval()
        X_te, y_te, m_te = _extract_spatial_patches(X, y, mask, test_blocks, patch_size)
        with torch.no_grad():
            pred_t = model(torch.from_numpy(X_te).float().to(device)).squeeze(1).cpu().numpy()
        y_flat = y_te[m_te.astype(bool)].reshape(-1)
        p_flat = pred_t[m_te.astype(bool)].reshape(-1)
        metrics = _compute_metrics(y_flat, p_flat)
        metrics["task_type"] = "spatial_estimation"
        return metrics

    if architecture == "cnn_lstm":
        seq_len = ckpt.get("sequence_length", 3)
        model = TemporalLSTCNNLSTM(
            in_channels=ckpt["in_channels"],
            hidden_dim=ckpt.get("hidden_dim", 64),
        ).to(device)
        model.load_state_dict(ckpt["state_dict"])
        model.eval()
        X_te, y_te, m_te = _extract_sequence_patches(X, y, mask, test_blocks, patch_size, seq_len)
        with torch.no_grad():
            pred_t = model(torch.from_numpy(X_te).float().to(device)).squeeze(1).cpu().numpy()
        y_flat = y_te[m_te.astype(bool)].reshape(-1)
        p_flat = pred_t[m_te.astype(bool)].reshape(-1)
        metrics = _compute_metrics(y_flat, p_flat)
        metrics["task_type"] = "temporal_forecasting"
        return metrics

    raise ValueError(f"Unsupported architecture: {architecture}")
