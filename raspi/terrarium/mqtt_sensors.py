"""MQTT link to the ESP32-S3 tank monitor (firmware in ../esp32-controller/Sensor_Node).

Firmware protocol:
  topics.tank_data    ESP32 -> Pi  JSON every 5 s and right away when a float changes:
                      {"tds_ppm", "ec_us_cm", "tds_v", "k_value",
                       "tank1": {"level": "HIGH"|"LOW", "switch": "CLOSED"|"OPEN"}, "tank2": {...},
                       "reason": "interval"|"tank1_change"|"tank2_change", "rssi", "uptime_s"}
  topics.tank_status  ESP32 -> Pi  "online" / "offline" (retained, LWT)
  topics.tank_cmd     Pi -> ESP32  "cal <ppm>" | "temp <C>" | "reset"

Every reading goes to logs/tank.jsonl (via Emitter), is appended to paths.tank_csv and
written to paths.tank_latest (atomic, for dashboards). Alerts fire on transitions only
(water LOW, TDS out of range, node offline), never on every 5 s reading.

  python -m terrarium.mqtt_sensors     # sensor-only receiver (no camera / vision), Ctrl+C to stop
  mosquitto_pub -t tank/cmd -m "cal 707"
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import threading
from pathlib import Path

import paho.mqtt.client as mqtt

from . import config as C
from .events import Emitter, now_iso

log = logging.getLogger("terrarium.sensors")

CSV_FIELDS = [
    "time", "tds_ppm", "ec_us_cm", "tds_v", "k_value",
    "tank1_level", "tank1_switch", "tank2_level", "tank2_switch",
    "reason", "rssi", "uptime_s",
]
TANKS = ("tank1", "tank2")


def write_atomic(path: Path, data: str) -> None:
    """Write to a temp file and rename, so readers never see a half-written file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(data)
    os.replace(tmp, path)


def flatten(d: dict) -> dict:
    """Firmware JSON -> one flat row (CSV_FIELDS order)."""
    row = {"time": now_iso()}
    for k in ("tds_ppm", "ec_us_cm", "tds_v", "k_value"):
        row[k] = d.get(k)
    for t in TANKS:
        sub = d.get(t) or {}
        row[f"{t}_level"] = sub.get("level")
        row[f"{t}_switch"] = sub.get("switch")
    for k in ("reason", "rssi", "uptime_s"):
        row[k] = d.get(k)
    return row


