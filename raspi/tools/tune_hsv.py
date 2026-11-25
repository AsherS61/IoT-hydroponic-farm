"""Interactive HSV range tuning with trackbars (run on a laptop with a display).

  python -m tools.tune_hsv data/raw/            # n/p = next/prev image, s = save, q = quit

Saves vision.hsv_lower / hsv_upper to config/tuned.yaml.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

from terrarium import config as C
from terrarium.vision import color_masks, overlay_mask

WIN = "tune_hsv (n/p image, s save, q quit)"
BARS = [("H lo", 179), ("S lo", 255), ("V lo", 255), ("H hi", 179), ("S hi", 255), ("V hi", 255)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+")
    args = ap.parse_args()
    files = []
    for p in map(Path, args.inputs):
        files += sorted(p.glob("*.jpg")) + sorted(p.glob("*.png")) if p.is_dir() else [p]
    if not files:
        raise SystemExit("no images")

    cfg = C.load()
    v = dict(cfg["vision"])
    cv2.namedWindow(WIN)
    for (name, mx), val in zip(BARS, v["hsv_lower"] + v["hsv_upper"]):
        cv2.createTrackbar(name, WIN, int(val), mx, lambda _: None)

    i = 0
    while True:
        img = cv2.imread(str(files[i]))
        s = min(1.0, 960 / img.shape[1])
        img = cv2.resize(img, None, fx=s, fy=s)
        vals = [cv2.getTrackbarPos(n, WIN) for n, _ in BARS]
        v["hsv_lower"], v["hsv_upper"] = vals[:3], vals[3:]
        green, _ = color_masks(img, v)
        frac = np.count_nonzero(green) / green.size
        vis = np.hstack([img, overlay_mask(img, green, alpha=0.6)])
        cv2.putText(vis, f"{files[i].name}  green={frac:.1%}", (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        cv2.imshow(WIN, vis)
        k = cv2.waitKey(50) & 0xFF
        if k == ord("n"):
            i = (i + 1) % len(files)
        elif k == ord("p"):
            i = (i - 1) % len(files)
        elif k == ord("s"):
            C.save_tuned("vision", {"hsv_lower": v["hsv_lower"], "hsv_upper": v["hsv_upper"]})
            print("saved", v["hsv_lower"], v["hsv_upper"], "->", C.TUNED_PATH)
        elif k == ord("q"):
            break
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
