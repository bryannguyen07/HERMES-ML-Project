"""Training, tuning and leave-one-participant-out evaluation for all models."""
import itertools
import json
import os
import platform
import time

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score

import config as C
from data import build_windows, lopo_folds
from features import make_features
from models import DualWristDCL, count_params

DEVICE = torch.device("cuda" if torch.cuda.is_available()
                      else "mps" if torch.backends.mps.is_available() else "cpu")
N_CLASSES = len(C.CLASSES)
RUNS = C.RESULTS_DIR / "runs"


# --------------------------------------------------------------------- metrics
def scores(y_true, y_pred):
    return {
        "acc": float(accuracy_score(y_true, y_pred)),
        "macro_f1": float(f1_score(y_true, y_pred, average="macro", zero_division=0)),
        "weighted_f1": float(f1_score(y_true, y_pred, average="weighted", zero_division=0)),
    }


def grid(d):
    keys = list(d)
    return [dict(zip(keys, v)) for v in itertools.product(*d.values())]


def set_seed(seed=C.SEED):
    np.random.seed(seed)
    torch.manual_seed(seed)


def save_fold(model_name, test_pid, record):
    path = RUNS / model_name / f"fold_{test_pid}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record))


def done(model_name, test_pid):
    return (RUNS / model_name / f"fold_{test_pid}.json").exists()


# --------------------------------------------------------------------- baselines
def fit_rf(Xtr, ytr, params):
    rf = RandomForestClassifier(**params, **C.RF_FIXED, random_state=C.SEED)
    return rf.fit(Xtr, ytr)


def run_dummy(ws=C.WINDOW_S):
    """Chance level: a stratified dummy that guesses from the class frequencies."""
    XL, XR, y, groups = build_windows(ws)
    for test, (tr, va, te) in lopo_folds(groups):
        dm = DummyClassifier(strategy="stratified", random_state=C.SEED).fit(y[tr][:, None], y[tr])
        rec = {"test": test, **{f"{s}_{k}": v for s, m in (("train", tr), ("val", va), ("test", te))
                                for k, v in scores(y[m], dm.predict(y[m][:, None])).items()}}
        save_fold("dummy", test, rec)


def _rf_eval(X, y, groups, params, ws):
    """Fit on train participants, score on validation participants, for each tuning fold."""
    rows = []
    for test, (tr, va, te) in itertools.islice(lopo_folds(groups), C.TUNING_FOLDS):
        t0 = time.time()
        rf = fit_rf(X[tr], y[tr], params)
        rows.append({"window_s": ws, **{k: str(v) for k, v in params.items()}, "fold": test,
                     **{f"train_{k}": v for k, v in scores(y[tr], rf.predict(X[tr])).items()},
                     **{f"val_{k}": v for k, v in scores(y[va], rf.predict(X[va])).items()},
                     "fit_seconds": time.time() - t0})
        print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in rows[-1].items()})
    return rows


def tune_rf():
    """1) Grid search at the default window on the validation participants of the first
    TUNING_FOLDS folds.  2) Re-test the best setting with the other window lengths."""
    XL, XR, y, groups = build_windows(C.WINDOW_S)
    X = make_features(XL, XR)
    rows = []
    for params in grid(C.RF_GRID):
        rows += _rf_eval(X, y, groups, params, C.WINDOW_S)
    df = pd.DataFrame(rows)
    mean_val = df.groupby(list(C.RF_GRID), dropna=False)["val_macro_f1"].mean()
    best = grid(C.RF_GRID)[int(np.argmax([
        mean_val[tuple(str(v) for v in p.values())] for p in grid(C.RF_GRID)]))]

    for ws in C.WINDOW_CANDIDATES:
        if ws != C.WINDOW_S:
            XL, XR, y, groups = build_windows(ws)
            rows += _rf_eval(make_features(XL, XR), y, groups, best, ws)
    df = pd.DataFrame(rows)
    df.to_csv(C.RESULTS_DIR / "tuning_rf.csv", index=False)
    is_best = np.all([df[k] == str(v) for k, v in best.items()], axis=0)
    by_ws = df[is_best].groupby("window_s")["val_macro_f1"].mean()
    out = {"params": best, "window_s": int(by_ws.idxmax()),
           "val_macro_f1_by_window": {int(k): v for k, v in by_ws.items()}}
    (C.RESULTS_DIR / "best_rf.json").write_text(json.dumps(out, indent=1))
    print("best RF:", out)
    return out


