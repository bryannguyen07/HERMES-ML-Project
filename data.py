"""Loading, inspecting and windowing the HARMES wrist-IMU data."""
import json
import lzma
import pickle
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

import config as C

CLASS_INDEX = {c.lower(): i for i, c in enumerate(C.CLASSES)}
NULL = CLASS_INDEX["null"]


# --------------------------------------------------------------------- loading
def _load_pickle(path: Path):
    opener = lzma.open if path.suffix == ".xz" else open
    with opener(path, "rb") as f:
        return pickle.load(f)


def load_raw(path=C.DATA_PATH):
    """Return {participant_id: [recording_dict, ...]} from one pickle or a folder of them."""
    path = Path(path)
    if path.is_dir():
        data = {}
        for f in sorted(path.glob("*.pkl*")):
            obj = _load_pickle(f)
            data.update(obj if isinstance(obj, dict) else {f.stem.split(".")[0]: obj})
        return data
    return _load_pickle(path)


def label_intervals(labels: pd.DataFrame) -> pd.DataFrame:
    """Pair the 'start' and 'end' rows of the live-annotation log into intervals."""
    labels = labels[~labels["Description"].astype(str).str.contains("deleted", na=False)]
    starts = labels[labels["Type"] == "start"].sort_values(C.TS_COL)
    ends = labels[labels["Type"] == "end"].sort_values(C.TS_COL)
    n = min(len(starts), len(ends))
    return pd.DataFrame({
        "label": starts["Description"].astype(str).str.strip().values[:n],
        "start": starts[C.TS_COL].values[:n],
        "end": ends[C.TS_COL].values[:n],
    })


def unknown_fraction(iv: pd.DataFrame) -> float:
    """Share of labelled time spent on activities outside the 15 classes (free-form hour)."""
    dur = (iv["end"] - iv["start"]).clip(lower=0)
    known = iv["label"].str.lower().isin(CLASS_INDEX)
    return float(dur[~known].sum() / max(dur.sum(), 1))


# --------------------------------------------------------------------- inspection
def inspect(path=C.DATA_PATH, out=C.RESULTS_DIR / "inspection.json"):
    """Print and save what is in the file: participants, recordings, rates, NaNs, labels."""
    raw = load_raw(path)
    report = {"participants": sorted(raw), "recordings": [], "label_seconds": Counter()}
    for pid, recs in sorted(raw.items()):
        for rec in recs:
            row = {"participant": pid, "rec_id": str(rec.get(C.KEY_REC_ID, "?"))}
            for side, key in (("L", C.KEY_IMU_L), ("R", C.KEY_IMU_R)):
                df = rec[key]
                ts = df[C.TS_COL].to_numpy()
                row[f"{side}_samples"] = len(df)
                row[f"{side}_minutes"] = round((ts[-1] - ts[0]) / 60000, 1)
                row[f"{side}_rate_hz"] = round(1000 / np.median(np.diff(ts)), 1)
                row[f"{side}_nan"] = int(df[C.IMU_COLS].isna().sum().sum())
            iv = label_intervals(rec[C.KEY_LABELS])
            row["intervals"] = len(iv)
            row["unknown_label_fraction"] = round(unknown_fraction(iv), 2)
            row["used"] = row["unknown_label_fraction"] <= C.MAX_UNKNOWN_LABEL_FRACTION
            if row["used"]:
                for lab, d in zip(iv["label"], iv["end"] - iv["start"]):
                    report["label_seconds"][lab] += float(d) / 1000
            report["recordings"].append(row)
    df = pd.DataFrame(report["recordings"])
    print(f"{len(raw)} participants, {len(df)} recordings ({df['used'].sum()} used)")
    print("columns IMU_L:", list(next(iter(raw.values()))[0][C.KEY_IMU_L].columns))
    print(df.to_string(index=False))
    print("\nLabelled minutes per activity:")
    for lab, s in sorted(report["label_seconds"].items(), key=lambda x: -x[1]):
        print(f"  {lab:32s} {s / 60:7.1f}")
    out.parent.mkdir(parents=True, exist_ok=True)
    report["label_seconds"] = dict(report["label_seconds"])
    out.write_text(json.dumps(report, indent=1, default=str))
    return report


