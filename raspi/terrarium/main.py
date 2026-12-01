"""Main loop on the Raspberry Pi.

  python -m terrarium.main                     # live: process every camera image via MQTT (+ tank sensors)
  python -m terrarium.main --once              # live: one capture, then exit
  python -m terrarium.main --image a.jpg dir/  # offline: run the pipeline on saved images (no hardware)
"""
from __future__ import annotations

import argparse
import logging
import queue
import time
from pathlib import Path

import cv2

from . import config as C
from .caption import Captioner
from .events import Emitter
from .stage import READY, StageSmoother, classify
from .vision import Calibration, LidView, annotate, decode_jpeg, measure

log = logging.getLogger("terrarium")
IMG_EXT = {".jpg", ".jpeg", ".png"}


class Pipeline:
    def __init__(self, cfg: dict, emitter: Emitter):
        self.cfg = cfg
        self.cal = Calibration.load(C.path(cfg, "rois"))
        self.lid = LidView(self.cal, cfg["vision"])     # crops each frame to the lid (rois.json frame="lid")
        self.thresholds = cfg["stage"]["thresholds_cm2"]
        self.smoother = StageSmoother(cfg["stage"]["smoothing_k"])
        self.emitter = emitter
        self.send_cloud = emitter.cloud                  # run_live swaps in Receiver.send_cloud (db outbox or MQTT)
        self.raw_dir = C.path(cfg, "raw")
        self.ann_dir = C.path(cfg, "annotated")
        for d in (self.raw_dir, self.ann_dir):
            d.mkdir(parents=True, exist_ok=True)

    def process(self, img, frame_id: str, save_raw_jpeg: bytes | None = None, timings: dict | None = None,
                image_key: str | None = None) -> dict | None:
        t0 = time.perf_counter()
        view = self.lid(img)                             # straightened lid (or the frame for camera ROIs)
        if view is None:
            log.warning("%s: lid not found and no fallback corners - frame skipped", frame_id)
            self.emitter.emit("events", {"type": "lid_not_found", "frame_id": frame_id})
            return None
        measures, mask = measure(view, self.cal, self.cfg["vision"])
        stages: dict[int, str] = {}
        harvest = []                       # holes that just became ready (alert after the image is saved)
        for m in measures:
            raw = classify(m.area_cm2, self.thresholds)
            smoothed, prev = self.smoother.update(m.hole, raw)
            stages[m.hole] = smoothed
            self.emitter.emit("growth", {"frame_id": frame_id, **m.to_dict(),
                                         "stage_raw": raw, "stage": smoothed})
            if prev is not None:
                self.emitter.emit("events", {"type": "stage_change", "frame_id": frame_id,
                                             "hole": m.hole, "from": prev, "to": smoothed})
                if smoothed == READY:
                    harvest.append(m)
        proc_ms = (time.perf_counter() - t0) * 1000

        # One DynamoDB item per frame (hydro/vision); per-hole columns hole<N>_*
        item = {"frame_id": frame_id, "image_key": image_key}   # image_key: S3 object (None = not uploaded)
        for m in measures:
            item[f"hole{m.hole}_stage"] = stages[m.hole]
            item[f"hole{m.hole}_area_cm2"] = round(m.area_cm2, 2)
            item[f"hole{m.hole}_coverage"] = round(m.coverage, 4)
        self.send_cloud("vision", item)

        if save_raw_jpeg is not None:
            (self.raw_dir / f"{frame_id}.jpg").write_bytes(save_raw_jpeg)
        ann_path = self.ann_dir / f"{frame_id}.jpg"
        cv2.imwrite(str(ann_path), annotate(view, mask, self.cal, measures, stages, self.cfg["vision"]))
        for m in harvest:                  # the Discord post carries the annotated frame
            self.emitter.alert("info", m.hole, f"Hole #{m.hole} ready to harvest", image=ann_path,
                               frame_id=frame_id, area_cm2=m.area_cm2)

        timings = {**(timings or {}), "process_ms": round(proc_ms, 1)}
        self.emitter.emit("events", {"type": "cycle", "frame_id": frame_id, "lid": self.lid.source, **timings})
        log.info("%s  %s  (lid %s, %.0f ms)", frame_id,
                 " ".join(f"#{h}:{s}" for h, s in sorted(stages.items())), self.lid.source, proc_ms)
        return {"measures": measures, "stages": stages, "timings": timings}


def run_offline(cfg: dict, inputs: list[str]) -> None:
    files = []
    for p in map(Path, inputs):
        files += sorted(f for f in p.iterdir() if f.suffix.lower() in IMG_EXT) if p.is_dir() else [p]
    pipe = Pipeline(cfg, Emitter(cfg, C.path(cfg, "logs")))
    for f in files:
        img = cv2.imread(str(f))
        if img is None:
            log.warning("cannot read %s", f)
            continue
        pipe.process(img, f.stem)


def run_live(cfg: dict, once: bool) -> None:
    """The camera auto-captures every capture.interval_s (the receiver sets this when it comes
    online); every image the receiver gets goes through the pipeline. --once requests one frame."""
    from .receiver import Receiver

    tank = cfg.get("tank", {}).get("enabled", False) and not once
    rx = Receiver(cfg, set_camera_interval=not once, tank=tank)
    pipe = Pipeline(cfg, Emitter(cfg, C.path(cfg, "logs"), publish=rx.publish))
    rx.emitter = pipe.emitter
    pipe.send_cloud = rx.send_cloud              # hydro/vision follows db.cloud_sync like water/env/status
    captioner = Captioner.from_config(cfg, pipe.emitter)   # Gemini caption (ai block), None = off
    rx.start()                                   # one connection: camera + tank
    cap = cfg["capture"]
    # Alert if no image arrives for this long (camera online but silent, or offline)
    watchdog_s = (cap["timeout_s"] if once else 2 * cap["interval_s"] + cap["timeout_s"])
    try:
        if once:
            time.sleep(1)                        # let the subscription settle
            rx.send_cam("capture")
        while True:
            try:
                frame_id, jpeg, _ = rx.images.get(timeout=watchdog_s)
            except queue.Empty:
                pipe.emitter.alert("warning", None, f"No camera image for {watchdog_s:.0f} s")
                if once:
                    break
                continue
            img = decode_jpeg(jpeg)
            if img is None:
                log.warning("could not decode frame %s (%d bytes)", frame_id, len(jpeg))
            else:
                # Receiver already saved the raw JPEG to data/raw/
                res = pipe.process(img, frame_id, timings={"jpeg_bytes": len(jpeg)},
                                   image_key=rx.image_key(frame_id))
                if captioner and res:
                    captioner.submit(frame_id, jpeg, res["stages"], res["measures"])
            if once:
                break
    finally:
        rx.stop()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="path to config.yaml")
    ap.add_argument("--image", nargs="+", help="offline mode: image files or folders")
    ap.add_argument("--once", action="store_true", help="live mode: single capture")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = C.load(args.config)
    if args.image:
        run_offline(cfg, args.image)
    else:
        run_live(cfg, args.once)


if __name__ == "__main__":
    main()
