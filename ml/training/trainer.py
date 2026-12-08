import hashlib
import json
import logging
import random
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

from ml.models.baseline import RandomForestLSTModel
from ml.models.cnn import SpatialLSTCNN
from ml.models.cnn_lstm import TemporalLSTCNNLSTM

logger = logging.getLogger(__name__)


def set_seed(seed: int = 42) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def resolve_device(requested: str = "auto") -> torch.device:
    if requested == "cpu":
        return torch.device("cpu")
    if requested == "cuda" and torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _extract_spatial_patches(
    X: np.ndarray,
    y: np.ndarray,
    mask: np.ndarray,
    blocks: np.ndarray,
    patch_size: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Extract (N, C, ph, pw) patches from non-overlapping spatial blocks across all timesteps."""
    xs, ys, ms = [], [], []
    for t in range(X.shape[0]):
        for r, c in blocks:
            r0, r1 = int(r) * patch_size, (int(r) + 1) * patch_size
            c0, c1 = int(c) * patch_size, (int(c) + 1) * patch_size
            m_patch = mask[t, r0:r1, c0:c1]
            if np.mean(m_patch) < 0.1:
                continue
            xs.append(X[t, :, r0:r1, c0:c1])
            ys.append(y[t, r0:r1, c0:c1])
            ms.append(m_patch)
    if not xs:
        raise ValueError("No valid spatial patches found for split.")
    return np.stack(xs, axis=0), np.stack(ys, axis=0), np.stack(ms, axis=0)


def _extract_sequence_patches(
    X: np.ndarray,
    y: np.ndarray,
    mask: np.ndarray,
    blocks: np.ndarray,
    patch_size: int,
    seq_len: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Extract (N, seq_len, C, ph, pw) temporal sequences predicting the next timestep."""
    t_total = X.shape[0]
    if t_total <= seq_len:
        # Use available history with seq_len = t_total - 1
        seq_len = max(1, t_total - 1)
    if t_total < 2:
        raise ValueError("CNN-LSTM requires at least 2 chronological satellite scenes.")

    xs, ys, ms = [], [], []
    for t_target in range(seq_len, t_total):
        t_start = t_target - seq_len
        for r, c in blocks:
            r0, r1 = int(r) * patch_size, (int(r) + 1) * patch_size
            c0, c1 = int(c) * patch_size, (int(c) + 1) * patch_size
            m_target = mask[t_target, r0:r1, c0:c1]
            if np.mean(m_target) < 0.1:
                continue
            xs.append(X[t_start:t_target, :, r0:r1, c0:c1])
            ys.append(y[t_target, r0:r1, c0:c1])
            ms.append(m_target)
    if not xs:
        raise ValueError("No valid temporal sequence patches found.")
    return np.stack(xs, axis=0), np.stack(ys, axis=0), np.stack(ms, axis=0)


def masked_mse_loss(pred: torch.Tensor, target: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    diff = (pred.squeeze(1) - target) ** 2
    valid = mask.float()
    return (diff * valid).sum() / (valid.sum() + 1e-6)


def train_baseline_model(
    dataset_npz_path: Path,
    checkpoint_dir: Path,
    n_estimators: int = 100,
    max_depth: int = 16,
    seed: int = 42,
) -> Dict[str, Any]:
    set_seed(seed)
    data = np.load(dataset_npz_path)
    X, y, mask = data["X"], data["y"], data["mask"].astype(bool)
    train_blocks = data["train_blocks"]
    val_blocks = data["val_blocks"]
    patch_size = int(data["patch_size"][0])

    X_tr_p, y_tr_p, m_tr_p = _extract_spatial_patches(X, y, mask, train_blocks, patch_size)
    X_val_p, y_val_p, m_val_p = _extract_spatial_patches(X, y, mask, val_blocks, patch_size)

    c = X_tr_p.shape[1]
    X_tr_flat = np.transpose(X_tr_p, (0, 2, 3, 1))[m_tr_p.astype(bool)].reshape(-1, c)
    y_tr_flat = y_tr_p[m_tr_p.astype(bool)].reshape(-1)

    X_val_flat = np.transpose(X_val_p, (0, 2, 3, 1))[m_val_p.astype(bool)].reshape(-1, c)
    y_val_flat = y_val_p[m_val_p.astype(bool)].reshape(-1)

    model = RandomForestLSTModel(n_estimators=n_estimators, max_depth=max_depth, random_state=seed)
    model.fit(X_tr_flat, y_tr_flat, seed=seed)

    tr_pred = model.predict(X_tr_flat[: min(20000, len(X_tr_flat))])
    tr_mse = float(np.mean((tr_pred - y_tr_flat[: len(tr_pred)]) ** 2))
    val_pred = model.predict(X_val_flat)
    val_mse = float(np.mean((val_pred - y_val_flat) ** 2))

    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = checkpoint_dir / "baseline_rf.joblib"
    model.save(ckpt_path)

    return {
        "architecture": "random_forest",
        "device": "cpu",
        "epochs_completed": 1,
        "train_loss": round(tr_mse, 4),
        "val_loss": round(val_mse, 4),
        "best_val_loss": round(val_mse, 4),
        "history": [{"epoch": 1, "train_loss": round(tr_mse, 4), "val_loss": round(val_mse, 4)}],
        "best_checkpoint_path": str(ckpt_path),
        "checksum_sha256": _file_sha256(ckpt_path),
        "feature_importances": model.feature_importances(),
    }


def train_cnn_model(
    dataset_npz_path: Path,
    checkpoint_dir: Path,
    epochs: int = 25,
    batch_size: int = 8,
    learning_rate: float = 1e-3,
    base_channels: int = 32,
    patience: int = 6,
    device_str: str = "auto",
    seed: int = 42,
    progress_cb: Optional[Callable[[int, float, float], bool]] = None,
) -> Dict[str, Any]:
    set_seed(seed)
    device = resolve_device(device_str)
    data = np.load(dataset_npz_path)
    X, y, mask = data["X"], data["y"], data["mask"].astype(bool)
    train_blocks = data["train_blocks"]
    val_blocks = data["val_blocks"]
    patch_size = int(data["patch_size"][0])

    X_tr, y_tr, m_tr = _extract_spatial_patches(X, y, mask, train_blocks, patch_size)
    X_val, y_val, m_val = _extract_spatial_patches(X, y, mask, val_blocks, patch_size)

    tr_loader = DataLoader(
        TensorDataset(torch.from_numpy(X_tr).float(), torch.from_numpy(y_tr).float(), torch.from_numpy(m_tr).bool()),
        batch_size=batch_size,
        shuffle=True,
    )
    val_loader = DataLoader(
        TensorDataset(torch.from_numpy(X_val).float(), torch.from_numpy(y_val).float(), torch.from_numpy(m_val).bool()),
        batch_size=batch_size,
        shuffle=False,
    )

    model = SpatialLSTCNN(in_channels=X.shape[1], base_channels=base_channels).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, mode="min", factor=0.5, patience=3)

    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    best_ckpt = checkpoint_dir / "cnn_best.pt"
    best_val = float("inf")
    no_improve = 0
    history: List[Dict[str, float]] = []

    for epoch in range(1, epochs + 1):
        model.train()
        tr_losses = []
        for bx, by, bm in tr_loader:
            bx, by, bm = bx.to(device), by.to(device), bm.to(device)
            optimizer.zero_grad()
            pred = model(bx)
            loss = masked_mse_loss(pred, by, bm)
            loss.backward()
            optimizer.step()
            tr_losses.append(float(loss.item()))

        model.eval()
        val_losses = []
        with torch.no_grad():
            for bx, by, bm in val_loader:
                bx, by, bm = bx.to(device), by.to(device), bm.to(device)
                pred = model(bx)
                val_losses.append(float(masked_mse_loss(pred, by, bm).item()))

        tr_loss = float(np.mean(tr_losses))
        val_loss = float(np.mean(val_losses))
        scheduler.step(val_loss)

        history.append({"epoch": epoch, "train_loss": round(tr_loss, 4), "val_loss": round(val_loss, 4)})
        if val_loss < best_val:
            best_val = val_loss
            no_improve = 0
            torch.save(
                {
                    "architecture": "cnn",
                    "in_channels": int(X.shape[1]),
                    "base_channels": base_channels,
                    "epoch": epoch,
                    "val_loss": best_val,
                    "state_dict": model.state_dict(),
                },
                best_ckpt,
            )
        else:
            no_improve += 1

        if progress_cb and not progress_cb(epoch, tr_loss, val_loss):
            break
        if no_improve >= patience:
            break

    return {
        "architecture": "cnn",
        "device": str(device),
        "epochs_completed": len(history),
        "train_loss": history[-1]["train_loss"],
        "val_loss": history[-1]["val_loss"],
        "best_val_loss": round(best_val, 4),
        "history": history,
        "best_checkpoint_path": str(best_ckpt),
        "checksum_sha256": _file_sha256(best_ckpt),
    }


def train_cnn_lstm_model(
    dataset_npz_path: Path,
    checkpoint_dir: Path,
    sequence_length: int = 3,
    epochs: int = 25,
    batch_size: int = 4,
    learning_rate: float = 1e-3,
    hidden_dim: int = 64,
    patience: int = 6,
    device_str: str = "auto",
    seed: int = 42,
    progress_cb: Optional[Callable[[int, float, float], bool]] = None,
) -> Dict[str, Any]:
    set_seed(seed)
    device = resolve_device(device_str)
    data = np.load(dataset_npz_path)
    X, y, mask = data["X"], data["y"], data["mask"].astype(bool)
    train_blocks = data["train_blocks"]
    val_blocks = data["val_blocks"]
    patch_size = int(data["patch_size"][0])

    eff_seq_len = min(sequence_length, max(1, X.shape[0] - 1))
    X_tr, y_tr, m_tr = _extract_sequence_patches(X, y, mask, train_blocks, patch_size, eff_seq_len)
    X_val, y_val, m_val = _extract_sequence_patches(X, y, mask, val_blocks, patch_size, eff_seq_len)

    tr_loader = DataLoader(
        TensorDataset(torch.from_numpy(X_tr).float(), torch.from_numpy(y_tr).float(), torch.from_numpy(m_tr).bool()),
        batch_size=batch_size,
        shuffle=True,
    )
    val_loader = DataLoader(
        TensorDataset(torch.from_numpy(X_val).float(), torch.from_numpy(y_val).float(), torch.from_numpy(m_val).bool()),
        batch_size=batch_size,
        shuffle=False,
    )

    model = TemporalLSTCNNLSTM(in_channels=X.shape[1], hidden_dim=hidden_dim).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, mode="min", factor=0.5, patience=3)

    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    best_ckpt = checkpoint_dir / "cnn_lstm_best.pt"
    best_val = float("inf")
    no_improve = 0
    history: List[Dict[str, float]] = []

    for epoch in range(1, epochs + 1):
        model.train()
        tr_losses = []
        for bx, by, bm in tr_loader:
            bx, by, bm = bx.to(device), by.to(device), bm.to(device)
            optimizer.zero_grad()
            pred = model(bx)
            loss = masked_mse_loss(pred, by, bm)
            loss.backward()
            optimizer.step()
            tr_losses.append(float(loss.item()))

        model.eval()
        val_losses = []
        with torch.no_grad():
            for bx, by, bm in val_loader:
                bx, by, bm = bx.to(device), by.to(device), bm.to(device)
                pred = model(bx)
                val_losses.append(float(masked_mse_loss(pred, by, bm).item()))

        tr_loss = float(np.mean(tr_losses))
        val_loss = float(np.mean(val_losses))
        scheduler.step(val_loss)

        history.append({"epoch": epoch, "train_loss": round(tr_loss, 4), "val_loss": round(val_loss, 4)})
        if val_loss < best_val:
            best_val = val_loss
            no_improve = 0
            torch.save(
                {
                    "architecture": "cnn_lstm",
                    "in_channels": int(X.shape[1]),
                    "hidden_dim": hidden_dim,
                    "sequence_length": eff_seq_len,
                    "epoch": epoch,
                    "val_loss": best_val,
                    "state_dict": model.state_dict(),
                },
                best_ckpt,
            )
        else:
            no_improve += 1

        if progress_cb and not progress_cb(epoch, tr_loss, val_loss):
            break
        if no_improve >= patience:
            break

    return {
        "architecture": "cnn_lstm",
        "device": str(device),
        "sequence_length_used": eff_seq_len,
        "epochs_completed": len(history),
        "train_loss": history[-1]["train_loss"],
        "val_loss": history[-1]["val_loss"],
        "best_val_loss": round(best_val, 4),
        "history": history,
        "best_checkpoint_path": str(best_ckpt),
        "checksum_sha256": _file_sha256(best_ckpt),
    }
