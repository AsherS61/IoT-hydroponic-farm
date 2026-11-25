"""Camera -> Pi latency / FPS benchmark over MQTT (rubric 9.1). Needs the ESP32-CAM online.

  python -m tools.bench_mqtt -n 100           # sequential capture commands
  python -m tools.bench_mqtt -n 30 --burst    # camera auto-captures as fast as it can (max throughput)

Sequential mode: one "capture" command at a time; reports mean/p95 of command->image time,
processing and end-to-end (capture/transfer split only if the firmware sends meta).
Burst mode: sets the firmware's auto-capture to "interval:1", counts N frames, then "interval:0".
Writes reports/bench_mqtt.json / bench_mqtt_burst.json.
"""
from __future__ import annotations

import argparse
import json
import queue
import statistics
import time

from terrarium import config as C
from terrarium.mqtt_camera import CameraClient, cmd_interval
from terrarium.stage import classify
from terrarium.vision import Calibration, decode_jpeg, measure


def _size(jpeg: bytes) -> list[int] | None:
    img = decode_jpeg(jpeg)
    return [img.shape[1], img.shape[0]] if img is not None else None


def stats(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return {"n": len(xs), "mean": round(statistics.mean(xs), 1), "p95": round(xs[int(0.95 * (len(xs) - 1))], 1)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-n", type=int, default=100)
    ap.add_argument("--burst", action="store_true")
    ap.add_argument("--config", help="path to config.yaml")
    args = ap.parse_args()

    cfg = C.load(args.config)
    cal = Calibration.load(C.path(cfg, "rois"))
    cam = CameraClient(cfg, disable_auto_capture=not args.burst)
    cam.start()
    rows = []
    try:
        if args.burst:
            cam.send_cmd(cmd_interval(1))
            frames = []
            try:
                frames.append(cam.frames.get(timeout=15))   # clock starts at the first frame
                t0 = time.monotonic()
                while len(frames) < args.n + 1:
                    frames.append(cam.frames.get(timeout=15))
            except queue.Empty:
                pass
            finally:
                cam.send_cmd(cmd_interval(0))
            dt = time.monotonic() - t0 if len(frames) > 1 else 0
            frames = frames[1:]
            kb = [len(f.jpeg) / 1024 for f in frames]
            result = {"mode": "burst", "frames": len(frames), "seconds": round(dt, 2),
                      "images_per_s": round(len(frames) / dt, 2) if dt else None,
                      "kb_per_image": round(statistics.mean(kb), 1) if kb else None,
                      "image_size": _size(frames[0].jpeg) if frames else None}
        else:
            for i in range(args.n):
                fr = cam.capture(timeout=cfg["capture"]["timeout_s"], retries=0)
                if fr is None:
                    continue
                t = time.perf_counter()
                img = decode_jpeg(fr.jpeg)
                size = [img.shape[1], img.shape[0]]
                ms, _ = measure(img, cal, cfg["vision"])
                [classify(m.area_cm2, cfg["stage"]["thresholds_cm2"]) for m in ms]
                proc = (time.perf_counter() - t) * 1000
                rtt = (fr.t_recv - fr.t_cmd) * 1000
                cap = fr.meta.get("capture_ms")
                rows.append({"cmd_to_image_ms": rtt, "capture_ms": cap,
                             "transfer_ms": rtt - cap if cap is not None else None,
                             "process_ms": proc, "end_to_end_ms": rtt + proc, "kb": len(fr.jpeg) / 1024})
                print(f"{i + 1}/{args.n} e2e={rtt + proc:.0f} ms")
            e2e = stats([r["end_to_end_ms"] for r in rows])
            prc = stats([r["process_ms"] for r in rows])
            result = {"mode": "sequential", "frames": len(rows),
                      **{k: stats([r[k] for r in rows]) for k in ("cmd_to_image_ms", "capture_ms", "transfer_ms", "process_ms",
                                                         "end_to_end_ms", "kb")},
                      "image_size": size if rows else None,
                      "fps_end_to_end": round(1000 / e2e["mean"], 2) if e2e else None,
                      "fps_processing_only": round(1000 / prc["mean"], 1) if prc else None}
    finally:
        cam.stop()

    out = C.path(cfg, "reports")
    out.mkdir(parents=True, exist_ok=True)
    name = "bench_mqtt_burst.json" if args.burst else "bench_mqtt.json"
    (out / name).write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
