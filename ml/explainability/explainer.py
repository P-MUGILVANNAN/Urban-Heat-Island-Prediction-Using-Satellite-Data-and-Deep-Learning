from pathlib import Path
from typing import Any, Dict

import numpy as np
import torch

from ml.models.baseline import RandomForestLSTModel
from ml.models.cnn import SpatialLSTCNN


def compute_cnn_gradcam(
    checkpoint_path: Path,
    input_tensor: np.ndarray,
    device_str: str = "cpu",
) -> np.ndarray:
    """Compute spatial Grad-CAM importance map for SpatialLSTCNN bottleneck layer."""
    device = torch.device(device_str)
    ckpt = torch.load(checkpoint_path, map_location=device, weights_only=True)
    model = SpatialLSTCNN(
        in_channels=ckpt["in_channels"],
        base_channels=ckpt.get("base_channels", 32),
    ).to(device)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    activations = []
    gradients = []

    def fwd_hook(_mod, _inp, out):
        activations.append(out)

    def bwd_hook(_mod, _grad_in, grad_out):
        gradients.append(grad_out[0])

    h1 = model.bottleneck.register_forward_hook(fwd_hook)
    h2 = model.bottleneck.register_full_backward_hook(bwd_hook)

    x = torch.from_numpy(input_tensor[None, ...]).float().to(device)
    x.requires_grad_(True)
    out = model(x)
    score = out.mean()
    model.zero_grad()
    score.backward()

    h1.remove()
    h2.remove()

    act = activations[0].detach()[0]       # (C, h, w)
    grad = gradients[0].detach()[0]        # (C, h, w)
    weights = grad.mean(dim=(1, 2), keepdim=True)
    cam = torch.relu((weights * act).sum(dim=0))
    cam_np = cam.cpu().numpy()
    if cam_np.max() > 0:
        cam_np = cam_np / cam_np.max()
    return cam_np


def compute_rf_feature_importance(checkpoint_path: Path) -> Dict[str, Any]:
    model = RandomForestLSTModel.load(checkpoint_path)
    return {
        "method": "tree_impurity_importance",
        "importances": model.feature_importances(),
    }
