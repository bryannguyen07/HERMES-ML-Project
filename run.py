"""Command line entry point.

    python run.py inspect          # 1. look at the data file
    python run.py windows          # 2. cut + cache 5 s and 10 s windows
    python run.py dummy            # 3. chance-level reference
    python run.py tune-rf          # 4. RF grid search + window length
    python run.py rf               # 5. RF baseline, 20 LOPO folds (+ single-wrist ablations)
    python run.py tune-dcl         # 6. DeepConvLSTM grid search
    python run.py dcl              # 7. DeepConvLSTM, 20 LOPO folds
    python run.py report           # 8. summary.json + figures
    python run.py all              # everything above, in order (resumes finished folds)
"""
import argparse

import config as C


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["env", "inspect", "windows", "dummy", "tune-rf", "rf",
                                     "tune-dcl", "dcl", "report", "all"])
    ap.add_argument("--data", default=None, help="override config.DATA_PATH")
    ap.add_argument("--max-folds", type=int, default=None, help="DeepConvLSTM: stop after N folds")
    a = ap.parse_args()
    if a.data:
        from pathlib import Path
        C.DATA_PATH = Path(a.data)
    C.RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    import data, experiments as E, report
    steps = {
        "env": E.log_environment,
        "inspect": lambda: data.inspect(C.DATA_PATH),
        "windows": lambda: [data.build_windows(ws, C.DATA_PATH) for ws in C.WINDOW_CANDIDATES],
        "dummy": E.run_dummy,
        "tune-rf": E.tune_rf,
        "rf": lambda: [E.run_rf(w) for w in ("both", "left", "right")],
        "tune-dcl": E.tune_dcl,
        "dcl": lambda: E.run_dcl(a.max_folds),
        "report": report.make_all,
    }
    order = ["env", "inspect", "windows", "dummy", "tune-rf", "rf", "tune-dcl", "dcl", "report"]
    for s in (order if a.step == "all" else [a.step]):
        print(f"\n===== {s} =====")
        steps[s]()


if __name__ == "__main__":
    main()
