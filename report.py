"""Collect all fold results into results/summary.json and draw the figures for the slides."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import wilcoxon
from sklearn.metrics import confusion_matrix, f1_score

import config as C

MODELS = {"dummy": "Dummy (chance)", "rf": "Random Forest", "rf_left": "RF left wrist",
          "rf_right": "RF right wrist", "dcl": "DeepConvLSTM"}
COLOR = {"rf": "#009088", "dcl": "#E07A2F", "dummy": "#8A99A3"}
INK, MUTED, GRID = "#12202B", "#4A5A63", "#E3E9EC"
SHORT = {"Cleaning out the dishwasher": "Emptying dishwasher",
         "Putting away the dishes": "Putting away dishes"}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 11, "axes.edgecolor": GRID,
    "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True, "text.color": INK,
})


def load_runs(name):
    files = sorted((C.RESULTS_DIR / "runs" / name).glob("fold_*.json"))
    return [json.loads(f.read_text()) for f in files]


def _read(name):
    p = C.RESULTS_DIR / name
    return json.loads(p.read_text()) if p.exists() else None


def summarise():
    s = {"classes": C.CLASSES, "models": {}}
    for key in ("env", "inspection", "best_rf", "best_dcl"):
        s[key] = _read(f"{key}.json")
    if s["inspection"]:
        s["inspection"].pop("recordings", None)
    win = Path(C.CACHE_DIR / f"windows_ws{(s['best_rf'] or {}).get('window_s', C.WINDOW_S)}.npz")
    if win.exists():
        d = np.load(win)
        s["data"] = {"n_windows": int(len(d["y"])), "n_participants": int(len(set(d["groups"]))),
                     "window_shape": list(d["XL"].shape[1:]),
                     "windows_per_class": np.bincount(d["y"], minlength=len(C.CLASSES)).tolist()}
    for name, label in MODELS.items():
        runs = load_runs(name)
        if not runs:
            continue
        df = pd.DataFrame(runs)
        m = {"label": label, "n_folds": len(runs)}
        for split in ("train", "val", "test"):
            for k in ("acc", "macro_f1", "weighted_f1"):
                col = f"{split}_{k}"
                if col in df:
                    m[f"{col}_mean"], m[f"{col}_sd"] = float(df[col].mean()), float(df[col].std(ddof=0))
        m["per_participant"] = dict(zip(df["test"].astype(str), df["test_macro_f1"]))
        if "y_true" in df:
            yt, yp = np.concatenate(df["y_true"].values), np.concatenate(df["y_pred"].values)
            cm = confusion_matrix(yt, yp, labels=range(len(C.CLASSES)), normalize="true")
            np.fill_diagonal(cm, 0)
            top = np.dstack(np.unravel_index(np.argsort(-cm, axis=None)[:3], cm.shape))[0]
            m["top_confusions"] = [[C.CLASSES[i], C.CLASSES[j], float(cm[i, j])] for i, j in top]
            m["per_class_f1"] = f1_score(yt, yp, labels=range(len(C.CLASSES)), average=None,
                                         zero_division=0).tolist()
        for col in ("fit_seconds", "best_epoch", "n_params"):
            if col in df:
                m[col] = float(df[col].mean())
        s["models"][name] = m
    rf, dcl = s["models"].get("rf"), s["models"].get("dcl")
    if rf and dcl:
        common = sorted(set(rf["per_participant"]) & set(dcl["per_participant"]))
        a = np.array([dcl["per_participant"][p] for p in common])
        b = np.array([rf["per_participant"][p] for p in common])
        s["comparison"] = {"n": len(common), "dcl_wins": int((a > b).sum()),
                           "mean_diff": float((a - b).mean()),
                           "wilcoxon_p": float(wilcoxon(a, b).pvalue) if len(common) >= 5 else None}
    for name in ("tuning_rf.csv", "tuning_dcl.csv"):
        p = C.RESULTS_DIR / name
        if p.exists():
            df = pd.read_csv(p)
            hp = [c for c in df.columns if c in {**C.RF_GRID, **C.DCL_GRID, "window_s": 0}]
            agg = df.groupby(hp, dropna=False).agg(
                val_macro_f1=("val_macro_f1", "mean"), val_acc=("val_acc", "mean"),
                **({"train_macro_f1": ("train_macro_f1", "mean")} if "train_macro_f1" in df else {}),
                **({"best_epoch": ("best_epoch", "mean")} if "best_epoch" in df else {}),
                fit_seconds=("fit_seconds", "mean")).reset_index()
            s[name.replace(".csv", "")] = agg.sort_values("val_macro_f1", ascending=False) \
                .astype(object).where(agg.notna(), None).to_dict("records")
    (C.RESULTS_DIR / "summary.json").write_text(json.dumps(s, indent=1, default=str))
    print("wrote", C.RESULTS_DIR / "summary.json")
    return s


# --------------------------------------------------------------------- figures
def _save(fig, name):
    C.FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(C.FIG_DIR / name, dpi=200, bbox_inches="tight", transparent=False, facecolor="white")
    plt.close(fig)


def short(c):
    return SHORT.get(c, c)


def fig_class_distribution(s):
    if "data" not in s:
        return
    n = np.array(s["data"]["windows_per_class"])
    order = np.argsort(n)
    fig, ax = plt.subplots(figsize=(6.2, 4.6))
    ax.barh([short(C.CLASSES[i]) for i in order], n[order], color="#009088", height=0.7)
    for y, v in enumerate(n[order]):
        ax.text(v, y, f" {v:,}", va="center", fontsize=9, color=MUTED)
    ax.set_xlabel("windows"); ax.grid(axis="y", visible=False)
    _save(fig, "class_distribution.png")


def fig_curves(s):
    runs = load_runs("dcl")
    if not runs:
        return
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9, 3.6))
    for r in runs:
        c = pd.DataFrame(r["curve"])
        a1.plot(c["epoch"], c["train_loss"], color="#E07A2F", alpha=0.25, lw=1)
        a2.plot(c["epoch"], c["val_macro_f1"], color="#E07A2F", alpha=0.25, lw=1)
        a2.plot(r["best_epoch"], c["val_macro_f1"].max(), "o", ms=4, color=INK, alpha=0.6)
    mean = pd.concat([pd.DataFrame(r["curve"]) for r in runs]).groupby("epoch").mean()
    a1.plot(mean.index, mean["train_loss"], color="#E07A2F", lw=2.5, label="mean of folds")
    a2.plot(mean.index, mean["val_macro_f1"], color="#E07A2F", lw=2.5)
    a1.set(title="Training loss", xlabel="epoch"); a2.set(title="Validation macro F1", xlabel="epoch")
    a1.legend(frameon=False); a2.text(0.98, 0.04, "dot = early-stopping epoch", transform=a2.transAxes,
                                      ha="right", fontsize=9, color=MUTED)
    from matplotlib.ticker import MaxNLocator
    for a in (a1, a2):
        a.xaxis.set_major_locator(MaxNLocator(integer=True))
        a.title.set_fontsize(12); a.title.set_color(INK)
    _save(fig, "dcl_curves.png")


def fig_per_class(s):
    ms = [m for m in ("rf", "dcl") if "per_class_f1" in s["models"].get(m, {})]
    if not ms:
        return
    f1 = {m: np.array(s["models"][m]["per_class_f1"]) for m in ms}
    order = np.argsort(f1[ms[-1]])
    y = np.arange(len(order))
    h = 0.8 / len(ms)
    fig, ax = plt.subplots(figsize=(6.4, 5.2))
    for i, m in enumerate(ms):
        ax.barh(y + (i - (len(ms) - 1) / 2) * h, f1[m][order], height=h - 0.04,
                color=COLOR[m], label=MODELS[m])
    ax.set_yticks(y, [short(C.CLASSES[i]) for i in order])
    ax.set_xlim(0, 1); ax.set_xlabel("F1 (pooled over all test participants)")
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, loc="lower right")
    _save(fig, "per_class_f1.png")


def fig_confusion(s, name):
    runs = load_runs(name)
    if not runs or "y_true" not in runs[0]:
        return
    yt = np.concatenate([r["y_true"] for r in runs]); yp = np.concatenate([r["y_pred"] for r in runs])
    cm = confusion_matrix(yt, yp, labels=range(len(C.CLASSES)), normalize="true")
    fig, ax = plt.subplots(figsize=(6.4, 5.6))
    ax.imshow(cm, cmap="Oranges" if name == "dcl" else "BuGn", vmin=0, vmax=1)
    labels = [short(c) for c in C.CLASSES]
    ax.set_xticks(range(len(labels)), labels, rotation=60, ha="right", fontsize=8)
    ax.set_yticks(range(len(labels)), labels, fontsize=8)
    ax.set(xlabel="predicted", ylabel="true"); ax.grid(False)
    for i in range(len(labels)):
        for j in range(len(labels)):
            if cm[i, j] >= 0.1:
                ax.text(j, i, f"{cm[i, j]:.2f}"[1:], ha="center", va="center", fontsize=6.5,
                        color="white" if cm[i, j] > 0.55 else INK)
    _save(fig, f"confusion_{name}.png")


def fig_per_participant(s):
    ms = [m for m in ("rf", "dcl") if m in s["models"]]
    if not ms:
        return
    parts = sorted(s["models"][ms[0]]["per_participant"], key=lambda p: (len(p), p))
    x = np.arange(len(parts))
    w = 0.8 / len(ms)
    fig, ax = plt.subplots(figsize=(9, 3.4))
    for i, m in enumerate(ms):
        v = [s["models"][m]["per_participant"].get(p, np.nan) for p in parts]
        ax.bar(x + (i - (len(ms) - 1) / 2) * w, v, width=w - 0.03, color=COLOR[m], label=MODELS[m])
    if "dummy" in s["models"]:
        ax.axhline(s["models"]["dummy"]["test_macro_f1_mean"], color=MUTED, ls="--", lw=1)
        ax.text(len(parts) - 0.5, s["models"]["dummy"]["test_macro_f1_mean"] + 0.02, "chance",
                ha="right", fontsize=9, color=MUTED)
    ax.set_xticks(x, parts); ax.set_xlabel("held-out participant"); ax.set_ylabel("test macro F1")
    ax.set_ylim(0, 1); ax.grid(axis="x", visible=False)
    ax.legend(frameon=False, ncol=2, loc="upper left")
    _save(fig, "per_participant.png")


def make_all():
    s = summarise()
    fig_class_distribution(s)
    fig_curves(s)
    fig_per_class(s)
    fig_confusion(s, "rf")
    fig_confusion(s, "dcl")
    fig_per_participant(s)
    print("figures in", C.FIG_DIR)


if __name__ == "__main__":
    make_all()