def run_rf(wrist="both"):
    """20-fold LOPO with the tuned Random Forest. wrist = both | left | right (ablation)."""
    best = json.loads((C.RESULTS_DIR / "best_rf.json").read_text())
    XL, XR, y, groups = build_windows(best["window_s"])
    X = make_features(XL, XR, wrist)
    name = "rf" if wrist == "both" else f"rf_{wrist}"
    for test, (tr, va, te) in lopo_folds(groups):
        if done(name, test):
            continue
        t0 = time.time()
        rf = fit_rf(X[tr], y[tr], best["params"])
        rec = {"test": test, "fit_seconds": time.time() - t0}
        for split, m in (("train", tr), ("val", va), ("test", te)):
            rec.update({f"{split}_{k}": v for k, v in scores(y[m], rf.predict(X[m])).items()})
        rec["y_true"], rec["y_pred"] = y[te].tolist(), rf.predict(X[te]).tolist()
        if wrist == "both":
            rec["importances"] = rf.feature_importances_.tolist()
        save_fold(name, test, rec)
        print(name, test, {k: round(v, 3) for k, v in rec.items() if k.startswith("test_")})


# --------------------------------------------------------------------- DeepConvLSTM
def class_weights(y):
    """Inverse class frequency, normalised to mean 1 (classes absent from train get 0)."""
    counts = np.bincount(y, minlength=N_CLASSES).astype(np.float32)
    w = np.where(counts > 0, 1.0 / np.maximum(counts, 1), 0.0)
    return torch.tensor(w / w[counts > 0].mean(), dtype=torch.float32)


@torch.no_grad()
def predict(model, XL, XR, bs=512):
    model.eval()
    out = []
    for i in range(0, len(XL), bs):
        xl = torch.from_numpy(XL[i:i + bs]).to(DEVICE)
        xr = torch.from_numpy(XR[i:i + bs]).to(DEVICE)
        out.append(model(xl, xr).argmax(1).cpu())
    return torch.cat(out).numpy()


def train_dcl(XL, XR, y, tr, va, hp, wrists=("left", "right")):
    """Train with class-weighted cross-entropy + Adam (L2 weight decay) and keep the
    epoch with the best validation macro F1 (early stopping)."""
    set_seed()
    p = {**C.DCL_FIXED, **hp}
    model = DualWristDCL(N_CLASSES, wrists=wrists, **p).to(DEVICE)
    opt = torch.optim.Adam(model.parameters(), lr=p["lr"], weight_decay=p["weight_decay"])
    loss_fn = nn.CrossEntropyLoss(weight=class_weights(y[tr]).to(DEVICE))
    xl_tr, xr_tr, y_tr = (torch.from_numpy(a[tr]) for a in (XL, XR, y))
    best, best_state, wait, curve = -1.0, None, 0, []
    for epoch in range(p["max_epochs"]):
        model.train()
        perm, total = torch.randperm(len(y_tr)), 0.0
        for i in range(0, len(perm), p["batch_size"]):
            idx = perm[i:i + p["batch_size"]]
            logits = model(xl_tr[idx].to(DEVICE), xr_tr[idx].to(DEVICE))
            loss = loss_fn(logits, y_tr[idx].to(DEVICE))
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            total += loss.item() * len(idx)
        val = scores(y[va], predict(model, XL[va], XR[va]))
        curve.append({"epoch": epoch + 1, "train_loss": total / len(perm), **{f"val_{k}": v for k, v in val.items()}})
        print(f"  epoch {epoch + 1:2d} loss {curve[-1]['train_loss']:.3f} val macro F1 {val['macro_f1']:.3f}")
        if val["macro_f1"] > best:
            best, wait = val["macro_f1"], 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            wait += 1
            if wait >= p["patience"]:
                break
    model.load_state_dict(best_state)
    best_epoch = max(curve, key=lambda r: r["val_macro_f1"])["epoch"]
    return model, curve, best_epoch


