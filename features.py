"""Hand-crafted features for the Random Forest baseline: 6 statistics x 12 channels = 72."""
import numpy as np

STATS = ["mean", "std", "min", "max", "rms", "mad"]   # mad = mean absolute difference
CHANNELS = [f"{w}_{s}_{a}" for w in ("L", "R") for s in ("acc", "gyro") for a in "xyz"]


def window_features(X: np.ndarray) -> np.ndarray:
    """X: (n_windows, T, channels) -> (n_windows, 6 * channels)."""
    return np.concatenate([
        X.mean(axis=1),
        X.std(axis=1),
        X.min(axis=1),
        X.max(axis=1),
        np.sqrt((X ** 2).mean(axis=1)),
        np.abs(np.diff(X, axis=1)).mean(axis=1),
    ], axis=1).astype(np.float32)


def make_features(XL, XR, wrist="both"):
    """Features for the left wrist, right wrist, or both (12 channels -> 72 features)."""
    X = {"left": XL, "right": XR, "both": np.concatenate([XL, XR], axis=2)}[wrist]
    return window_features(X)


def feature_names(wrist="both"):
    ch = [c for c in CHANNELS if wrist == "both" or c.startswith(wrist[0].upper())]
    return [f"{s}:{c}" for s in STATS for c in ch]
