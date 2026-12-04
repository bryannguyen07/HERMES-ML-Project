"""All settings for the HARMES IMU experiments live here.

Edit DATA_PATH to point at the preprocessed HARMES pickle (or a folder of
per-participant pickles). Everything else has sensible defaults.
"""
from pathlib import Path

# ----------------------------------------------------------------- paths
DATA_PATH = Path("data/dataset.pkl")      # file (.pkl / .pkl.xz) or folder of .pkl files
CACHE_DIR = Path("cache")                 # windowed arrays (.npz) are cached here
RESULTS_DIR = Path("results")             # metrics, tuning tables, figures
FIG_DIR = RESULTS_DIR / "figures"

# Keys inside each recording dict of the authors' export
KEY_IMU_L, KEY_IMU_R, KEY_LABELS, KEY_REC_ID = "IMU_L", "IMU_R", "Labels", "rec_id"
IMU_COLS = ["acc_x", "acc_y", "acc_z", "gyro_x", "gyro_y", "gyro_z"]
TS_COL = "ts_sync"                        # synchronized timestamp in ms (t = 0 at the three claps)

# ----------------------------------------------------------------- labels
# Same order as the HARMES reference code. "Null" = no labelled activity.
CLASSES = [
    "Null", "Floor cleaning", "Making tea", "Vacuum cleaning", "Window cleaning",
    "Brushing teeth", "Washing dishes", "Cutting vegetables", "Putting away the dishes",
    "Cleaning out the dishwasher", "Watering plant", "Cleaning table", "Washing hands",
    "Drinking", "Cream hands", "Disinfecting hands",
]
INCLUDE_NULL = True        # keep Null windows as a 16th class (as in the paper)
# A recording whose labelled time is mostly *unknown* activities (e.g. the free-form
# hour: baking, laundry, ...) is skipped, so the free-form data stays out of training.
MAX_UNKNOWN_LABEL_FRACTION = 0.5

# ----------------------------------------------------------------- windowing
FS = 50                    # Hz after the authors' resampling
WINDOW_S = 5               # default window length in seconds (non-overlapping)
WINDOW_CANDIDATES = [5, 10]

# ----------------------------------------------------------------- split
N_VAL_PARTICIPANTS = 2     # per fold: 1 test, 2 validation, 17 train
TUNING_FOLDS = 3           # hyperparameters are chosen on the first N folds only
SEED = 42

# ----------------------------------------------------------------- Random Forest (baseline)
RF_GRID = {
    "n_estimators": [100, 300],
    "max_depth": [None, 20],
    "min_samples_leaf": [1, 3, 5],
}
RF_FIXED = {"max_features": "sqrt", "class_weight": "balanced_subsample", "n_jobs": -1}

# ----------------------------------------------------------------- DeepConvLSTM
DCL_GRID = {
    "lr": [1e-3, 3e-4],
    "hidden": [64, 128],
    "dropout": [0.3, 0.5],
}
DCL_FIXED = {
    "conv_filters": 64, "kernel_size": 5, "n_conv": 4,
    "weight_decay": 1e-4,          # L2 regularization
    "batch_size": 64,
    "max_epochs": 35,              # paper trains 35 epochs
    "patience": 6,                 # early stopping on validation macro F1
    "shared_encoder": True,        # one encoder applied to both wrists (as in the paper)
}
DCL_TUNING_FOLDS = 2       # the neural grid is expensive: tune on fewer folds