def tune_dcl():
    best_rf = json.loads((C.RESULTS_DIR / "best_rf.json").read_text())
    XL, XR, y, groups = build_windows(best_rf["window_s"])
    rows, curves = [], {}
    for hp in grid(C.DCL_GRID):
        for test, (tr, va, te) in itertools.islice(lopo_folds(groups), C.DCL_TUNING_FOLDS):
            print("tuning", hp, "fold", test)
            t0 = time.time()
            model, curve, best_epoch = train_dcl(XL, XR, y, tr, va, hp)
            rows.append({**hp, "fold": test, "best_epoch": best_epoch,
                         **{f"val_{k}": v for k, v in scores(y[va], predict(model, XL[va], XR[va])).items()},
                         "fit_seconds": time.time() - t0})
            curves[f"{hp}|{test}"] = curve
            pd.DataFrame(rows).to_csv(C.RESULTS_DIR / "tuning_dcl.csv", index=False)
    df = pd.DataFrame(rows)
    keys = list(C.DCL_GRID)
    best_vals = df.groupby(keys)["val_macro_f1"].mean().idxmax()
    best = {k: float(v) if k != "hidden" else int(v) for k, v in zip(keys, best_vals)}
    out = {"params": best, "window_s": best_rf["window_s"], **C.DCL_FIXED}
    (C.RESULTS_DIR / "best_dcl.json").write_text(json.dumps(out, indent=1))
    (C.RESULTS_DIR / "tuning_dcl_curves.json").write_text(json.dumps(curves))
    print("best DeepConvLSTM:", out)
    return out


def run_dcl(max_folds=None):
    best = json.loads((C.RESULTS_DIR / "best_dcl.json").read_text())
    XL, XR, y, groups = build_windows(best["window_s"])
    for i, (test, (tr, va, te)) in enumerate(lopo_folds(groups)):
        if max_folds and i >= max_folds:
            break
        if done("dcl", test):
            continue
        print("DeepConvLSTM fold", test)
        t0 = time.time()
        model, curve, best_epoch = train_dcl(XL, XR, y, tr, va, best["params"])
        rec = {"test": test, "fit_seconds": time.time() - t0, "best_epoch": best_epoch,
               "curve": curve, "n_params": count_params(model)}
        for split, m in (("train", tr), ("val", va), ("test", te)):
            rec.update({f"{split}_{k}": v for k, v in scores(y[m], predict(model, XL[m], XR[m])).items()})
        rec["y_true"], rec["y_pred"] = y[te].tolist(), predict(model, XL[te], XR[te]).tolist()
        save_fold("dcl", test, rec)
        print("dcl", test, {k: round(v, 3) for k, v in rec.items() if k.startswith("test_")})


# --------------------------------------------------------------------- environment
def log_environment():
    import sklearn
    info = {
        "python": platform.python_version(), "os": platform.platform(),
        "cpu": platform.processor() or platform.machine(), "cpu_cores": os.cpu_count(),
        "torch": torch.__version__, "sklearn": sklearn.__version__, "numpy": np.__version__,
        "device": str(DEVICE),
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
    }
    try:
        import psutil
        info["ram_gb"] = round(psutil.virtual_memory().total / 1e9, 1)
    except ImportError:
        pass
    C.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (C.RESULTS_DIR / "env.json").write_text(json.dumps(info, indent=1))
    print(info)
    return info
