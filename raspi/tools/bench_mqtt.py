"""Camera -> Pi latency / FPS benchmark over MQTT (rubric 9.1). Needs the ESP32-CAM online.

  python -m tools.bench_mqtt -n 100           # sequential capture commands
  python -m tools.bench_mqtt -n 30 --burst    # camera auto-captures as fast as it can (max throughput)

Sequential mode: auto-capture off ("interval:0"), then one "capture" command at a time; reports
mean/p95 of command->image time, processing and end-to-end.
Burst mode: sets the firmware's auto-capture to "interval:1" and counts N frames.
Both restore the camera's period to capture.interval_s at the end. Images are not saved.
Writes reports/bench_mqtt.json / bench_mqtt_burst.json.
"""
from __future__ import annotations

import argparse
import json
import queue
import statistics
import time

from terrarium import config as C
from terrarium.receiver import Receiver
from terrarium.stage import classify
from terrarium.vision import Calibration, decode_jpeg, lid_view, measure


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
    # Own client id so it can run next to the service; no tank, no saving, camera period untouched
    rx = Receiver(cfg, save_images=False, set_camera_interval=False, tank=False, id_suffix="-bench")
    rx.start()
    time.sleep(1)                                    # let the subscription settle
    rows = []
    try:
        if args.burst:
            rx.send_cam("interval:1")
            frames = []                              # (frame_id, jpeg, t_recv)
            try:
                frames.append(rx.images.get(timeout=15))   # clock starts at the first frame
                t0 = time.monotonic()
                while len(frames) < args.n + 1:
                    frames.append(rx.images.get(timeout=15))
            except queue.Empty:
                pass
            dt = time.monotonic() - t0 if len(frames) > 1 else 0
            frames = [f[1] for f in frames[1:]]
            kb = [len(j) / 1024 for j in frames]
            result = {"mode": "burst", "frames": len(frames), "seconds": round(dt, 2),
                      "images_per_s": round(len(frames) / dt, 2) if dt else None,
                      "kb_per_image": round(statistics.mean(kb), 1) if kb else None,
                      "image_size": _size(frames[0]) if frames else None}
        else:
            rx.send_cam("interval:0")
            time.sleep(0.5)
            for i in range(args.n):
                while not rx.images.empty():         # drop stale / auto-captured frames
                    rx.images.get_nowait()
                t_cmd = time.monotonic()
                rx.send_cam("capture")
                try:
                    _, jpeg, t_recv = rx.images.get(timeout=cfg["capture"]["timeout_s"])
                except queue.Empty:
                    print(f"{i + 1}/{args.n} no frame")
                    continue
                t = time.perf_counter()
                img = decode_jpeg(jpeg)
                size = [img.shape[1], img.shape[0]]
                view = lid_view(img, cal, cfg["vision"])
                ms, _ = measure(view, cal, cfg["vision"]) if view is not None else ([], None)
                [classify(m.area_cm2, cfg["stage"]["thresholds_cm2"]) for m in ms]
                proc = (time.perf_counter() - t) * 1000
                rtt = (t_recv - t_cmd) * 1000
                rows.append({"cmd_to_image_ms": rtt, "process_ms": proc,
                             "end_to_end_ms": rtt + proc, "kb": len(jpeg) / 1024})
                print(f"{i + 1}/{args.n} e2e={rtt + proc:.0f} ms")
            e2e = stats([r["end_to_end_ms"] for r in rows])
            prc = stats([r["process_ms"] for r in rows])
            result = {"mode": "sequential", "frames": len(rows),
                      **{k: stats([r[k] for r in rows]) for k in ("cmd_to_image_ms", "process_ms",
                                                         "end_to_end_ms", "kb")},
                      "image_size": size if rows else None,
                      "fps_end_to_end": round(1000 / e2e["mean"], 2) if e2e else None,
                      "fps_processing_only": round(1000 / prc["mean"], 1) if prc else None}
    finally:
        rx.send_cam(f"interval:{int(cfg['capture']['interval_s'] * 1000)}")   # back to the service's period
        time.sleep(0.2)
        rx.stop()

    out = C.path(cfg, "reports")
    out.mkdir(parents=True, exist_ok=True)
    name = "bench_mqtt_burst.json" if args.burst else "bench_mqtt.json"
    (out / name).write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
