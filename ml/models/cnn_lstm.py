import torch
import torch.nn as nn


class TemporalLSTCNNLSTM(nn.Module):
    """
    Hybrid CNN-LSTM for spatio-temporal Land Surface Temperature forecasting.
    Input:  (B, T, C, H, W) historical satellite + climate feature sequence
    Output: (B, 1, H, W) predicted future LST raster
    """

    def __init__(
        self,
        in_channels: int = 6,
        spatial_dim: int = 32,
        hidden_dim: int = 64,
        lstm_layers: int = 1,
    ):
        super().__init__()
        self.in_channels = in_channels
        self.spatial_dim = spatial_dim
        self.hidden_dim = hidden_dim

        # Shared spatial CNN encoder (downsamples H, W by 4x)
        self.encoder = nn.Sequential(
            nn.Conv2d(in_channels, spatial_dim, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(spatial_dim),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(spatial_dim, spatial_dim * 2, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(spatial_dim * 2),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
        )

        self.lstm = nn.LSTM(
            input_size=spatial_dim * 2,
            hidden_size=hidden_dim,
            num_layers=lstm_layers,
            batch_first=True,
        )

        # Spatial decoder back to full H, W resolution
        self.decoder = nn.Sequential(
            nn.ConvTranspose2d(hidden_dim, spatial_dim * 2, kernel_size=2, stride=2),
            nn.BatchNorm2d(spatial_dim * 2),
            nn.ReLU(inplace=True),
            nn.ConvTranspose2d(spatial_dim * 2, spatial_dim, kernel_size=2, stride=2),
            nn.BatchNorm2d(spatial_dim),
            nn.ReLU(inplace=True),
            nn.Conv2d(spatial_dim, 1, kernel_size=1),
        )
        nn.init.constant_(self.decoder[-1].bias, 30.0)

    def forward(self, x_seq: torch.Tensor) -> torch.Tensor:
        # x_seq: (B, T, C, H, W)
        b, t, c, h, w = x_seq.shape
        flat_x = x_seq.view(b * t, c, h, w)
        enc = self.encoder(flat_x)  # (B*T, F, h4, w4)
        _, f_dim, h4, w4 = enc.shape

        enc = enc.view(b, t, f_dim, h4, w4)
        # Rearrange to (B * h4 * w4, T, F) for pixel-location temporal LSTM
        seq_tokens = enc.permute(0, 3, 4, 1, 2).contiguous().view(b * h4 * w4, t, f_dim)
        lstm_out, _ = self.lstm(seq_tokens)
        last_hidden = lstm_out[:, -1, :]  # (B * h4 * w4, hidden_dim)

        spatial_hidden = last_hidden.view(b, h4, w4, self.hidden_dim).permute(0, 3, 1, 2).contiguous()
        return self.decoder(spatial_hidden)