# --------------------------------------------------------------------- windowing
def _clean(df: pd.DataFrame) -> np.ndarray:
    """Sensor values as float32, gaps filled by linear interpolation."""
    x = df[C.IMU_COLS].astype("float32").interpolate(limit_direction="both")
    return x.fillna(0).to_numpy(np.float32)


def _sample_labels(ts: np.ndarray, iv: pd.DataFrame) -> np.ndarray:
    """Class index for every sample (Null where no interval covers it)."""
    lab = np.full(len(ts), NULL, dtype=np.int64)
    for name, s, e in iv[["label", "start", "end"]].itertuples(index=False):
        cls = CLASS_INDEX.get(name.lower())
        if cls is not None:
            lab[np.searchsorted(ts, s):np.searchsorted(ts, e)] = cls
    return lab


def window_recording(rec, ws: int):
    """Cut one recording into non-overlapping ws-second windows with a majority-vote label."""
    L, R = rec[C.KEY_IMU_L], rec[C.KEY_IMU_R]
    tl, tr = L[C.TS_COL].to_numpy(), R[C.TS_COL].to_numpy()
    xl, xr = _clean(L), _clean(R)
    lab = _sample_labels(tl, label_intervals(rec[C.KEY_LABELS]))
    n, step = ws * C.FS, ws * 1000
    XL, XR, Y = [], [], []
    for start in range(0, int(min(tl[-1], tr[-1])) - step, step):
        il, ir = np.searchsorted(tl, start), np.searchsorted(tr, start)
        if il + n > len(tl) or ir + n > len(tr):
            break
        if tl[il + n - 1] - start > step + 100 or tr[ir + n - 1] - start > step + 100:
            continue                                   # a gap inside the window: skip it
        XL.append(xl[il:il + n]); XR.append(xr[ir:ir + n])
        Y.append(np.bincount(lab[il:il + n]).argmax())  # majority vote
    return XL, XR, Y


def build_windows(ws=C.WINDOW_S, path=C.DATA_PATH, force=False):
    """Window every participant, z-score per participant and channel, cache to .npz."""
    cache = C.CACHE_DIR / f"windows_ws{ws}.npz"
    if cache.exists() and not force:
        d = np.load(cache, allow_pickle=False)
        return d["XL"], d["XR"], d["y"], d["groups"]
    raw = load_raw(path)
    XL, XR, Y, G = [], [], [], []
    for pid, recs in sorted(raw.items()):
        pl, pr, py = [], [], []
        for rec in recs:
            if unknown_fraction(label_intervals(rec[C.KEY_LABELS])) > C.MAX_UNKNOWN_LABEL_FRACTION:
                continue                                       # free-form hour: not used
            a, b, c = window_recording(rec, ws)
            pl += a; pr += b; py += c
        if not py:
            continue
        pl, pr = np.stack(pl), np.stack(pr)
        for arr in (pl, pr):                                   # z-score per participant + channel
            arr -= arr.mean(axis=(0, 1), keepdims=True)
            arr /= arr.std(axis=(0, 1), keepdims=True) + 1e-6
        XL.append(pl); XR.append(pr); Y.append(np.array(py)); G += [str(pid)] * len(py)
        print(f"participant {pid}: {len(py)} windows")
    XL, XR, y, groups = np.concatenate(XL), np.concatenate(XR), np.concatenate(Y), np.array(G)
    if not C.INCLUDE_NULL:
        keep = y != NULL
        XL, XR, y, groups = XL[keep], XR[keep], y[keep], groups[keep]
    C.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    np.savez(cache, XL=XL, XR=XR, y=y, groups=groups)
    print(f"saved {cache}: {len(y)} windows of shape {XL.shape[1:]} per wrist")
    return XL, XR, y, groups


# --------------------------------------------------------------------- split
def lopo_folds(groups):
    """Leave-one-participant-out. Fold i: test = participant i,
    validation = the next N_VAL participants (wrapping around), train = the rest."""
    parts = sorted(set(groups))
    for i, test in enumerate(parts):
        val = [parts[(i + k) % len(parts)] for k in range(1, C.N_VAL_PARTICIPANTS + 1)]
        train = [p for p in parts if p != test and p not in val]
        yield str(test), (np.isin(groups, train), np.isin(groups, val), groups == test)
