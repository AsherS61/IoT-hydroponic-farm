"""Evaluate on the TEST split (rubric 9): accuracy, per-class P/R/F1, confusion matrix,
within-one-stage accuracy, processing FPS, and a gallery of correct / incorrect crops.

  python -m tools.evaluate            # -> reports/metrics.json, metrics.md, confusion_matrix.png, gallery/
"""
from __future__ import annotations

import argparse
import json
import statistics
import time

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

from terrarium import config as C
from terrarium.dataset import group_of, load_split, read_labels, recompute
from terrarium.stage import STAGES, classify
from terrarium.vision import Calibration, crop_hole, lid_view, measure, overlay_mask, scale_calibration


def processing_fps(images, cal, cfg, thresholds, repeats: int) -> dict:
    ts = []
    for _ in range(repeats):
        for img in images:
            t = time.perf_counter()                 # includes lid detection + crop, like the live pipeline
            view = lid_view(img, cal, cfg["vision"])
            if view is None:
                continue
            ms, _ = measure(view, cal, cfg["vision"])
            [classify(m.area_cm2, thresholds) for m in ms]
            ts.append((time.perf_counter() - t) * 1000)
    ts.sort()
    mean = statistics.mean(ts)
    return {"runs": len(ts), "mean_ms": round(mean, 2), "p95_ms": round(ts[int(0.95 * (len(ts) - 1))], 2),
            "fps": round(1000 / mean, 1), "image_size": list(images[0].shape[1::-1])}


def gallery(rows, raw_dir, cal, cfg, out_dir, n: int = 24) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, sel in (("correct", [r for r in rows if r["pred"] == r["label"]]),
                      ("incorrect", [r for r in rows if r["pred"] != r["label"]])):
        tiles = []
        for r in sel[:n]:
            img = cv2.imread(str(raw_dir / r["image"]))
            img = lid_view(img, cal, cfg["vision"]) if img is not None else None
            if img is None:
                continue
            _, mask = measure(img, cal, cfg["vision"])
            scal = scale_calibration(cal, img.shape)
            hole = next(h for h in scal.holes if h["id"] == r["hole"])
            t = cv2.resize(crop_hole(overlay_mask(img, mask), hole, 1.1), (220, 220))
            color = (0, 160, 0) if name == "correct" else (0, 0, 220)
            for j, txt in enumerate([f"{r['image'][:15]} #{r['hole']} {r.get('variety', '')}",
                                     f"true={r['label']}", f"pred={r['pred']} {r['area_cm2']:.0f}cm2"]):
                cv2.putText(t, txt, (4, 16 + 16 * j), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 3)
                cv2.putText(t, txt, (4, 16 + 16 * j), cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1)
            tiles.append(t)
        if not tiles:
            continue
        cols = 6
        tiles += [np.full_like(tiles[0], 255)] * (-len(tiles) % cols)
        grid = np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)])
        cv2.imwrite(str(out_dir / f"{name}.jpg"), grid)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true", help="evaluate on all labels (not just the test split)")
    ap.add_argument("--fps-repeats", type=int, default=5)
    args = ap.parse_args()

    cfg = C.load()
    raw_dir, rep = C.path(cfg, "raw"), C.path(cfg, "reports")
    rep.mkdir(parents=True, exist_ok=True)
    cal = Calibration.load(C.path(cfg, "rois"))
    th = cfg["stage"]["thresholds_cm2"]

    rows = recompute(read_labels(C.path(cfg, "labels")), raw_dir, cal, cfg["vision"])
    if not args.all:
        test = set(load_split(C.path(cfg, "split"))["test"])
        rows = [r for r in rows if group_of(r) in test]
    if not rows:
        raise SystemExit("no rows to evaluate")
    for r in rows:
        r["pred"] = classify(r["area_cm2"], th)

    y = [r["label"] for r in rows]
    p = [r["pred"] for r in rows]
    within1 = np.mean([abs(STAGES.index(a) - STAGES.index(b)) <= 1 for a, b in zip(y, p)])
    report = classification_report(y, p, labels=STAGES, output_dict=True, zero_division=0)
    cm = confusion_matrix(y, p, labels=STAGES)

    fig, ax = plt.subplots(figsize=(5, 4.4))
    ax.imshow(cm, cmap="Blues")
    ax.set_xticks(range(len(STAGES)), STAGES, rotation=30)
    ax.set_yticks(range(len(STAGES)), STAGES)
    ax.set_xlabel("predicted")
    ax.set_ylabel("true")
    for i in range(len(STAGES)):
        for j in range(len(STAGES)):
            ax.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
    ax.set_title(f"Growth stage - test split (n={len(rows)})")
    fig.tight_layout()
    fig.savefig(rep / "confusion_matrix.png", dpi=150)

    imgs = [cv2.imread(str(raw_dir / n)) for n in sorted({r["image"] for r in rows})[:20]]
    imgs = [i for i in imgs if i is not None]
    fps = processing_fps(imgs, cal, cfg, th, args.fps_repeats) if imgs else None

    metrics = {"n": len(rows), "thresholds_cm2": th, "accuracy": round(accuracy_score(y, p), 4),
               "within_one_stage_accuracy": round(float(within1), 4),
               "per_class": {s: {k: round(v, 4) for k, v in report[s].items()} for s in STAGES},
               "confusion_matrix": {"labels": STAGES, "matrix": cm.tolist()},
               "processing": fps}
    (rep / "metrics.json").write_text(json.dumps(metrics, indent=2))

    md = [f"# Evaluation ({'all labels' if args.all else 'test split'}, n={len(rows)})", "",
          f"- Thresholds (cm²): {th}",
          f"- **Accuracy: {metrics['accuracy']:.3f}**",
          f"- Within-one-stage accuracy: {metrics['within_one_stage_accuracy']:.3f}"]
    if fps:
        md.append(f"- Processing (8 holes, {fps['image_size'][0]}×{fps['image_size'][1]}): "
                  f"mean {fps['mean_ms']} ms, p95 {fps['p95_ms']} ms → **{fps['fps']} FPS**")
    md += ["", "| stage | precision | recall | F1 | support |", "|---|---|---|---|---|"]
    md += [f"| {s} | {report[s]['precision']:.2f} | {report[s]['recall']:.2f} | {report[s]['f1-score']:.2f} | "
           f"{int(report[s]['support'])} |" for s in STAGES]
    md += ["", "![confusion matrix](confusion_matrix.png)", "",
           "Gallery: `gallery/correct.jpg`, `gallery/incorrect.jpg`"]
    (rep / "metrics.md").write_text("\n".join(md) + "\n")

    gallery(rows, raw_dir, cal, cfg, rep / "gallery")
    print("\n".join(md[:6]))
    print(f"-> {rep}")


if __name__ == "__main__":
    main()