class SensorClient:
    def __init__(self, cfg: dict, emitter: Emitter):
        self.cfg = cfg
        self.t = cfg["topics"]
        self.tank_cfg = cfg.get("tank", {})
        self.emitter = emitter
        m = cfg["mqtt"]
        # Separate client from CameraClient: a broker drops the older session on a duplicate id.
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{m['client_id']}-sensors")
        if m.get("username"):
            self.client.username_pw_set(m["username"], os.environ.get(m.get("password_env") or "", None))
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.connected = threading.Event()

        self.csv_path = C.path(cfg, "tank_csv")
        self.latest_path = C.path(cfg, "tank_latest")
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.csv_path.exists():
            with open(self.csv_path, "w", newline="") as f:
                csv.writer(f).writerow(CSV_FIELDS)

        self.latest: dict | None = None          # last flattened reading
        self.node_online: bool | None = None
        self._level: dict[str, str | None] = {t: None for t in TANKS}
        self._tds_state: str | None = None       # "low" | "ok" | "high"

    # --- connection -------------------------------------------------------
    def start(self, wait: float = 10) -> None:
        m = self.cfg["mqtt"]
        self.client.connect(m["host"], m["port"], keepalive=60)
        self.client.loop_start()
        if not self.connected.wait(wait):
            raise TimeoutError(f"could not connect to MQTT broker {m['host']}:{m['port']}")

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("MQTT connect failed: %s", reason_code)
            return
        log.info("MQTT connected (sensors)")
        client.subscribe([(self.t["tank_data"], 0), (self.t["tank_status"], 1)])
        self.connected.set()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.connected.clear()
        log.warning("MQTT disconnected (sensors): %s - reconnecting", reason_code)

    def publish(self, topic: str, payload: str | bytes, retain: bool = False) -> None:
        self.client.publish(topic, payload, qos=0, retain=retain)

    def send_cmd(self, cmd: str) -> None:
        """"cal <ppm>" | "temp <C>" | "reset" - see the firmware."""
        self.publish(self.t["tank_cmd"], cmd)

    # --- receive ----------------------------------------------------------
    def _on_message(self, client, userdata, msg):
        try:
            if msg.topic == self.t["tank_data"]:
                self.handle_data(msg.payload)
            elif msg.topic == self.t["tank_status"]:
                self.handle_status(msg.payload.decode(errors="ignore").strip())
        except Exception:  # never let one bad message kill the network thread
            log.exception("error handling %s", msg.topic)

    def handle_status(self, status: str) -> None:
        online = status == "online"
        if self.node_online is not None and online == self.node_online:
            return
        was_known = self.node_online is not None
        self.node_online = online
        log.info("tank node %s", status)
        if not online:
            self.emitter.alert("warning", None, "Tank sensor node offline")
        elif was_known:
            self.emitter.alert("info", None, "Tank sensor node back online")

    def handle_data(self, payload: bytes) -> dict | None:
        try:
            d = json.loads(payload)
        except ValueError as e:
            log.warning("bad tank JSON (%s): %r", e, payload[:100])
            return None
        if not isinstance(d, dict):
            log.warning("tank JSON is not an object: %r", payload[:100])
            return None

        row = flatten(d)
        with open(self.csv_path, "a", newline="") as f:
            csv.DictWriter(f, fieldnames=CSV_FIELDS).writerow(row)
        write_atomic(self.latest_path, json.dumps(row, indent=2))
        self.emitter.emit("tank", {k: v for k, v in row.items() if k != "time"})
        self.latest = row

        self._check_levels(row)
        self._check_tds(row.get("tds_ppm"))
        flag = "  <-- FLOAT CHANGED" if str(row["reason"]).endswith("_change") else ""
        log.info("TDS %s ppm | EC %s uS/cm | tank1 %s | tank2 %s | RSSI %s%s",
                 row["tds_ppm"], row["ec_us_cm"], row["tank1_level"], row["tank2_level"], row["rssi"], flag)
        return row

    # --- alerts (transitions only) ----------------------------------------
    def _check_levels(self, row: dict) -> None:
        for t in TANKS:
            level, prev = row.get(f"{t}_level"), self._level[t]
            self._level[t] = level
            if level == prev or level not in ("HIGH", "LOW"):
                continue
            name = t.replace("tank", "Tank ")
            if level == "LOW":
                self.emitter.alert("warning", None, f"{name} water LOW - refill needed", tank=t)
            elif prev == "LOW":
                self.emitter.alert("info", None, f"{name} water back to HIGH", tank=t)

    def _check_tds(self, tds) -> None:
        lo, hi = self.tank_cfg.get("tds_min_ppm"), self.tank_cfg.get("tds_max_ppm")
        if not isinstance(tds, (int, float)) or lo is None or hi is None:
            return
        state = "low" if tds < lo else "high" if tds > hi else "ok"
        prev, self._tds_state = self._tds_state, state
        if state == prev:
            return
        if state == "low":
            self.emitter.alert("warning", None, f"Nutrient TDS low: {tds:.0f} ppm (< {lo})", tds_ppm=tds)
        elif state == "high":
            self.emitter.alert("warning", None, f"Nutrient TDS high: {tds:.0f} ppm (> {hi})", tds_ppm=tds)
        elif prev is not None:
            self.emitter.alert("info", None, f"Nutrient TDS back in range: {tds:.0f} ppm", tds_ppm=tds)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="path to config.yaml")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = C.load(args.config)
    sensors: SensorClient | None = None
    emitter = Emitter(cfg, C.path(cfg, "logs"), publish=lambda t, p: sensors.publish(t, p))
    sensors = SensorClient(cfg, emitter)
    log.info("tank data -> %s", sensors.csv_path)
    try:
        sensors.start()
        threading.Event().wait()                 # paho runs in its own thread; just idle
    except KeyboardInterrupt:
        pass
    finally:
        sensors.stop()


if __name__ == "__main__":
    main()
