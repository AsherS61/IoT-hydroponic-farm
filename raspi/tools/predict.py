"""Run the model on local image(s) and print per-hole results. No MQTT, no logs, no smoothing.

  python -m tools.predict photo.jpg                 # uses config/rois.json (crops to the lid first)
  python -m tools.predict photo.jpg --grid 2x4      # ignore calibration: 2x4 grid of ROIs over the image
  python -m tools.predict data/raw/ --json          # folder; one JSON object per image
  python -m tools.predict --demo                    # synthetic test image, no photo needed
  python -m tools.predict photo.jpg --show          # also open the annotated image in a window

Annotated images go to reports/predict/ (or --out DIR).
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import time
from pathlib import Path

import cv2
import numpy as np

from terrarium import config as C
from terrarium.stage import classify
from terrarium.vision import Calibration, annotate, lid_view, measure

IMG_EXT = {".jpg", ".jpeg", ".png"}


def grid_calibration(shape, rows: int, cols: int, px_per_cm: float) -> Calibration:
    h, w = shape[:2]
    cw, ch = w / cols, h / rows
    r = int(0.45 * min(cw, ch))
    holes = [{"id": i * cols + j + 1, "cx": int((j + 0.5) * cw), "cy": int((i + 0.5) * ch), "r": r}
             for i in range(rows) for j in range(cols)]
    return Calibration(px_per_cm, holes, (w, h))


def demo_image(cal: Calibration) -> np.ndarray:
    """White 'foam lid' with green plants of increasing size in each hole."""
    w, h = cal.image_size or (800, 600)
    img = np.full((h, w, 3), 240, np.uint8)
    img += np.random.default_rng(0).integers(0, 10, img.shape, dtype=np.uint8)
    sizes_cm = [0, 0.8, 1.5, 2.5, 3.5, 4.5, 6.0, 7.5]
    for hole, r_cm in zip(cal.holes, sizes_cm * 4):
        cv2.circle(img, (int(hole["cx"]), int(hole["cy"])), max(int(hole["r"] * 0.15), 3), (190, 190, 190), -1)
        if r_cm:
            cv2.circle(img, (int(hole["cx"]), int(hole["cy"])), int(r_cm * cal.px_per_cm), (45, 165, 70), -1)
    return img


def run(img, name: str, cal: Calibration, cfg: dict, out_dir: Path, crop_lid: bool = True) -> dict | None:
    t = time.perf_counter()
    if crop_lid:
        img = lid_view(img, cal, cfg["vision"])
        if img is None:
            print(f"{name}: lid not found - skipped")
            return None
    measures, mask = measure(img, cal, cfg["vision"])
    th = cfg["stage"]["thresholds_cm2"]
    stages = {m.hole: classify(m.area_cm2, th) for m in measures}
    ms = (time.perf_counter() - t) * 1000
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{Path(name).stem}_annotated.jpg"
    cv2.imwrite(str(out_path), annotate(img, mask, cal, measures, stages, cfg["vision"]))
    return {"image": name, "size": [img.shape[1], img.shape[0]], "process_ms": round(ms, 1),
            "thresholds_cm2": th, "annotated": str(out_path),
            "holes": [{**m.to_dict(), "stage": stages[m.hole]} for m in measures]}


def print_table(res: dict) -> None:
    print(f"\n{res['image']}  ({res['size'][0]}x{res['size'][1]}, {res['process_ms']} ms)  "
          f"thresholds={res['thresholds_cm2']}")
    print(f"  {'hole':>4}  {'stage':<11} {'area cm2':>9} {'coverage':>9} {'yellow':>7}")
    for h in res["holes"]:
        print(f"  {h['hole']:>4}  {h['stage']:<11} {h['area_cm2']:>9.1f} {h['coverage']:>9.1%} {h['yellow_ratio']:>7.1%}")
    print(f"  -> {res['annotated']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="*", help="image files or folders")
    ap.add_argument("--demo", action="store_true", help="generate and run a synthetic test image")
    ap.add_argument("--grid", help="ROWSxCOLS grid of ROIs instead of config/rois.json, e.g. 2x4")
    ap.add_argument("--px-per-cm", type=float, help="override calibration scale")
    ap.add_argument("--config", help="path to config.yaml")
    ap.add_argument("--out", help="folder for annotated images (default reports/predict)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    ap.add_argument("--show", action="store_true", help="show annotated images in a window")
    args = ap.parse_args()
    if not args.inputs and not args.demo:
        ap.error("give an image/folder or --demo")

    cfg = C.load(args.config)
    out_dir = Path(args.out) if args.out else C.path(cfg, "reports") / "predict"
    base = Calibration.load(C.path(cfg, "rois"))
    px_per_cm = args.px_per_cm or base.px_per_cm

    jobs: list[tuple[str, np.ndarray]] = []
    if args.demo:
        cal0 = grid_calibration((600, 800), *map(int, args.grid.split("x")), px_per_cm) if args.grid else base
        jobs.append(("demo.jpg", demo_image(dataclasses.replace(cal0, px_per_cm=px_per_cm))))
    for p in map(Path, args.inputs):
        files = sorted(f for f in p.iterdir() if f.suffix.lower() in IMG_EXT) if p.is_dir() else [p]
        for f in files:
            img = cv2.imread(str(f))
            if img is None:
                print(f"cannot read {f}")
                continue
            jobs.append((f.name, img))

    for name, img in jobs:
        if args.grid:
            cal = grid_calibration(img.shape, *map(int, args.grid.split("x")), px_per_cm)
        else:
            cal = dataclasses.replace(base, px_per_cm=px_per_cm)
        res = run(img, name, cal, cfg, out_dir, crop_lid=name != "demo.jpg")   # demo is already lid-shaped
        if res is None:
            continue
        print(json.dumps(res)) if args.json else print_table(res)
        if args.show:
            cv2.imshow(name, cv2.imread(res["annotated"]))
            cv2.waitKey(0)
            cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
