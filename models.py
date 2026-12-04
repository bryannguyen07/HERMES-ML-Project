"""Dual-wrist DeepConvLSTM (Ordonez & Roggen 2016), following the HARMES IMU baseline."""
import torch
import torch.nn as nn


class DeepConvLSTMEncoder(nn.Module):
    """4 temporal conv layers learn local motion patterns, an LSTM models their order.
    Input (B, T, 6) -> embedding (B, hidden)."""

    def __init__(self, in_ch=6, filters=64, kernel_size=5, n_conv=4, hidden=128):
        super().__init__()
        layers, c = [], in_ch
        for _ in range(n_conv):
            layers += [nn.Conv1d(c, filters, kernel_size, padding=kernel_size // 2), nn.ReLU()]
            c = filters
        self.conv = nn.Sequential(*layers)
        self.lstm = nn.LSTM(filters, hidden, batch_first=True)

    def forward(self, x):                       # x: (B, T, C)
        x = self.conv(x.transpose(1, 2))        # Conv1d wants (B, C, T)
        out, _ = self.lstm(x.transpose(1, 2))   # back to (B, T, filters)
        return out[:, -1]                       # last time step summarises the window


class DualWristDCL(nn.Module):
    """Encode each wrist, concatenate the two embeddings, classify with a small MLP head."""

    def __init__(self, n_classes, hidden=128, dropout=0.3, shared_encoder=True,
                 conv_filters=64, kernel_size=5, n_conv=4, wrists=("left", "right"), **_):
        super().__init__()
        self.wrists = wrists
        make = lambda: DeepConvLSTMEncoder(6, conv_filters, kernel_size, n_conv, hidden)
        enc = make()
        self.enc = nn.ModuleDict({w: enc if shared_encoder else make() for w in wrists})
        self.head = nn.Sequential(
            nn.Linear(hidden * len(wrists), 256), nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(256, n_classes),
        )

    def forward(self, xl, xr):
        x = {"left": xl, "right": xr}
        z = torch.cat([self.enc[w](x[w]) for w in self.wrists], dim=1)
        return self.head(z)


def count_params(model):
    return sum(p.numel() for p in model.parameters() if p.requires_grad)
