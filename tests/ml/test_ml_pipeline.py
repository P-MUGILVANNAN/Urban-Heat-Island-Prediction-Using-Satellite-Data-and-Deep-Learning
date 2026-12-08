import numpy as np
import pandas as pd
import torch

from ml.features.extractor import compute_ndbi, compute_ndvi, compute_ndwi
from ml.models.cnn import SpatialLSTCNN
from ml.models.cnn_lstm import TemporalLSTCNNLSTM
from ml.preprocessing.pipeline import (
    compute_cloud_mask,
    match_climate_to_timestamp,
    scale_landsat_lst_celsius,
)
from ml.training.trainer import masked_mse_loss


def test_spectral_indices_correctness():
    nir = np.array([[0.4, 0.2], [0.1, 0.5]], dtype=np.float32)
    red = np.array([[0.1, 0.2], [0.3, 0.1]], dtype=np.float32)
    swir = np.array([[0.2, 0.3], [0.4, 0.2]], dtype=np.float32)
    green = np.array([[0.2, 0.1], [0.3, 0.2]], dtype=np.float32)

    ndvi = compute_ndvi(nir, red)
    ndbi = compute_ndbi(swir, nir)
    ndwi = compute_ndwi(green, nir)

    assert np.isclose(ndvi[0, 0], (0.4 - 0.1) / (0.4 + 0.1), atol=1e-4)
    assert np.isclose(ndbi[0, 0], (0.2 - 0.4) / (0.2 + 0.4), atol=1e-4)
    assert np.isclose(ndwi[0, 0], (0.2 - 0.4) / (0.2 + 0.4), atol=1e-4)
    assert ndvi.min() >= -1.0 and ndvi.max() <= 1.0
    assert ndbi.min() >= -1.0 and ndbi.max() <= 1.0


def test_landsat_temperature_conversion_and_cloud_mask():
    # DN=45100 -> 45100*0.00341802 + 149.0 = 303.1527 K -> ~30.0 C
    dn = np.array([[45100, 0]], dtype=np.uint16)
    lst_c = scale_landsat_lst_celsius(dn)
    assert np.isclose(lst_c[0, 0], 30.0, atol=0.05)

    qa = np.array([[0, 8, 16]], dtype=np.uint16)  # 0=clear, 8=cloud, 16=shadow
    mask = compute_cloud_mask(qa)
    assert bool(mask[0, 0]) is True
    assert bool(mask[0, 1]) is False
    assert bool(mask[0, 2]) is False


def test_temporal_alignment_no_future_leakage():
    df = pd.DataFrame(
        [
            {"observed_at": "2024-01-15T10:30:00Z", "air_temp_c": 24.0},
            {"observed_at": "2024-01-20T10:30:00Z", "air_temp_c": 29.5},
        ]
    )
    matched = match_climate_to_timestamp("2024-01-16T05:00:00Z", df)
    assert matched["air_temp_c"] == 24.0


def test_cnn_and_cnn_lstm_forward_and_loss():
    cnn = SpatialLSTCNN(in_channels=6, base_channels=16)
    x = torch.randn(2, 6, 64, 64)
    out = cnn(x)
    assert out.shape == (2, 1, 64, 64)

    target = torch.full((2, 64, 64), 31.0)
    mask = torch.ones((2, 64, 64), dtype=torch.bool)
    loss = masked_mse_loss(out, target, mask)
    assert torch.isfinite(loss) and loss.item() >= 0.0

    lstm_model = TemporalLSTCNNLSTM(in_channels=6, spatial_dim=16, hidden_dim=32)
    x_seq = torch.randn(2, 3, 6, 64, 64)
    out_seq = lstm_model(x_seq)
    assert out_seq.shape == (2, 1, 64, 64)
