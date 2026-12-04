# HARMES wrist-IMU activity recognition: final project code

Random Forest baseline vs. dual-wrist DeepConvLSTM, leave-one-participant-out on HARMES.
The final slides are generated from the results, so every number in the deck comes from your own runs.

## 1. Setup

The HERMES dataset can be found on this website: https://zenodo.org/records/19425719
Download it and move the folder to the same directory level as this one.

```bash
pip install -r requirements.txt
```

Open `config.py` and set `DATA_PATH` to your preprocessed HARMES file (`dataset.pkl`, `.pkl.xz`,
or a folder of per-participant `.pkl` files). Or pass `--data path/to/file` to every command.

## 2. Run the experiments (in this order)

```bash
python run.py env        # hardware + library versions      -> results/env.json
python run.py inspect    # look at the file FIRST            -> results/inspection.json
python run.py windows    # 5 s and 10 s windows               -> cache/windows_ws*.npz
python run.py dummy      # chance level, 20 folds
python run.py tune-rf    # RF grid + window length            -> results/tuning_rf.csv, best_rf.json
python run.py rf         # RF 20 folds + left/right-only ablation
python run.py tune-dcl   # DeepConvLSTM grid (8 configs x 2 folds) -> tuning_dcl.csv, best_dcl.json
python run.py dcl        # DeepConvLSTM 20 folds
python run.py report     # summary.json + figures/*.png
python build_deck.py     # -> HARMES_final_presentation.pptx
```

`python run.py all` does everything except the deck. Each finished fold is saved to
`results/runs/<model>/fold_XX.json`, so if a run stops you can re-run the same command and it continues.

`build_deck.py` prints every value that is still `TBD`. You can rebuild the deck at any time,
for example after the Random Forest runs and before the DeepConvLSTM finishes.

## 3. If `inspect` fails

The loader expects the authors' export format: `{participant: [recording, ...]}` where each recording is
a dict with `IMU_L`, `IMU_R` (DataFrames with `acc_x..gyro_z` and `ts_sync` in ms) and `Labels`
(rows with `Type` = start/end, `Description`, `ts_sync`). If your file uses different key or column names,
change the `KEY_*`, `IMU_COLS` or `TS_COL` settings in `config.py`.

## 4. Run time

The Random Forest steps take minutes. The DeepConvLSTM is the slow part:

- On a GPU (Google Colab T4 is fine), the full tuning and 20 folds take a few hours.
- On a laptop CPU it can take a day or more. Ways to cut it down:
  - set `DCL_GRID` to fewer values
  - lower `max_epochs`
  - run `python run.py dcl --max-folds 5` and say in the talk that the DeepConvLSTM was evaluated on 5 folds

Colab: upload this folder and the data file, then run `!pip install -r requirements.txt` and the commands above.

## Files

| File | What it does |
|---|---|
| `config.py` | paths, classes, windows, hyperparameter grids |
| `data.py` | loading, inspection, windowing, per-participant z-score, LOPO folds |
| `features.py` | 72 statistical features for the Random Forest |
| `models.py` | DeepConvLSTM encoder + dual-wrist classifier |
| `experiments.py` | metrics, tuning, 20-fold training/evaluation, environment logging |
| `report.py` | summary.json, per-class F1, confusion matrices, paired Wilcoxon test, figures |
| `build_deck.py` | builds the final slides from the results |
