"""Train the stage classifier: fit area thresholds t0 < t1 < t2 on the fit split.

  python -m tools.fit_thresholds                 # new plant-level split (seed 0), fit, save
  python -m tools.fit_thresholds --keep-split    # reuse data/split.json

Areas are re-measured from data/raw with the current HSV + calibration, so retune HSV first.
Writes stage.thresholds_cm2 to config/tuned.yaml and the split to data/split.json.
Only the fit split is used here; evaluate.py reports on the test split.
"""
from __future__ import annotations

import argparse
from collections import Counter

import numpy as np

from terrarium import config as C
from terrarium.dataset import group_of, load_split, make_split, read_labels, recompute, save_split
from terrarium.stage import STAGES
from terrarium.vision import Calibration


def fit(areas: np.ndarray, y: np.ndarray, max_candidates: int = 120) -> tuple[list[float], float]:
    """Exhaustive search over cut points using cumulative class counts (O(c^3), vectorised)."""
    u = np.unique(areas)
    cands = (u[:-1] + u[1:]) / 2 if len(u) > 1 else u
    if len(cands) > max_candidates:
        cands = np.unique(np.quantile(areas, np.linspace(0, 1, max_candidates)))
    cands = np.unique(np.concatenate([[u.min() - 1e-6], cands, [u.max() + 1e-6]]))
    # cum[k][i] = #samples of class k with area < cands[i]
    cum = np.stack([(areas[y == k][None, :] < cands[:, None]).sum(1) for k in range(4)])
    tot = np.array([(y == k).sum() for k in range(4)])
    i0, i1, i2 = np.ix_(range(len(cands)), range(len(cands)), range(len(cands)))
    correct = (cum[0][i0]
               + (cum[1][i1] - cum[1][i0])
               + (cum[2][i2] - cum[2][i1])
               + (tot[3] - cum[3][i2]))
    valid = (i0 <= i1) & (i1 <= i2)
    correct = np.where(valid, correct, -1)
    # prefer the widest margins among ties: take the median of all best combos
    best = np.argwhere(correct == correct.max())
    a, b, c = best[len(best) // 2]
    return [round(float(cands[a]), 2), round(float(cands[b]), 2), round(float(cands[c]), 2)], correct.max() / len(y)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keep-split", action="store_true")
    ap.add_argument("--test-frac", type=float, default=0.4)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-recompute", action="store_true", help="use areas stored in labels.csv")
    args = ap.parse_args()

    cfg = C.load()
    rows = read_labels(C.path(cfg, "labels"))
    if not rows:
        raise SystemExit("no labels yet - run tools.label first")
    if not args.no_recompute:
        rows = recompute(rows, C.path(cfg, "raw"), Calibration.load(C.path(cfg, "rois")), cfg["vision"])

    split_path = C.path(cfg, "split")
    split = load_split(split_path) if args.keep_split and split_path.exists() else make_split(rows, args.test_frac, args.seed)
    save_split(split_path, split)
    fit_groups = set(split["fit"])
    fit_rows = [r for r in rows if group_of(r) in fit_groups]

    print(f"groups: {len(split['fit'])} fit / {len(split['test'])} test")
    print(f"fit rows: {len(fit_rows)}  classes: {dict(Counter(r['label'] for r in fit_rows))}")
    missing = set(STAGES) - {r["label"] for r in fit_rows}
    if missing:
        print(f"WARNING: no fit samples for {sorted(missing)} - thresholds around them are arbitrary")

    areas = np.array([r["area_cm2"] for r in fit_rows])
    y = np.array([STAGES.index(r["label"]) for r in fit_rows])
    th, acc = fit(areas, y)
    for k, s in enumerate(STAGES):
        a = areas[y == k]
        if len(a):
            print(f"  {s:<11} n={len(a):4d}  area cm2 min={a.min():7.1f} median={np.median(a):7.1f} max={a.max():7.1f}")
    print(f"thresholds_cm2 = {th}   (fit accuracy {acc:.3f})")
    C.save_tuned("stage", {"thresholds_cm2": th})
    print(f"saved -> {C.TUNED_PATH}")


if __name__ == "__main__":
    main()
