"""One-time calibration: px_per_cm from a ruler + the 8 hole centres -> config/rois.json.

  python -m tools.calibrate data/raw/ruler.jpg --ref-cm 10 --holes 8

Step 1: click the two ends of a known length on the ruler (default 10 cm).
Step 2: click the centre of each planting hole in order (#1, #2, ...).
Keys: u = undo last click, Enter = confirm step, q = quit without saving.
Re-run whenever the camera is moved.
"""
from __future__ import annotations

import argparse
import math

import cv2
import numpy as np

from terrarium import config as C
from terrarium.vision import Calibration

MAX_W = 1280


def collect(img, n: int, title: str, draw_line: bool = False) -> list[tuple[int, int]]:
    s = min(1.0, MAX_W / img.shape[1])
    pts: list[tuple[int, int]] = []

    def on_click(event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN and len(pts) < n:
            pts.append((int(x / s), int(y / s)))

    cv2.namedWindow(title)
    cv2.setMouseCallback(title, on_click)
    while True:
        vis = img.copy()
        for i, p in enumerate(pts):
            cv2.circle(vis, p, 6, (0, 0, 255), -1)
            cv2.putText(vis, str(i + 1), (p[0] + 8, p[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
        if draw_line and len(pts) == 2:
            cv2.line(vis, pts[0], pts[1], (0, 0, 255), 2)
        cv2.imshow(title, cv2.resize(vis, None, fx=s, fy=s))
        k = cv2.waitKey(30) & 0xFF
        if k == ord("u") and pts:
            pts.pop()
        elif k in (13, 10) and len(pts) == n:
            break
        elif k == ord("q"):
            raise SystemExit("aborted")
    cv2.destroyWindow(title)
    return pts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("--ref-cm", type=float, default=10.0, help="real length between the 2 ruler clicks")
    ap.add_argument("--holes", type=int, default=8)
    ap.add_argument("--radius-scale", type=float, default=0.5,
                    help="ROI radius = scale x distance to nearest neighbouring hole")
    args = ap.parse_args()

    img = cv2.imread(args.image)
    if img is None:
        raise SystemExit(f"cannot read {args.image}")

    a, b = collect(img, 2, f"1) click both ends of {args.ref_cm} cm, Enter", draw_line=True)
    px_per_cm = math.dist(a, b) / args.ref_cm

    centres = collect(img, args.holes, f"2) click {args.holes} hole centres in order, Enter")
    c = np.array(centres, float)
    d = np.linalg.norm(c[:, None] - c[None], axis=-1)
    np.fill_diagonal(d, np.inf)
    radii = args.radius_scale * d.min(axis=1) if args.holes > 1 else [min(img.shape[:2]) / 4]

    holes = [{"id": i + 1, "cx": int(x), "cy": int(y), "r": int(r)} for i, ((x, y), r) in enumerate(zip(centres, radii))]
    cal = Calibration(round(px_per_cm, 3), holes, (img.shape[1], img.shape[0]))
    cfg = C.load()
    out = C.path(cfg, "rois")
    cal.save(out)
    print(f"px_per_cm = {px_per_cm:.3f}; saved {len(holes)} holes to {out}")


if __name__ == "__main__":
    main()
