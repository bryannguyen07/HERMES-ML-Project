"""Build the final presentation from results/summary.json and results/figures/.

    python build_deck.py                # -> HARMES_final_presentation.pptx

Any number that has not been produced yet is shown as an orange "TBD" and listed at
the end, so you can see exactly which experiments are still missing.
"""
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

import config as C

# ---------------------------------------------------------------- style (matches the progress deck)
NAVY, NAVY2, TEAL, ORANGE = "12202B", "1B2F3D", "176B6B", "E07A2F"
CARD, LINE, INK, MUTED, WHITE = "EEF3F4", "C9D3D8", "12202B", "4A5A63", "FFFFFF"
RF_C, DCL_C, DUMMY_C = "009088", "E07A2F", "8A99A3"
HEAD, BODY, MONO = "Cambria", "Calibri", "Courier New"
W, H = 13.333, 7.5
MISSING = []


def rgb(h):
    return RGBColor.from_string(h)


# ---------------------------------------------------------------- results access
S = {}


def get(*path):
    cur = S
    for p in path:
        if cur is None:
            return None
        cur = cur.get(p) if isinstance(cur, dict) else (cur[p] if isinstance(cur, list) and p < len(cur) else None)
    return cur


def f(value, fmt="{:.3f}", what=""):
    """Format a number, or return the TBD marker and remember what is missing."""
    if value is None:
        MISSING.append(what)
        return "TBD"
    return fmt.format(value)


def pm(model, split, metric, pct=False):
    m, s = get("models", model, f"{split}_{metric}_mean"), get("models", model, f"{split}_{metric}_sd")
    if m is None:
        MISSING.append(f"{model} {split} {metric}")
        return "TBD"
    return f"{m * 100:.1f} ± {s * 100:.1f}%" if pct else f"{m:.3f} ± {s:.3f}"


