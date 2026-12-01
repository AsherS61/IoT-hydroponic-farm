"""Send saved camera photos to Gemini and print its captions (GEMINI_API_KEY, `ai` block in config.yaml).
Nothing is written: no caption.json, logs or MQTT.

    python -m tools.caption_test                          # 5 photos spread over data/raw (oldest -> newest)
    python -m tools.caption_test -n 10
    python -m tools.caption_test data/raw/img_20261128_*.jpg
    python -m tools.caption_test --model gemini-flash-latest data/raw/
    python -m tools.caption_test --no-stages data/latest.jpg  # image only, without our measured stages
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

import cv2

from terrarium import config as C
from terrarium.caption import Captioner
from terrarium.stage import classify
from terrarium.vision import Calibration, LidView, measure

IMG_EXT = {".jpg", ".jpeg", ".png"}


def pick(inputs: list[str], n: int) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, inputs):
        files += sorted(f for f in p.iterdir() if f.suffix.lower() in IMG_EXT) if p.is_dir() else [p]
    if len(files) > n:                    # evenly spread, so old and new photos are both included
        files = [files[round(i * (len(files) - 1) / (n - 1))] for i in range(n)] if n > 1 else files[-1:]
    return files


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("images", nargs="*", help="image files or folders (default: data/raw)")
    ap.add_argument("-n", type=int, default=5, help="at most this many photos (default 5)")
    ap.add_argument("--model", help="override ai.model")
    ap.add_argument("--no-stages", action="store_true", help="do not tell Gemini our measured stages")
    ap.add_argument("--config", help="path to config.yaml")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    cfg = C.load(args.config)
    a = cfg.setdefault("ai", {})
    a.update(enabled=True, provider="gemini", **({"model": args.model} if args.model else {}))
    cap = Captioner.from_config(cfg, emitter=None)
    if cap is None:
        sys.exit(f"Set {a.get('api_key_env', 'GEMINI_API_KEY')} (docker/.env or export) first.")

    files = pick(args.images or [str(C.path(cfg, "raw"))], args.n)
    if not files:
        sys.exit("No images found.")
    cal = Calibration.load(C.path(cfg, "rois"))
    lid = LidView(cal, cfg["vision"])
    print(f"{len(files)} photo(s) -> {cap.model}\n")

    for f in files:
        jpeg = f.read_bytes()
        holes = "not given"
        if not args.no_stages:
            img = cv2.imread(str(f))
            view = lid(img) if img is not None else None
            if view is not None:
                ms, _ = measure(view, cal, cfg["vision"])
                holes = ", ".join(f"hole {m.hole}: {classify(m.area_cm2, cfg['stage']['thresholds_cm2'])}"
                                  f" ({m.area_cm2:.0f} cm2)" for m in ms)
        print(f"== {f.name}")
        print(f"   stages : {holes}")
        t0 = time.perf_counter()
        try:
            text = cap._ask(jpeg, holes)
            print(f"   gemini : {text}  ({(time.perf_counter() - t0) * 1000:.0f} ms)\n")
        except Exception as e:
            print(f"   FAILED : {e}\n")
            if "429" in str(e):
                print("Free-tier limit reached - try again later or with fewer photos (-n).")
                break


if __name__ == "__main__":
    main()
