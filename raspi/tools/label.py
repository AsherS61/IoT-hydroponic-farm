"""Label hole crops: 0 empty, 1 growing, 2 ready (to harvest), s skip, b back, q quit.

  python -m tools.label                    # all images in data/raw
  python -m tools.label --every 5          # only every 5th frame (neighbouring frames are near-identical)

Appends to data/labels.csv and resumes where it left off. plant_id/variety are looked up from
data/sessions.csv using the image timestamp + hole number.
"""
from __future__ import annotations

import argparse

import cv2
import numpy as np

from terrarium import config as C
from terrarium.dataset import Sessions, append_label, read_labels
from terrarium.stage import STAGES, classify
from terrarium.vision import Calibration, crop_hole, lid_view, measure, overlay_mask, scale_calibration

KEYS = {ord(str(i)): s for i, s in enumerate(STAGES)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--every", type=int, default=1, help="use every N-th image")
    args = ap.parse_args()

    cfg = C.load()
    raw_dir, labels_path = C.path(cfg, "raw"), C.path(cfg, "labels")
    cal = Calibration.load(C.path(cfg, "rois"))
    sessions = Sessions(C.path(cfg, "sessions"))
    done = {(r["image"], r["hole"]) for r in read_labels(labels_path)}

    images = sorted(raw_dir.glob("*.jpg"))[:: args.every]
    todo = [(p, h["id"]) for p in images for h in cal.holes if (p.name, h["id"]) not in done]
    print(f"{len(todo)} crops to label ({len(done)} already done)")

    cache: dict = {}
    history: list[int] = []
    i = 0
    while i < len(todo):
        p, hid = todo[i]
        if p not in cache:
            cache.clear()
            img = cv2.imread(str(p))
            img = lid_view(img, cal, cfg["vision"]) if img is not None else None
            if img is None:
                print(f"{p.name}: unreadable or lid not found - skipped")
                i += 1
                continue
            ms, mask = measure(img, cal, cfg["vision"])
            cache[p] = (img, mask, {m.hole: m for m in ms}, scale_calibration(cal, img.shape))
        img, mask, ms, scal = cache[p]
        hole = next(h for h in scal.holes if h["id"] == hid)
        m = ms[hid]
        crop = crop_hole(img, hole, 1.2)
        crop_ov = crop_hole(overlay_mask(img, mask), hole, 1.2)
        vis = np.hstack([crop, crop_ov])
        vis = cv2.resize(vis, None, fx=300 / vis.shape[0], fy=300 / vis.shape[0])
        plant, variety = sessions.lookup(p.stem, hid)
        guess = classify(m.area_cm2, cfg["stage"]["thresholds_cm2"])
        info = f"{i + 1}/{len(todo)} {p.name} #{hid} {plant or '-'} {m.area_cm2:.0f}cm2 guess={guess}"
        cv2.putText(vis, info, (5, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1, cv2.LINE_AA)
        cv2.imshow("label: 0 empty 1 growing 2 ready  s skip b back q quit", vis)
        k = cv2.waitKey(0) & 0xFF
        if k in KEYS:
            append_label(labels_path, {"image": p.name, "hole": hid, "plant_id": plant, "variety": variety,
                                       "label": KEYS[k], "area_cm2": m.area_cm2, "coverage": m.coverage})
            history.append(i)
            i += 1
        elif k == ord("s"):
            i += 1
        elif k == ord("b") and history:
            # remove the last written label and go back to it
            rows = read_labels(labels_path)[:-1]
            labels_path.unlink()
            for r in rows:
                append_label(labels_path, r)
            i = history.pop()
        elif k == ord("q"):
            break
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
