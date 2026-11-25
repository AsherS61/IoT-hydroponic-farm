"""Camera -> Pi latency / FPS benchmark over MQTT (rubric 9.1). Needs the ESP32-CAM online.

  python -m tools.bench_mqtt -n 100           # sequential capture commands
  python -m tools.bench_mqtt -n 30 --burst    # ESP32 sends N frames back-to-back (max throughput)

Writes reports/bench_mqtt.json with mean/p95 of capture, transfer, processing and end-to-end time.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time

from terrarium import config as C
from terrarium.mqtt_camera import CameraClient
from terrarium.stage import classify
from terrarium.vision import Calibration, decode_jpeg, measure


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
    cam = CameraClient(cfg)
    cam.start()
    rows = []
    try:
        if args.burst:
            t0 = time.monotonic()
            cam.publish(cfg["topics"]["cmd"], json.dumps({"cmd": "burst", "n": args.n}))
            frames = []
            while len(frames) < args.n:
                try:
                    frames.append(cam.frames.get(timeout=15))
                except Exception:
                    break
            dt = time.monotonic() - t0
            kb = [len(f.jpeg) / 1024 for f in frames]
            result = {"mode": "burst", "frames": len(frames), "seconds": round(dt, 2),
                      "images_per_s": round(len(frames) / dt, 2) if dt else None,
                      "kb_per_image": round(statistics.mean(kb), 1) if kb else None,
                      "framesize": frames[0].meta.get("framesize") if frames else None}
        else:
            for i in range(args.n):
                fr = cam.capture(timeout=cfg["capture"]["timeout_s"], retries=0)
                if fr is None:
                    continue
                t = time.perf_counter()
                img = decode_jpeg(fr.jpeg)
                ms, _ = measure(img, cal, cfg["vision"])
                [classify(m.area_cm2, cfg["stage"]["thresholds_cm2"]) for m in ms]
                proc = (time.perf_counter() - t) * 1000
                rtt = (fr.t_recv - fr.t_cmd) * 1000
                cap = fr.meta.get("capture_ms")
                rows.append({"capture_ms": cap, "transfer_ms": rtt - cap if cap is not None else None,
                             "process_ms": proc, "end_to_end_ms": rtt + proc, "kb": len(fr.jpeg) / 1024})
                print(f"{i + 1}/{args.n} e2e={rtt + proc:.0f} ms")
            e2e = stats([r["end_to_end_ms"] for r in rows])
            prc = stats([r["process_ms"] for r in rows])
            result = {"mode": "sequential", "frames": len(rows),
                      **{k: stats([r[k] for r in rows]) for k in ("capture_ms", "transfer_ms", "process_ms", "end_to_end_ms", "kb")},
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
