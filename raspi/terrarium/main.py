"""Main loop on the Raspberry Pi.

  python -m terrarium.main                     # live: capture every interval via MQTT (+ tank sensors)
  python -m terrarium.main --once              # live: one capture, then exit
  python -m terrarium.main --image a.jpg dir/  # offline: run the pipeline on saved images (no hardware)
"""
from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path

import cv2

from . import config as C
from .events import Emitter
from .stage import StageSmoother, classify
from .vision import Calibration, annotate, decode_jpeg, measure

log = logging.getLogger("terrarium")
IMG_EXT = {".jpg", ".jpeg", ".png"}


class Pipeline:
    def __init__(self, cfg: dict, emitter: Emitter):
        self.cfg = cfg
        self.cal = Calibration.load(C.path(cfg, "rois"))
        self.thresholds = cfg["stage"]["thresholds_cm2"]
        self.smoother = StageSmoother(cfg["stage"]["smoothing_k"])
        self.emitter = emitter
        self.raw_dir = C.path(cfg, "raw")
        self.ann_dir = C.path(cfg, "annotated")
        for d in (self.raw_dir, self.ann_dir):
            d.mkdir(parents=True, exist_ok=True)

    def process(self, img, frame_id: str, save_raw_jpeg: bytes | None = None, timings: dict | None = None) -> dict:
        t0 = time.perf_counter()
        measures, mask = measure(img, self.cal, self.cfg["vision"])
        stages: dict[int, str] = {}
        for m in measures:
            raw = classify(m.area_cm2, self.thresholds)
            smoothed, prev = self.smoother.update(m.hole, raw)
            stages[m.hole] = smoothed
            self.emitter.emit("growth", {"frame_id": frame_id, **m.to_dict(),
                                         "stage_raw": raw, "stage": smoothed})
            if prev is not None:
                self.emitter.emit("events", {"type": "stage_change", "frame_id": frame_id,
                                             "hole": m.hole, "from": prev, "to": smoothed})
                if smoothed == "mature":
                    self.emitter.alert("info", m.hole, f"Hole #{m.hole} ready to harvest",
                                       frame_id=frame_id, area_cm2=m.area_cm2)
        proc_ms = (time.perf_counter() - t0) * 1000

        if save_raw_jpeg is not None:
            (self.raw_dir / f"{frame_id}.jpg").write_bytes(save_raw_jpeg)
        cv2.imwrite(str(self.ann_dir / f"{frame_id}.jpg"), annotate(img, mask, self.cal, measures, stages))

        timings = {**(timings or {}), "process_ms": round(proc_ms, 1)}
        self.emitter.emit("events", {"type": "cycle", "frame_id": frame_id, **timings})
        log.info("%s  %s  (%.0f ms)", frame_id,
                 " ".join(f"#{h}:{s}" for h, s in sorted(stages.items())), proc_ms)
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
    from .mqtt_camera import CameraClient

    cam = CameraClient(cfg)
    cam.start()
    pipe = Pipeline(cfg, Emitter(cfg, C.path(cfg, "logs"), publish=cam.publish))
    sensors = None
    if cfg.get("tank", {}).get("enabled", False) and not once:
        from .mqtt_sensors import SensorClient
        sensors = SensorClient(cfg, pipe.emitter)
        sensors.start()
    cap = cfg["capture"]
    try:
        while True:
            t_start = time.monotonic()
            fr = cam.capture(cap.get("flash", False), cap["timeout_s"], cap.get("retries", 1))
            if fr is None:
                pipe.emitter.alert("warning", None, "Camera did not respond to capture command")
            else:
                img = decode_jpeg(fr.jpeg)
                if img is None:
                    log.warning("could not decode frame %s (%d bytes)", fr.frame_id, len(fr.jpeg))
                else:
                    cap_ms = fr.meta.get("capture_ms")
                    rtt_ms = (fr.t_recv - fr.t_cmd) * 1000 if fr.t_cmd else None
                    timings = {"capture_ms": cap_ms,
                               "cmd_to_image_ms": round(rtt_ms, 1) if rtt_ms else None,
                               "transfer_ms": round(rtt_ms - cap_ms, 1) if rtt_ms and cap_ms else None,
                               "jpeg_bytes": len(fr.jpeg)}
                    timings = {k: v for k, v in timings.items() if v is not None}
                    pipe.process(img, fr.frame_id, save_raw_jpeg=fr.jpeg, timings=timings)
            if once:
                break
            time.sleep(max(0.0, cap["interval_s"] - (time.monotonic() - t_start)))
    finally:
        if sensors:
            sensors.stop()
        cam.stop()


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