# ---------------------------------------------------------------- drawing helpers
def add_text(slide, x, y, w, h, paras, size=16, color=INK, font=BODY, bold=False, align=PP_ALIGN.LEFT,
             anchor=MSO_ANCHOR.TOP, bullets=False, space_after=6, line_spacing=None):
    """paras: str | list of (str | list of (text, {opts}))."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    tf.margin_top = tf.margin_bottom = Inches(0.03)
    if isinstance(paras, str):
        paras = [paras]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space_after)
        if line_spacing:
            p.line_spacing = line_spacing
        if bullets:
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", str(Emu(Inches(0.25)))); pPr.set("indent", str(-Emu(Inches(0.25))))
            bu = pPr.makeelement(qn("a:buChar"), {"char": "•"})
            pPr.append(bu)
        runs = [(para, {})] if isinstance(para, str) else para
        for text, o in runs:
            r = p.add_run()
            r.text = text
            r.font.size = Pt(o.get("size", size))
            r.font.bold = o.get("bold", bold)
            r.font.italic = o.get("italic", False)
            r.font.name = o.get("font", font)
            r.font.color.rgb = rgb("D35400" if text == "TBD" else o.get("color", color))
            if text == "TBD":
                r.font.bold = True
    return tb


def box(slide, x, y, w, h, fill=CARD, line=None, radius=0.06, shape=MSO_SHAPE.ROUNDED_RECTANGLE, dash=False):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    if fill:
        s.fill.solid(); s.fill.fore_color.rgb = rgb(fill)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line); s.line.width = Pt(1.25)
        if dash:
            from pptx.enum.dml import MSO_LINE_DASH_STYLE
            s.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    return s


def title(slide, text, dark=False):
    add_text(slide, 0.6, 0.38, 12.1, 0.8, [[(text, {"bold": True})]], size=34, font=HEAD,
             color=WHITE if dark else INK, anchor=MSO_ANCHOR.MIDDLE)


def bg(slide, color):
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = rgb(color)


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def footer(slide, text, dark=False):
    add_text(slide, 0.6, 6.95, 12.1, 0.35, text, size=11, color="9FB0BA" if dark else MUTED)


def table(slide, x, y, w, rows, col_w, size=13, header_fill=TEAL, highlight=None, row_h=0.4, dark=False):
    shp = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w),
                                 Inches(row_h * len(rows)))
    tbl = shp.table
    tblPr = tbl._tbl.tblPr
    style = tblPr.find(qn("a:tableStyleId"))
    if style is not None:
        style.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"   # "No Style, Table Grid"
    for j, cw in enumerate(col_w):
        tbl.columns[j].width = Inches(cw)
    for i, row in enumerate(rows):
        tbl.rows[i].height = Inches(row_h)
        for j, val in enumerate(row):
            cell = tbl.cell(i, j)
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            fill = header_fill if i == 0 else ("FCE9DB" if highlight and i in highlight
                                               else (NAVY2 if dark else WHITE))
            cell.fill.solid(); cell.fill.fore_color.rgb = rgb(fill)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            r = p.add_run(); r.text = str(val)
            r.font.size = Pt(size); r.font.name = BODY
            r.font.bold = i == 0 or (highlight is not None and i in highlight and j == 0)
            color = WHITE if (i == 0 or dark) else INK
            if str(val) == "TBD":
                color = "D35400"; r.font.bold = True
            r.font.color.rgb = rgb(color)
    return tbl


def figure(slide, name, x, y, w, h, caption=None):
    """Insert results/figures/<name>, scaled to fit the box, or a dashed placeholder."""
    p = C.FIG_DIR / name
    if p.exists():
        from PIL import Image
        iw, ih = Image.open(p).size
        scale = min(w / iw, h / ih)
        pw, ph = iw * scale, ih * scale
        slide.shapes.add_picture(str(p), Inches(x + (w - pw) / 2), Inches(y + (h - ph) / 2),
                                 Inches(pw), Inches(ph))
    else:
        MISSING.append(f"figure {name}")
        box(slide, x, y, w, h, fill="F7F9FA", line="D35400", dash=True)
        add_text(slide, x + 0.3, y + h / 2 - 0.5, w - 0.6, 1.0,
                 [[("Figure pending" if not name.startswith("__") else "Chart pending", {"bold": True, "color": "D35400"})],
                  f"python run.py report  →  results/figures/{name}" if not name.startswith("__") else "filled from results/summary.json"],
                 size=14, color=MUTED, align=PP_ALIGN.CENTER)


def code(slide, x, y, w, h, src, size=12):
    box(slide, x, y, w, h, fill=NAVY2, radius=0.03)
    add_text(slide, x + 0.2, y + 0.15, w - 0.4, h - 0.3, src.strip("\n").split("\n"), size=size,
             font=MONO, color="E6EDF0", space_after=0, line_spacing=1.0)


def stat(slide, x, y, w, value, label, color=TEAL, dark=False):
    add_text(slide, x, y, w, 0.9, [[(value, {"bold": True})]], size=40, font=HEAD,
             color=color)
    add_text(slide, x, y + 0.85, w, 0.6, label, size=14, color="C9D3D8" if dark else MUTED)


def bar_chart(slide, x, y, w, h, cats, vals, colors, title_text):
    cd = CategoryChartData()
    cd.categories = cats
    cd.add_series(title_text, [v if v is not None else 0 for v in vals])
    gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), cd)
    ch = gf.chart
    ch.has_legend = False
    ch.has_title = True
    ch.chart_title.text_frame.text = title_text
    tp = ch.chart_title.text_frame.paragraphs[0]
    tp.runs[0].font.size = Pt(14); tp.runs[0].font.bold = True; tp.runs[0].font.name = BODY
    tp.runs[0].font.color.rgb = rgb(INK)
    plot = ch.plots[0]
    plot.gap_width = 70
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format = "0.000"; dl.number_format_is_linked = False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size = Pt(13); dl.font.name = BODY; dl.font.color.rgb = rgb(INK)
    for i, c in enumerate(colors):
        pt = plot.series[0].points[i]
        pt.format.fill.solid(); pt.format.fill.fore_color.rgb = rgb(c)
    va = ch.value_axis
    va.maximum_scale = 1.0; va.minimum_scale = 0
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = rgb("E3E9EC")
    va.format.line.fill.background()
    va.tick_labels.font.size = Pt(11); va.tick_labels.font.color.rgb = rgb(MUTED)
    ca = ch.category_axis
    ca.tick_labels.font.size = Pt(12); ca.tick_labels.font.color.rgb = rgb(INK)
    ca.format.line.color.rgb = rgb(LINE)
    return ch


# ================================================================= slides
def build(out="HARMES_final_presentation.pptx"):
    global S
    p = C.RESULTS_DIR / "summary.json"
    S = json.loads(p.read_text()) if p.exists() else {}
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    blank = prs.slide_layouts[6]
    new = lambda: prs.slides.add_slide(blank)

    n_part = get("data", "n_participants")
    n_win = get("data", "n_windows")
    ws_rf = get("best_rf", "window_s")
    n_cls = len(C.CLASSES)

    # 1 ---------------------------------------------------------------- title
    s = new(); bg(s, NAVY)
    add_text(s, 0.8, 1.2, 10, 0.4, [[("Final project report", {"bold": True})]], size=16, color=ORANGE)
    add_text(s, 0.8, 1.75, 11.5, 1.8, [[("Wrist-Motion Activity Recognition on HARMES", {"bold": True})]],
             size=44, font=HEAD, color=WHITE, line_spacing=0.95)
    add_text(s, 0.8, 3.75, 11.2, 1.0,
             "Random Forest baseline vs. dual-wrist DeepConvLSTM, evaluated on participants the models have never seen",
             size=22, color="DCE3E7")
    add_text(s, 0.8, 5.6, 11, 0.4, "HARMES IMU data  |  15 daily activities + Null  |  20 participants  |  Bryan Nguyen",
             size=14, color="9FB0BA")
    notes(s, "(~0:30) Introduce the project: recognising 15 household activities from two wrist IMUs in HARMES. "
             "Today: the two models (Random Forest baseline, DeepConvLSTM), how I tuned them, the results on unseen "
             "participants, and a walk through the code.")

    # 2 ---------------------------------------------------------------- question + roadmap
    s = new(); title(s, "Research question and what this talk covers")
    box(s, 0.6, 1.45, 6.0, 2.3, fill=CARD)
    add_text(s, 0.85, 1.6, 5.5, 2.1,
             [[("Question", {"bold": True, "color": TEAL, "size": 16})],
              "How well can wrist motion alone recognise daily activities for a new person, and does a "
              "learned deep model beat a hand-crafted feature baseline?"], size=18)
    stat(s, 7.2, 1.45, 1.9, f(n_part, "{:d}", "n participants"), "participants")
    stat(s, 9.2, 1.45, 2.0, f(n_win, "{:,}", "n windows"), f"{f(ws_rf, '{} s', 'window')} windows")
    stat(s, 11.3, 1.45, 1.6, str(n_cls), "classes (15 + Null)", color=ORANGE)
    steps = ["Data inspection\n& preprocessing", "Split & metrics", "Models:\nRF baseline vs DCL",
             "Tuning &\nenvironment", "Results &\nanalysis", "Code\nwalkthrough"]
    for i, t in enumerate(steps):
        x = 0.6 + i * 2.05
        box(s, x, 4.45, 1.85, 1.55, fill=TEAL if i in (2, 4) else CARD)
        add_text(s, x + 0.12, 4.55, 1.6, 0.4, [[(f"{i + 1:02d}", {"bold": True})]], size=16,
                 color=WHITE if i in (2, 4) else ORANGE)
        add_text(s, x + 0.12, 4.98, 1.65, 0.95, t, size=14, color=WHITE if i in (2, 4) else INK)
    footer(s, "Scope: motion only (left + right wrist IMU). Audio and humidity are future work.")
    notes(s, "(~1:00) State the question. Since the progress report I finished the full 20-fold evaluation of the "
             "Random Forest, implemented and tuned the DeepConvLSTM, and compared both against a chance baseline.")

    # 3 ---------------------------------------------------------------- data inspection
    s = new(); title(s, "Data inspection: what is in the file")
    figure(s, "class_distribution.png", 0.6, 1.35, 6.3, 5.4)
    insp = get("inspection") or {}
    recs_used = None
    lab_sec = insp.get("label_seconds") or {}
    pc = get("data", "windows_per_class")
    ratio = (max(pc) / max(min(x for x in pc if x > 0), 1)) if pc else None
    cards = [
        ("Structure", "Pickle: participant → recordings → IMU_L, IMU_R, Labels. 6 channels per wrist "
                      "(acc + gyro xyz) plus a synchronized timestamp."),
        ("Checks run", "Sampling rate (median Δt → 50 Hz), recording length, NaNs per channel, labels "
                       "outside the 15 classes. Free-form hour detected and excluded."),
        ("Imbalance", f"Largest / smallest class = {f(ratio, '{:.0f}×', 'imbalance ratio')} windows. "
                      "Hand cream and disinfecting are short, so macro F1 + class weights are needed."),
    ]
    for i, (h, t) in enumerate(cards):
        y = 1.35 + i * 1.83
        box(s, 7.3, y, 5.45, 1.65)
        add_text(s, 7.5, y + 0.12, 5.1, 0.4, [[(h, {"bold": True})]], size=16, color=TEAL)
        add_text(s, 7.5, y + 0.52, 5.1, 1.1, t, size=14)
    notes(s, "(~1:30) run.py inspect prints one row per recording: samples, minutes, estimated rate, NaN count and "
             "how much of the labelled time is outside the 15 classes. Recordings that are mostly unknown labels "
             "are the free-form hour, and they are skipped. The chart shows windows per class after windowing: "
             "the imbalance is why macro F1 is the main metric.")

    # 4 ---------------------------------------------------------------- preprocessing
    s = new(); title(s, "Preprocessing pipeline")
    steps = [("1. Synchronize", "Three-clap gesture defines t = 0 (ts_sync) in both IMUs; authors' 50 Hz release."),
             ("2. Clean", "Channels to float32; NaN gaps filled by linear interpolation."),
             ("3. Window", f"Non-overlapping {f(ws_rf, '{} s', 'window')} windows = "
                           f"{f(ws_rf * 50 if ws_rf else None, '{}', 'samples')} samples per wrist. "
                           "Windows with a time gap are skipped. Label = majority vote per sample."),
             ("4. Normalize", "Z-score per participant and per channel, so different wearers are comparable."),
             ("5. Cache", "Arrays (N, T, 6) per wrist + label + participant id saved to .npz; reused by all runs.")]
    for i, (h, t) in enumerate(steps):
        x = 0.6 + i * 2.47
        box(s, x, 1.5, 2.3, 3.3)
        add_text(s, x + 0.15, 1.65, 2.05, 0.45, [[(h, {"bold": True})]], size=16, color=TEAL)
        add_text(s, x + 0.15, 2.15, 2.05, 2.6, t, size=14)
    box(s, 0.6, 5.15, 12.15, 1.45, fill=None, line=LINE)
    add_text(s, 0.85, 5.27, 11.7, 1.25,
             [[("Why per-participant normalization? ", {"bold": True}),
               ("People move with different intensity, and the two wrists use different devices (Puck.js vs WearOS "
                "watch). Z-scoring each person removes that offset; it uses no labels, so it does not leak test labels.", {})]],
             size=15)
    notes(s, "(~1:30) Walk left to right. Emphasise the majority-vote label and the gap check, which avoids windows "
             "that silently join two parts of a recording. The normalisation uses only the person's own signal, no labels.")

    # 5 ---------------------------------------------------------------- split + metrics
    s = new(); title(s, "Evaluation protocol: leave-one-participant-out")
    for (x, w, n, lab, col) in [(0.6, 6.0, "17", "train participants", TEAL), (6.75, 2.2, "2", "validation", ORANGE),
                               (9.1, 1.6, "1", "test", NAVY)]:
        box(s, x, 1.45, w, 1.4, fill=col)
        add_text(s, x + 0.2, 1.5, w - 0.3, 0.75, [[(n, {"bold": True})]], size=36, font=HEAD, color=WHITE)
        add_text(s, x + 0.2, 2.25, w - 0.3, 0.45, [[(lab, {"bold": True})]], size=15, color=WHITE)
    add_text(s, 10.95, 1.5, 1.9, 1.4, "×20 folds: each person is the test set once", size=15, color=MUTED)
    add_text(s, 0.6, 3.1, 5.6, 1.7,
             ["Split by person, never by window: no leakage of one person's style.",
              "Validation people = the next two in the list, rotating each fold. Used for tuning and early stopping only.",
              "Report mean ± sd over the 20 test participants."], size=15, bullets=True)
    table(s, 6.6, 3.1, 6.15, [
        ["Metric", "Role", "Why"],
        ["Macro F1", "Primary", "Every class counts equally"],
        ["Accuracy", "Secondary", "Easy to read; favours large classes"],
        ["Weighted F1", "Secondary", "Gap to macro F1 = weak rare classes"],
        ["Confusion matrix", "Diagnostic", "Shows look-alike activities"],
    ], [1.75, 1.3, 3.1], size=13, row_h=0.42)
    add_text(s, 6.6, 5.35, 6.15, 0.6, f"Chance reference: stratified dummy, test macro F1 = "
                                      f"{f(get('models', 'dummy', 'test_macro_f1_mean'), '{:.3f}', 'dummy F1')}",
             size=14, color=MUTED)
    notes(s, "(~1:30) The test person is never used to choose anything. Two validation people per fold pick "
             "hyperparameters and the early-stopping epoch. Macro F1 is primary because of the class imbalance.")

    # 6 ---------------------------------------------------------------- models
    s = new(); title(s, "Two models: RF baseline vs. DeepConvLSTM")
    bp = get("best_rf", "params") or {}
    box(s, 0.6, 1.4, 4.6, 5.3)
    add_text(s, 0.85, 1.55, 4.2, 0.45, [[("Baseline: Random Forest", {"bold": True})]], size=18, color=RF_C)
    add_text(s, 0.85, 2.1, 4.2, 4.5, [
        "72 hand-crafted features: mean, sd, min, max, RMS, mean |Δ| × 12 channels",
        f"{f(bp.get('n_estimators'), '{}', 'RF n_estimators')} trees, min_samples_leaf = "
        f"{f(bp.get('min_samples_leaf'), '{}', 'RF leaf')}, max_depth = {bp.get('max_depth', 'TBD')}",
        "class_weight = balanced_subsample",
        "Why: fast, strong on small tabular features, easy to interpret (feature importance). "
        "Shows how much the deep model adds."], size=14, bullets=True)
    box(s, 5.45, 1.4, 7.3, 5.3)
    add_text(s, 5.7, 1.55, 6.9, 0.45, [[("Model 2: dual-wrist DeepConvLSTM", {"bold": True})]], size=18, color=DCL_C)
    flow = [("Left / right wrist\n(T × 6)", NAVY), ("4 × Conv1D\n64 filters, k = 5", TEAL),
            ("LSTM\nlast step", TEAL), ("Concat L+R\n→ FC 256", ORANGE), (f"Dropout →\n{n_cls} classes", ORANGE)]
    for i, (t, col) in enumerate(flow):
        x = 5.7 + i * 1.38
        box(s, x, 2.2, 1.22, 1.25, fill=col)
        add_text(s, x + 0.03, 2.25, 1.16, 1.15, t, size=12, color=WHITE, align=PP_ALIGN.CENTER,
                 anchor=MSO_ANCHOR.MIDDLE, bold=True)
    dp = get("best_dcl", "params") or {}
    add_text(s, 5.7, 3.75, 6.9, 2.9, [
        "Learns features from the raw signal: conv layers find local motion patterns, the LSTM models their order",
        f"One shared encoder for both wrists (as in the HARMES paper); hidden = {f(dp.get('hidden'), '{}', 'DCL hidden')}, "
        f"dropout = {f(dp.get('dropout'), '{}', 'DCL dropout')}, "
        f"{f(get('models', 'dcl', 'n_params'), '{:,.0f}', 'DCL params')} parameters",
        "Why: standard deep model for wearable HAR (Ordóñez & Roggen 2016) and the HARMES IMU baseline"],
        size=14, bullets=True)
    notes(s, "(~2:00) Justify both choices. The Random Forest is the baseline: hand-crafted statistics, no sequence "
             "information. DeepConvLSTM learns the features itself and keeps the temporal order. Both see the same "
             "windows, the same split and the same metrics, so the comparison is fair.")

    # 7 ---------------------------------------------------------------- environment
    s = new(); title(s, "Experimental setup and environment")
    env = get("env") or {}
    hw = env.get("gpu") or (f"CPU, {env['cpu_cores']} cores" if env.get("cpu_cores") else None)
    table(s, 0.6, 1.4, 5.9, [
        ["Environment", ""],
        ["Hardware", f(hw, "{}", "hardware") + (f", {env['ram_gb']} GB RAM" if env.get("ram_gb") else "")],
        ["Device for training", f(env.get("device"), "{}", "device")],
        ["Python", f(env.get("python"), "{}", "python")],
        ["PyTorch", f(env.get("torch"), "{}", "torch")],
        ["scikit-learn", f(env.get("sklearn"), "{}", "sklearn")],
        ["Random seed", str(C.SEED)],
    ], [2.2, 3.7], size=14, row_h=0.5)
    fx = C.DCL_FIXED
    table(s, 6.85, 1.4, 5.9, [
        ["Training setting", "DeepConvLSTM"],
        ["Optimizer", f"Adam, L2 weight decay {fx['weight_decay']}"],
        ["Loss", "Cross-entropy, inverse-frequency class weights"],
        ["Batch / max epochs", f"{fx['batch_size']} / {fx['max_epochs']}"],
        ["Early stopping", f"best val macro F1, patience {fx['patience']}"],
        ["Mean best epoch", f(get("models", "dcl", "best_epoch"), "{:.1f}", "best epoch")],
        ["Time per fold (RF / DCL)",
         f"{f(get('models', 'rf', 'fit_seconds'), '{:.0f} s', 'rf time')} / "
         f"{f((get('models', 'dcl', 'fit_seconds') or 0) / 60 or None, '{:.1f} min', 'dcl time')}"],
    ], [2.4, 3.5], size=14, row_h=0.5, header_fill=ORANGE)
    footer(s, "All numbers on this slide are written by the code (results/env.json, results/runs/).")
    notes(s, "(~1:00) Hardware and library versions, so the results can be reproduced. Mention the run time: the "
             "deep model is much slower per fold than the forest, which shaped how I tuned it (next slide).")

    # 8 ---------------------------------------------------------------- tuning
    s = new(); title(s, "Hyperparameter selection on validation participants")
    rf_rows = [r for r in (get("tuning_rf") or []) if str(r.get("window_s")) == str(C.WINDOW_S)][:5]
    rows = [["n_est.", "max_depth", "min_leaf", "train F1", "val F1"]]
    for r in rf_rows:
        rows.append([r["n_estimators"], r["max_depth"], r["min_samples_leaf"],
                     f(r.get("train_macro_f1"), "{:.3f}"), f(r["val_macro_f1"], "{:.3f}")])
    while len(rows) < 4:
        rows.append(["TBD"] * 5); MISSING.append("RF tuning rows")
    add_text(s, 0.6, 1.3, 6, 0.4, [[("Random Forest: top 5 of "
                                     f"{len(list(__import__('itertools').product(*C.RF_GRID.values())))} configs",
                                     {"bold": True})]], size=16, color=RF_C)
    table(s, 0.6, 1.75, 6.0, rows, [1.1, 1.3, 1.1, 1.25, 1.25], size=13, row_h=0.4, header_fill=RF_C,
          highlight={1})
    byw = get("best_rf", "val_macro_f1_by_window") or {}
    add_text(s, 0.6, 4.35, 6.0, 1.3, [
        f"Window length (best RF): " + ", ".join(f"{k} s → {v:.3f}" for k, v in byw.items()) if byw
        else "Window length 5 s vs 10 s: TBD",
        f"Selected: {f(ws_rf, '{} s', 'window')} windows (validation macro F1, mean over {C.TUNING_FOLDS} folds)"],
        size=14, bullets=True)
    dcl_rows = (get("tuning_dcl") or [])[:6]
    rows = [["lr", "hidden", "dropout", "best epoch", "val F1"]]
    for r in dcl_rows:
        rows.append([f"{float(r['lr']):g}", r["hidden"], r["dropout"], f(r.get("best_epoch"), "{:.0f}"),
                     f(r["val_macro_f1"], "{:.3f}")])
    while len(rows) < 4:
        rows.append(["TBD"] * 5); MISSING.append("DCL tuning rows")
    add_text(s, 6.85, 1.3, 6, 0.4, [[(f"DeepConvLSTM: {len(dcl_rows) or 'TBD'} configs "
                                      f"× {C.DCL_TUNING_FOLDS} folds", {"bold": True})]], size=16, color=DCL_C)
    table(s, 6.85, 1.75, 5.9, rows, [1.1, 1.0, 1.1, 1.35, 1.35], size=13, row_h=0.4, header_fill=DCL_C,
          highlight={1})
    box(s, 0.6, 5.75, 12.15, 0.95, fill=CARD)
    add_text(s, 0.85, 5.85, 11.7, 0.8,
             [[("Rule: ", {"bold": True}), ("pick the highest mean validation macro F1; the test person is never "
               "looked at. Highlighted row = selected. Train F1 ≫ val F1 for the forest shows overfitting to the "
               "training people, which larger min_samples_leaf reduces.", {})]], size=14)
    notes(s, "(~2:00) Explain grid search on validation people. The forest grid is cheap, so it runs on "
             f"{C.TUNING_FOLDS} folds; the neural grid runs on {C.DCL_TUNING_FOLDS} folds because each run takes minutes. "
             "The selected setting is then fixed and used for all 20 folds. Check the overfitting sentence against "
             "your actual numbers before presenting.")

    # 9 ---------------------------------------------------------------- curves
    s = new(); title(s, "DeepConvLSTM training behaviour")
    figure(s, "dcl_curves.png", 0.6, 1.35, 8.4, 4.5)
    box(s, 9.3, 1.35, 3.45, 4.5)
    add_text(s, 9.5, 1.5, 3.1, 4.3, [
        [("Early stopping", {"bold": True, "color": TEAL})],
        f"Best epoch on average: {f(get('models', 'dcl', 'best_epoch'), '{:.1f}', 'best epoch')} of {C.DCL_FIXED['max_epochs']}.",
        "Training loss keeps falling after validation F1 stops improving: the gap is overfitting to the "
        "training participants.",
        "Each fold keeps the weights from its best validation epoch."], size=14)
    table(s, 0.6, 6.05, 12.15, [
        ["DeepConvLSTM", "Train macro F1", "Validation macro F1", "Test macro F1"],
        ["mean ± sd over folds", pm("dcl", "train", "macro_f1"), pm("dcl", "val", "macro_f1"), pm("dcl", "test", "macro_f1")],
    ], [3.0, 3.05, 3.05, 3.05], size=14, row_h=0.4, header_fill=DCL_C)
    notes(s, "(~1:00) Thin lines are individual folds, thick line the mean. The dot is where early stopping took "
             "the weights. Compare train vs validation F1 in the table: that gap is the generalisation gap to new people.")

    # 10 --------------------------------------------------------------- main results
    s = new(); title(s, f"Results on unseen participants ({get('models', 'dcl', 'n_folds') or get('models', 'rf', 'n_folds') or 20} folds)")
    rows = [["Model", "Train macro F1", "Val macro F1", "Test macro F1", "Test accuracy", "Test weighted F1"]]
    for m, lab in [("dummy", "Dummy (chance)"), ("rf", "Random Forest (baseline)"), ("dcl", "DeepConvLSTM")]:
        rows.append([lab, pm(m, "train", "macro_f1"), pm(m, "val", "macro_f1"), pm(m, "test", "macro_f1"),
                     pm(m, "test", "acc", pct=True), pm(m, "test", "weighted_f1")])
    table(s, 0.6, 1.4, 12.15, rows, [2.65, 1.9, 1.9, 1.9, 1.9, 1.9], size=13, row_h=0.48)
    vals = [get("models", m, "test_macro_f1_mean") for m in ("dummy", "rf", "dcl")]
    if any(v is not None for v in vals):
        bar_chart(s, 0.6, 3.6, 5.6, 3.2, ["Dummy", "Random Forest", "DeepConvLSTM"], vals,
                  [DUMMY_C, RF_C, DCL_C], "Test macro F1 (mean over participants)")
    else:
        figure(s, "__chart_placeholder__", 0.6, 3.75, 5.6, 3.0)
    cmp_ = get("comparison")
    if cmp_:
        better = "DeepConvLSTM" if cmp_["mean_diff"] > 0 else "Random Forest"
        p_txt = f"{cmp_['wilcoxon_p']:.3f}" if cmp_.get("wilcoxon_p") is not None else "n/a"
        lines = [f"{better} is better on average: Δ macro F1 (DCL − RF) = {cmp_['mean_diff']:+.3f}",
                 f"DeepConvLSTM wins on {cmp_['dcl_wins']} of {cmp_['n']} participants "
                 f"(paired Wilcoxon p = {p_txt})"]
    else:
        lines = ["Δ macro F1 (DCL − RF): TBD", "Participants won by DCL / paired test: TBD"]; MISSING.append("comparison")
    hf = get("models", "dcl", "test_macro_f1_mean")
    lines.append(f"Context: the HARMES paper reports 0.62 macro F1 for both IMUs with DeepConvLSTM "
                 f"(5 repetitions, its own setup)")
    box(s, 6.5, 3.75, 6.25, 3.0, fill=CARD)
    add_text(s, 6.7, 3.9, 5.9, 2.8, [[("Takeaways", {"bold": True, "color": TEAL})]] + lines, size=14)
    notes(s, "(~2:00) Main result slide. Read the test column: both models are far above chance. Then the comparison "
             "between the two models and whether the difference is consistent across people (wins and paired test). "
             "Train vs test gap shows how hard generalising to a new person is.")

    # 11 --------------------------------------------------------------- per-class
    s = new(); title(s, "Which activities work, and which get confused")
    figure(s, "per_class_f1.png", 0.6, 1.35, 6.0, 5.4)
    figure(s, "confusion_dcl.png", 6.75, 1.35, 4.0, 3.6)
    tc = get("models", "dcl", "top_confusions") or get("models", "rf", "top_confusions")
    conf = [f"{a} → {b} ({v:.0%})" for a, b, v in tc] if tc else ["TBD"]
    if not tc:
        MISSING.append("top confusions")
    add_text(s, 10.85, 1.35, 2.0, 3.6, [[("Most confused (true → predicted)", {"bold": True, "color": TEAL})]] +
             conf, size=12)
    pcf = get("models", "dcl", "per_class_f1")
    if pcf:
        order = sorted(range(len(pcf)), key=lambda i: pcf[i])
        worst = ", ".join(C.CLASSES[i] for i in order[:3]); best = ", ".join(C.CLASSES[i] for i in order[-3:])
    else:
        worst = best = "TBD"
    box(s, 6.75, 5.15, 6.0, 1.6, fill=CARD)
    add_text(s, 6.95, 5.25, 5.65, 1.45, [[("Strongest: ", {"bold": True}), (best, {})],
                                         [("Weakest: ", {"bold": True}), (worst, {})],
                                         "Look-alike motions (e.g. hand-hygiene rubbing) are the usual confusions; sound or humidity "
                                         "could separate them."], size=13)
    notes(s, "(~1:30) Left: F1 per class for both models. Right: confusion matrix of the DeepConvLSTM, row-normalised. "
             "Name the top confused pairs and explain why they look alike in wrist motion. This motivates audio and "
             "humidity as future work.")

    # 12 --------------------------------------------------------------- per participant + wrist
    s = new(); title(s, "Variation across people and wrists")
    figure(s, "per_participant.png", 0.6, 1.35, 8.0, 3.2)
    rows = [["RF features", "Test macro F1"]]
    for m, lab in [("rf_left", "Left wrist only"), ("rf_right", "Right wrist only"), ("rf", "Both wrists")]:
        rows.append([lab, pm(m, "test", "macro_f1")])
    table(s, 8.9, 1.45, 3.85, rows, [1.85, 2.0], size=13, row_h=0.45, highlight={3})
    pp = get("models", "dcl", "per_participant") or get("models", "rf", "per_participant")
    if pp:
        lo, hi = min(pp, key=pp.get), max(pp, key=pp.get)
        spread = f"Test macro F1 ranges from {pp[lo]:.2f} (participant {lo}) to {pp[hi]:.2f} (participant {hi})."
    else:
        spread = "Spread across participants: TBD"; MISSING.append("per participant")
    box(s, 0.6, 4.85, 12.15, 1.85, fill=CARD)
    add_text(s, 0.85, 4.98, 11.7, 1.65, [spread,
             "A single pooled score would hide this: some people perform activities differently "
             "(left-handed, other appliances), so per-person results matter.",
             "Wrist ablation (RF, same folds): compare one wrist vs both to see what the second sensor adds."],
             size=14, bullets=True)
    notes(s, "(~1:00) Each pair of bars is one held-out person. Point out the hardest participant and offer a reason "
             "if you can (left-handed? different home?). Then the ablation table: one wrist vs both.")

    # 13-17 ------------------------------------------------------------ code walkthrough
    code_slides = [
        ("Code 1/5: data inspection and windowing", "data.py", '''
def window_recording(rec, ws):
    L, R = rec["IMU_L"], rec["IMU_R"]
    tl, tr = L["ts_sync"].to_numpy(), R["ts_sync"].to_numpy()
    xl, xr = _clean(L), _clean(R)      # float32, interpolate NaNs
    lab = _sample_labels(tl, label_intervals(rec["Labels"]))
    n, step = ws * 50, ws * 1000       # samples, milliseconds
    end = int(min(tl[-1], tr[-1]))
    for start in range(0, end - step, step):
        il = np.searchsorted(tl, start)    # first left sample
        ir = np.searchsorted(tr, start)    # first right sample
        if tl[il+n-1] - start > step + 100:   # gap in window
            continue
        XL.append(xl[il:il+n]); XR.append(xr[ir:ir+n])
        Y.append(np.bincount(lab[il:il+n]).argmax())  # majority
''', ["inspect() reports rate, length, NaNs and unknown labels per recording before anything is trained",
      "Labels come as start/end rows; each sample gets a class, then the window takes the majority",
      "searchsorted finds the window start in each wrist's own timestamps, so the two devices stay aligned",
      "After windowing: z-score per participant and channel, then cache to .npz"]),
        ("Code 2/5: features, split and Random Forest", "features.py · data.py · experiments.py", '''
def window_features(X):                      # X: (N, T, 12)
    return np.concatenate([
        X.mean(1), X.std(1), X.min(1), X.max(1),
        np.sqrt((X ** 2).mean(1)),                 # RMS
        np.abs(np.diff(X, axis=1)).mean(1)],       # mean |Δ|
        axis=1)                                    # -> (N, 72)

def lopo_folds(groups):
    parts = sorted(set(groups))
    for i, test in enumerate(parts):
        val = [parts[(i + k) % len(parts)] for k in (1, 2)]
        train = [p for p in parts if p != test and p not in val]
        yield test, (np.isin(groups, train),
                     np.isin(groups, val), groups == test)

rf = RandomForestClassifier(**best_params, max_features="sqrt",
                            class_weight="balanced_subsample",
                            n_jobs=-1, random_state=42)
''', ["6 statistics × 12 channels = 72 features per window",
      "Masks are built from participant ids, so no person is in two sets",
      "Grid search: fit on train people, score macro F1 on the 2 validation people, average over folds",
      "balanced_subsample reweights classes inside every bootstrap sample"]),
        ("Code 3/5: building the DeepConvLSTM", "models.py", '''
class DeepConvLSTMEncoder(nn.Module):
    def __init__(self, in_ch=6, filters=64, kernel_size=5,
                 n_conv=4, hidden=128):
        layers, c = [], in_ch
        for _ in range(n_conv):
            conv = nn.Conv1d(c, filters, kernel_size,
                             padding=kernel_size // 2)
            layers += [conv, nn.ReLU()]
            c = filters
        self.conv = nn.Sequential(*layers)
        self.lstm = nn.LSTM(filters, hidden, batch_first=True)

    def forward(self, x):                    # (B, T, 6)
        x = self.conv(x.transpose(1, 2))     # needs (B, C, T)
        out, _ = self.lstm(x.transpose(1, 2))
        return out[:, -1]                    # (B, hidden)

# DualWristDCL: z = cat(enc(left), enc(right))
#   -> Linear(2h, 256) -> ReLU -> Dropout -> Linear(256, 16)
''', ["padding = k // 2 keeps the time length, so the LSTM sees all 250 steps",
      "The last LSTM output summarises the whole window",
      "Shared encoder: the same weights read both wrists, halving parameters",
      "Dropout only in the head; L2 via Adam weight_decay"]),
        ("Code 4/5: training loop with early stopping", "experiments.py · train_dcl()", '''
loss_fn = nn.CrossEntropyLoss(weight=class_weights(y[tr]))
opt = torch.optim.Adam(model.parameters(), lr=lr,
                       weight_decay=1e-4)        # L2
for epoch in range(max_epochs):
    model.train()
    perm = torch.randperm(len(y_tr))
    for i in range(0, len(perm), batch_size):
        idx = perm[i:i + batch_size]
        logits = model(xl_tr[idx], xr_tr[idx])
        loss = loss_fn(logits, y_tr[idx])
        opt.zero_grad(); loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 5.0)
        opt.step()
    val_pred = predict(model, XL[va], XR[va])
    val_f1 = scores(y[va], val_pred)["macro_f1"]
    if val_f1 > best:
        best, wait = val_f1, 0
        best_state = {k: v.clone()
                      for k, v in model.state_dict().items()}
    else:
        wait += 1
        if wait >= patience: break
model.load_state_dict(best_state)
''', ["Class weights = inverse frequency, normalised to mean 1",
      "Gradient clipping keeps the LSTM stable",
      "Validation macro F1, not loss, decides when to stop: it is the metric we report",
      "The best weights are restored before testing"]),
        ("Code 5/5: evaluation", "experiments.py · report.py  (simplified)", '''
def scores(y_true, y_pred):
    return {
      "acc": accuracy_score(y_true, y_pred),
      "macro_f1": f1_score(y_true, y_pred, average="macro"),
      "weighted_f1": f1_score(y_true, y_pred, average="weighted")}

for test, (tr, va, te) in lopo_folds(groups):    # 20 folds
    model = fit(...)                  # RF or DCL, tuned params
    for split, m in (("train", tr), ("val", va), ("test", te)):
        rec[split] = scores(y[m], predict(model, X[m]))
    save_fold(name, test, rec)   # runs/<model>/fold_XX.json

# report.py: mean ± sd over folds, per-class F1,
#   confusion matrix, paired Wilcoxon test RF vs DCL
''', ["Same folds, same windows and same metric code for every model",
      "Each fold is saved as soon as it finishes, so a crash resumes where it stopped",
      "Per-participant scores allow a paired comparison between models",
      "build_deck.py reads summary.json to fill these slides"]),
    ]
    for ttl, src_file, src, expl in code_slides:
        s = new(); title(s, ttl)
        add_text(s, 0.6, 1.2, 8, 0.35, src_file, size=12, color=MUTED, font=MONO)
        code(s, 0.6, 1.6, 7.85, 5.15, src, size=13)
        box(s, 8.7, 1.6, 4.05, 5.15)
        add_text(s, 8.9, 1.75, 3.7, 0.4, [[("What to notice", {"bold": True})]], size=16, color=TEAL)
        add_text(s, 8.9, 2.2, 3.7, 4.5, expl, size=14, bullets=True, space_after=8)
        notes(s, "(~1:00) Walk through the code top to bottom. Likely questions: why this choice, what the "
                 "shapes are at each step, how leakage is prevented, what happens with class imbalance.")

    # 18 --------------------------------------------------------------- obstacles
    s = new(); title(s, "Obstacles and how I solved them")
    obs = [
        ("Two different devices", "Puck.js and WearOS watch log at different rates and units.",
         "Used the authors' synchronized 50 Hz release; searchsorted on each wrist's own timestamps; gap check."),
        ("Free-form hour", "Unscripted activities (baking, laundry) are outside the 15 classes.",
         "Detected recordings that are mostly unknown labels and kept them out of training."),
        ("Class imbalance", "Short hygiene actions have few windows; accuracy hides them.",
         "Macro F1 as main metric, balanced class weights in RF, weighted loss in the network."),
        ("Data leakage risk", "Random window splits put the same person in train and test.",
         "Leave-one-participant-out, with separate validation people for every tuning decision."),
        ("Compute time", "20 folds × a neural network × a grid is days on a CPU.",
         f"Cache windows once; tune on {C.DCL_TUNING_FOLDS} folds; save each fold so runs resume; GPU when available."),
        ("Overfitting to people", "Train F1 far above validation F1.",
         "Early stopping on validation people, dropout, L2, larger leaf size for the forest."),
    ]
    for i, (h, prob, sol) in enumerate(obs):
        x, y = 0.6 + (i % 3) * 4.1, 1.4 + (i // 3) * 2.75
        box(s, x, y, 3.9, 2.55)
        add_text(s, x + 0.2, y + 0.12, 3.5, 0.4, [[(h, {"bold": True})]], size=16, color=ORANGE)
        add_text(s, x + 0.2, y + 0.55, 3.5, 1.95, [[("Problem: ", {"bold": True}), (prob, {})],
                                                   [("Fix: ", {"bold": True}), (sol, {})]], size=13)
    notes(s, "(~1:30) Pick two or three you actually ran into and tell them as short stories. Replace or edit any "
             "card that does not match your experience.")

    # 19 --------------------------------------------------------------- conclusion
    s = new(); bg(s, NAVY); title(s, "Conclusions and next steps", dark=True)
    rf_t, dcl_t = get("models", "rf", "test_macro_f1_mean"), get("models", "dcl", "test_macro_f1_mean")
    stat(s, 0.8, 1.55, 3.2, f(get("models", "dummy", "test_macro_f1_mean"), "{:.2f}", "dummy"), "chance macro F1",
         color="9FB0BA", dark=True)
    stat(s, 4.3, 1.55, 3.2, f(rf_t, "{:.2f}", "rf test"), "Random Forest", color="2FC4B8", dark=True)
    stat(s, 7.8, 1.55, 3.2, f(dcl_t, "{:.2f}", "dcl test"), "DeepConvLSTM", color=ORANGE, dark=True)
    add_text(s, 0.8, 3.4, 6.0, 3.3, [[("What I found", {"bold": True, "color": ORANGE})],
             ("Both models are well above chance on people they have never seen."
              if rf_t and dcl_t and min(rf_t, dcl_t) > 2 * (get("models", "dummy", "test_macro_f1_mean") or 1)
              else "Comparison with chance level: check the numbers above."),
             ("Learned features beat hand-crafted ones on average." if rf_t and dcl_t and dcl_t > rf_t else
              "The hand-crafted Random Forest baseline beats the deep model in this setup." if rf_t and dcl_t else
              "RF vs DeepConvLSTM: TBD"),
             f"Hardest classes: {worst}."], size=15, color="DCE3E7")
    add_text(s, 7.1, 3.4, 5.6, 3.3, [[("Next steps", {"bold": True, "color": ORANGE})],
             "Add audio (right-wrist microphone) and humidity to the network",
             "Overlapping windows and data augmentation",
             "Error analysis on the hardest participants"], size=15, color="DCE3E7")
    if not (rf_t and dcl_t):
        MISSING.append("conclusion sentence")
    notes(s, "(~1:00) Three numbers: chance, baseline, deep model. Then the one-sentence answer to the research "
             "question, and next steps. Then open for questions.")

    # 20 --------------------------------------------------------------- Q&A
    s = new(); bg(s, NAVY)
    add_text(s, 0.8, 2.6, 11.7, 1.2, [[("Questions?", {"bold": True})]], size=54, font=HEAD, color=WHITE)
    add_text(s, 0.8, 3.9, 11.7, 0.8, "Code: run.py (pipeline) · data.py · features.py · models.py · experiments.py · report.py",
             size=16, color="9FB0BA", font=BODY)
    add_text(s, 0.8, 4.5, 11.7, 0.8, "Data: HARMES (Burchard et al., arXiv 2605.02596), CC BY 4.0",
             size=16, color="9FB0BA")
    notes(s, "5 minutes Q&A.")

    prs.save(out)
    miss = sorted(set(m for m in MISSING if m))
    print(f"saved {out} ({len(prs.slides)} slides)")
    if miss:
        print(f"{len(miss)} values still TBD (run the experiments, then rebuild):")
        for m in miss:
            print("  -", m)


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "HARMES_final_presentation.pptx")
