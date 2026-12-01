#!/usr/bin/env python3
"""
Raspberry Pi 5: one MQTT receiver for both boards + the Pi's own I2C weather sensors.

  ESP32-CAM (AI Thinker)  -> esp32cam/image (JPEG), esp32cam/status
  ESP32-S3 tank node      -> tank/data (JSON),       tank/status
     tank:    tds_ppm, ec_us_cm, tds_v, k_value, tank1/tank2 {level, switch}
     rain:    rain, rain_pct, rain_mv, rain_do (rain plate)
  Pi I2C bus 1 (read here, not over MQTT)
     light_lux (BH1750), air_temp_c + humidity_pct (AHT20), pressure_hpa (BMP280)
  Any value can be null (sensor missing).

Pi wiring (power the sensors from 3.3 V, not 5 V; both boards share the same 4 wires):
    VCC -> pin 1 (3.3V)   GND -> pin 6   SDA -> pin 3 (GPIO2)   SCL -> pin 5 (GPIO3)
    One-time: sudo raspi-config nonint do_i2c 0 ; sudo apt install python3-smbus2 i2c-tools
    Check:    i2cdetect -y 1   ->  23 (BH1750), 38 (AHT20), 77 or 76 (BMP280)

What it does:
  - Saves every camera image as data/raw/img_YYYYMMDD_HHMMSS_mmm.jpg + keeps data/latest.jpg
  - Queues every image on Receiver.images for the vision pipeline (terrarium.main)
  - When the camera comes online, sets its auto-capture period to capture.interval_s
  - Reads the Pi sensors every pi_sensors.interval_s in a background thread and merges the
    latest reading into each tank row (a reading older than 3 intervals counts as missing)
  - Prints every tank + weather reading, appends it to data/tank_log.csv (an older CSV with
    different columns is kept as tank_log_old_<time>.csv), keeps data/tank_latest.json
    and logs it to logs/tank.jsonl; alerts on water LOW, TDS out of range, node offline
  - Prints status changes (online/offline) from both boards
  - Cloud (DynamoDB via the Mosquitto -> AWS IoT bridge, see cloud: in config.yaml):
      hydro/water   tank reading every cloud.water_interval_s and on every float change
      hydro/env     weather reading, same timing (only when at least one weather value is present).
                    If the tank node sends nothing for a while, the Pi readings are still sent
                    on their own (node "tank", rain fields null) so env data keeps flowing.
      hydro/status  each board going online/offline
  - Images go straight to S3 with boto3 (not over MQTT): at most every cloud.image_interval_s,
    to s3://cloud.s3_bucket/cloud.image_key, uploaded in a background thread so MQTT never
    blocks. The hydro/vision item references that key (Receiver.image_key). Credentials come
    from `aws configure` on the Pi (IAM user with s3:PutObject on <bucket>/vision/*).

Topics, broker and paths come from config/config.yaml (--host/--port override the broker).
Optional config block (defaults shown, it can be left out):
    pi_sensors:
      enabled: true
      i2c_bus: 1          # bus for every sensor not listed below
      bh1750_bus: 3       # optional: give a sensor its own bus (3 = i2c-gpio on pins 16/18)
      aht20_bus: 1
      bmp280_bus: 1       # same board as the AHT20 -> same bus
      interval_s: 5

Usage (from raspi/):
    python -m terrarium.main                     # receiver + vision pipeline (the service)
    python -m terrarium.receiver                 # receiver only: save images + tank data, no vision
    python -m terrarium.receiver --host 127.0.0.1 --port 1883
    Run only one of these at a time if both would read the I2C sensors.

Send commands from another terminal:
    Camera:  mosquitto_pub -t esp32cam/cmd -m capture
             mosquitto_pub -t esp32cam/cmd -m flash_on
             mosquitto_pub -t esp32cam/cmd -m interval:10000
    Tank:    mosquitto_pub -t tank/cmd -m "cal 707"
             mosquitto_pub -t tank/cmd -m "temp 28"
             mosquitto_pub -t tank/cmd -m reset
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import queue
import threading
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

from . import config as C
from .db import Store
from .events import Emitter

try:
    from smbus2 import SMBus, i2c_msg
except ImportError:  # receiver still runs (MQTT only) without smbus2
    SMBus = None
    i2c_msg = None

CSV_FIELDS = [
    "time", "tds_ppm", "ec_us_cm", "tds_v", "k_value",
    "tank1_level", "tank1_switch", "tank2_level", "tank2_switch",
    "light_lux", "air_temp_c", "humidity_pct", "pressure_hpa",
    "rain", "rain_pct", "rain_mv", "rain_do",
    "pump_state", "pump_mode", "pump_locked", "pump_reason", "pump_run_s",
    "reason", "rssi", "uptime_s",
]
# tank/data "reason" values that are sent to the cloud right away (not only every water_interval_s)
IMMEDIATE_REASONS = ("tank1_change", "tank2_change", "pump_on", "pump_off")
PUMP_REASON_TEXT = {
    "timeout": "ran 2 min but Tank 1 never reached HIGH (pump dry, hose blocked or float stuck?)",
    "too_many_runs": "started too often in the last hour (leak or float bouncing?)",
}
WEATHER_FIELDS = ["light_lux", "air_temp_c", "humidity_pct", "pressure_hpa",
                  "rain", "rain_pct", "rain_mv", "rain_do"]
# Read on the Pi's I2C bus (the rest of WEATHER_FIELDS still comes from the tank node)
PI_FIELDS = ["light_lux", "air_temp_c", "humidity_pct", "pressure_hpa"]
# Sensor_Node firmware sends DRY|LIGHT|RAIN|HEAVY (the test sketch printed "LIGHT RAIN"/"HEAVY RAIN")
RAIN_LEVELS = {"DRY": 0, "LIGHT": 1, "LIGHT RAIN": 1, "RAIN": 2, "HEAVY": 3, "HEAVY RAIN": 3}


def fmt(v, unit=""):
    """Show '-' for missing (null) sensor values."""
    return "-" if v is None else f"{v}{unit}"


def rain_number(v):
    """DynamoDB `rain` is a Number: keep numbers, bool -> 0/1, level text -> 0..3 (DRY..HEAVY RAIN)."""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        return RAIN_LEVELS.get(v.strip().upper())
    return None


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def write_atomic(path, data, mode="wb"):
    """Write to a temp file and rename, so readers never see a half-written file."""
    tmp = str(path) + ".tmp"
    with open(tmp, mode) as f:
        f.write(data)
    os.replace(tmp, path)


# =====================================================================
#                 Pi I2C sensor drivers (smbus2, no extra libs)
# =====================================================================
class BH1750:
    """Light sensor. Address 0x23 (ADDR pin to GND/open) or 0x5C (ADDR to 3.3V)."""
    CONT_HIGH_RES = 0x10

    def __init__(self, bus, addresses=(0x23, 0x5C)):
        self.bus = bus
        self.addr = None
        for a in addresses:
            try:
                bus.write_byte(a, 0x01)               # power on
                bus.write_byte(a, self.CONT_HIGH_RES)
                self.addr = a
                break
            except OSError:
                continue
        if self.addr is None:
            raise OSError("BH1750 not found")
        time.sleep(0.18)                              # first measurement

    def read_lux(self):
        msg = i2c_msg.read(self.addr, 2)
        self.bus.i2c_rdwr(msg)
        hi, lo = list(msg)
        return ((hi << 8) | lo) / 1.2


class AHT20:
    """Temperature + humidity. Address 0x38."""
    ADDR = 0x38

    def __init__(self, bus):
        self.bus = bus
        time.sleep(0.04)
        if not self._status() & 0x08:                 # not calibrated -> initialise
            self.bus.i2c_rdwr(i2c_msg.write(self.ADDR, [0xBE, 0x08, 0x00]))
            time.sleep(0.01)

    def _status(self):
        msg = i2c_msg.read(self.ADDR, 1)
        self.bus.i2c_rdwr(msg)
        return list(msg)[0]

    def read(self):
        self.bus.i2c_rdwr(i2c_msg.write(self.ADDR, [0xAC, 0x33, 0x00]))
        time.sleep(0.08)
        for _ in range(5):                            # wait while busy
            msg = i2c_msg.read(self.ADDR, 7)
            self.bus.i2c_rdwr(msg)
            d = list(msg)
            if not d[0] & 0x80:
                break
            time.sleep(0.02)
        else:
            raise OSError("AHT20 busy")
        raw_h = (d[1] << 12) | (d[2] << 4) | (d[3] >> 4)
        raw_t = ((d[3] & 0x0F) << 16) | (d[4] << 8) | d[5]
        return raw_t * 200.0 / (1 << 20) - 50.0, raw_h * 100.0 / (1 << 20)


class BMP280:
    """Pressure + temperature. Address 0x77 (most AHT20+BMP280 combos) or 0x76."""

    def __init__(self, bus, addresses=(0x77, 0x76)):
        self.bus = bus
        self.addr = None
        for a in addresses:
            try:
                if bus.read_byte_data(a, 0xD0) == 0x58:   # BMP280 chip id
                    self.addr = a
                    break
            except OSError:
                continue
        if self.addr is None:
            raise OSError("BMP280 not found (chip id 0x60 at 0x76/0x77 would be a BME280)")

        c = bus.read_i2c_block_data(self.addr, 0x88, 24)

        def u16(i): return c[i] | (c[i + 1] << 8)
        def s16(i): v = u16(i); return v - 65536 if v > 32767 else v

        self.set_calibration(u16(0), s16(2), s16(4),
                             u16(6), s16(8), s16(10), s16(12), s16(14),
                             s16(16), s16(18), s16(20), s16(22))
        # config: standby 500 ms, IIR filter x16 ; ctrl_meas: temp x2, press x16, normal mode
        bus.write_byte_data(self.addr, 0xF5, 0x90)
        bus.write_byte_data(self.addr, 0xF4, 0x57)
        time.sleep(0.1)

    def set_calibration(self, T1, T2, T3, P1, P2, P3, P4, P5, P6, P7, P8, P9):
        self.T = (T1, T2, T3)
        self.P = (P1, P2, P3, P4, P5, P6, P7, P8, P9)

    def compensate(self, adc_t, adc_p):
        """Bosch datasheet floating-point formulas. Returns (temp_C, pressure_Pa)."""
        T1, T2, T3 = self.T
        P1, P2, P3, P4, P5, P6, P7, P8, P9 = self.P
        v1 = (adc_t / 16384.0 - T1 / 1024.0) * T2
        v2 = ((adc_t / 131072.0 - T1 / 8192.0) ** 2) * T3
        t_fine = v1 + v2
        temp = t_fine / 5120.0

        v1 = t_fine / 2.0 - 64000.0
        v2 = v1 * v1 * P6 / 32768.0
        v2 = v2 + v1 * P5 * 2.0
        v2 = v2 / 4.0 + P4 * 65536.0
        v1 = (P3 * v1 * v1 / 524288.0 + P2 * v1) / 524288.0
        v1 = (1.0 + v1 / 32768.0) * P1
        if v1 == 0:
            return temp, None
        p = 1048576.0 - adc_p
        p = (p - v2 / 4096.0) * 6250.0 / v1
        v1 = P9 * p * p / 2147483648.0
        v2 = p * P8 / 32768.0
        return temp, p + (v1 + v2 + P7) / 16.0

    def read(self):
        d = self.bus.read_i2c_block_data(self.addr, 0xF7, 6)
        adc_p = (d[0] << 12) | (d[1] << 4) | (d[2] >> 4)
        adc_t = (d[3] << 12) | (d[4] << 4) | (d[5] >> 4)
        return self.compensate(adc_t, adc_p)


class PiSensors:
    """Owns the I2C bus(es). Each sensor can be on its own bus, so a sensor that locks up its
    bus does not take the others down. A sensor that fails is dropped and retried on the next
    read, so it can be plugged in (or come back) without restarting.

    buses: {"BH1750": 3, "AHT20": 1, "BMP280": 1}  (bus number per sensor)"""

    def __init__(self, buses):
        if isinstance(buses, int):                   # old call style: one bus for all
            buses = {"BH1750": buses, "AHT20": buses, "BMP280": buses}
        self.bus_of = dict(buses)
        self.buses = {}                              # bus number -> SMBus
        self.light = self.aht = self.bmp = None
        if SMBus is None:
            print(f"[{now_str()}] [PI] smbus2 not installed -> Pi sensors off (.venv/bin/pip install smbus2)")
            return
        for no in sorted(set(self.bus_of.values())):
            try:
                self.buses[no] = SMBus(no)
            except OSError as e:
                print(f"[{now_str()}] [PI] Cannot open I2C bus {no} ({e}) -> sensors on it are off "
                      f"(bus 1: raspi-config I2C; bus 3: i2c-gpio overlay in config.txt)")
        if self.buses:
            print(f"[{now_str()}] [PI] I2C: " + ", ".join(f"{n} on bus {b}" for n, b in self.bus_of.items()))
            self._init_missing(report=True)

    @property
    def enabled(self):
        return bool(self.buses)

    def _init_missing(self, report=False):
        for name, attr, cls in (("BH1750", "light", BH1750), ("AHT20", "aht", AHT20),
                                ("BMP280", "bmp", BMP280)):
            bus = self.buses.get(self.bus_of.get(name))
            if bus is not None and getattr(self, attr) is None:
                try:
                    setattr(self, attr, cls(bus))
                    print(f"[{now_str()}] [PI] {name}: OK")
                except OSError as e:
                    if report:
                        print(f"[{now_str()}] [PI] {name}: NOT FOUND ({e})")

    def read(self):
        """{light_lux, air_temp_c, humidity_pct, pressure_hpa}, None for missing values."""
        self._init_missing()
        r = {k: None for k in PI_FIELDS}
        if self.light:
            try:
                r["light_lux"] = round(self.light.read_lux(), 1)
            except OSError:
                self.light = None
                print(f"[{now_str()}] [PI] BH1750 read failed, will retry")
        if self.aht:
            try:
                t, h = self.aht.read()
                r["air_temp_c"], r["humidity_pct"] = round(t, 1), round(h, 1)
            except OSError:
                self.aht = None
                print(f"[{now_str()}] [PI] AHT20 read failed, will retry")
        if self.bmp:
            try:
                _, p = self.bmp.read()
                r["pressure_hpa"] = None if p is None else round(p / 100.0, 1)
            except OSError:
                self.bmp = None
                print(f"[{now_str()}] [PI] BMP280 read failed, will retry")
        return r


# =====================================================================
#                              Receiver
# =====================================================================
class Receiver:
    """emitter: optional events.Emitter (tank log + alerts); set it after construction if it
    needs Receiver.publish. save_images=False / set_camera_interval=False / pi_sensors=False
    are for tools."""

    def __init__(self, cfg, emitter: Emitter | None = None, save_images=True,
                 set_camera_interval=True, tank=True, host=None, port=None, id_suffix="",
                 pi_sensors=True, database=True):
        self.cfg = cfg
        t = cfg["topics"]
        self.TOPIC_CAM_IMAGE = t["image"]
        self.TOPIC_CAM_STATUS = t["status"]
        self.TOPIC_CAM_CMD = t["cmd"]
        self.TOPIC_TANK_DATA = t["tank_data"]
        self.TOPIC_TANK_STATUS = t["tank_status"]
        self.TOPIC_TANK_CMD = t["tank_cmd"]
        self.tank = tank
        self.emitter = emitter
        self.save_images = save_images
        self.set_camera_interval = set_camera_interval
        self.host = host or cfg["mqtt"]["host"]
        self.port = port or cfg["mqtt"]["port"]

        self.img_dir = C.path(cfg, "raw")
        self.latest_img = C.path(cfg, "latest_image")
        self.tank_csv = C.path(cfg, "tank_csv")
        self.tank_latest = C.path(cfg, "tank_latest")
        for d in (self.img_dir, self.latest_img.parent, self.tank_csv.parent, self.tank_latest.parent):
            os.makedirs(d, exist_ok=True)

        # If an older CSV has different columns, keep it under a new name and start fresh
        if os.path.exists(self.tank_csv):
            with open(self.tank_csv, newline="") as f:
                header = next(csv.reader(f), [])
            if header != CSV_FIELDS:
                old = self.tank_csv.with_name(datetime.now().strftime("tank_log_old_%Y%m%d_%H%M%S.csv"))
                os.rename(self.tank_csv, old)
                print(f"CSV columns changed; old log saved as {old}")

        # Create CSV with header if it doesn't exist yet
        if not os.path.exists(self.tank_csv):
            with open(self.tank_csv, "w", newline="") as f:
                csv.writer(f).writerow(CSV_FIELDS)

        # (frame_id, jpeg bytes, time.monotonic() at arrival) for the vision pipeline
        self.images: queue.Queue = queue.Queue(maxsize=10)
        self.camera_online = None
        self.tank_online = None
        self._level = {"tank1": None, "tank2": None}
        self._tds_state = None
        self._pump_prev = None          # (on, locked, reason) of the last tank row
        self._last_water_cloud = None   # time.monotonic() of the last hydro/water item
        self._last_image_cloud = None   # time.monotonic() of the last hydro/image upload
        self._cloud_images = {}         # frame_id -> S3 key, for frames sent to the cloud
        self._uploads: queue.Queue = queue.Queue(maxsize=5)   # (key, jpeg bytes) for S3
        self._s3 = None
        self._uploader = None

        # Pi I2C sensors (read in a background thread, see _start_pi_sensors)
        pc = cfg.get("pi_sensors") or {}
        self.pi_cfg = pc
        self.pi_enabled = bool(tank and pi_sensors and pc.get("enabled", True))
        self.pi_interval = float(pc.get("interval_s", 5))
        self._pi_lock = threading.Lock()
        self._pi_latest = None          # last reading dict
        self._pi_time = None            # time.monotonic() of that reading
        self._pi_thread = None
        self._pi_started = time.monotonic()
        self._pi_stop = threading.Event()
        self._last_tank_rx = None       # time.monotonic() of the last tank/data message
        self._last_pi_env_cloud = None  # time.monotonic() of the last Pi-only hydro/env item
        # emitter.cloud is called from the MQTT thread and the Pi thread
        self._cloud_lock = threading.Lock()

        # Local TimescaleDB (+ DynamoDB sync through cloud_outbox). Started in start()/run_forever()
        # only when an emitter is set, so tools never write to the database.
        self.use_database = database and Store.configured(cfg)
        self.store: Store | None = None

        # Works with paho-mqtt 1.x (Raspberry Pi OS apt package) and 2.x (pip)
        client_id = cfg["mqtt"]["client_id"] + id_suffix
        try:
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        except AttributeError:
            self.client = mqtt.Client(client_id=client_id)

        m = cfg["mqtt"]
        if m.get("username"):
            self.client.username_pw_set(m["username"], os.environ.get(m.get("password_env") or "", None))
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)

    # ---------------- connection ----------------
    def start(self):
        """Connect and run the network loop in a background thread (for terrarium.main / tools)."""
        self._start_store()
        self._start_pi_sensors()
        self.client.connect(self.host, self.port, keepalive=60)
        self.client.loop_start()

    def stop(self):
        self._pi_stop.set()
        self.client.loop_stop()
        self.client.disconnect()
        if self.store:
            self.store.close()           # writes what is still buffered

    def run_forever(self):
        self._start_store()
        self._start_pi_sensors()
        self.client.connect(self.host, self.port, keepalive=60)
        print(f"Images    -> {self.img_dir}")
        print(f"Tank data -> {self.tank_csv}")
        print("Waiting for data... (Ctrl+C to stop)")
        try:
            self.client.loop_forever()
        except KeyboardInterrupt:
            print("\nStopped")
        finally:
            self._pi_stop.set()
            if self.store:
                self.store.close()

    def publish(self, topic, payload, retain=False):
        self.client.publish(topic, payload, qos=0, retain=retain)

    def send_cam(self, cmd):
        """"capture" | "flash_on" | "flash_off" | "interval:<ms>" """
        self.publish(self.TOPIC_CAM_CMD, cmd)

    def send_tank(self, cmd):
        """"cal <ppm>" | "temp <C>" | "reset" """
        self.publish(self.TOPIC_TANK_CMD, cmd)

    # ---------------- local DB + cloud routing ----------------
    def _start_store(self):
        if not self.use_database or self.store is not None or self.emitter is None:
            return
        store = Store(self.cfg)
        if store.start():
            self.store = store

    def send_cloud(self, kind, item):
        """One cloud item (water | env | status | vision ...). With db.cloud_sync: outbox it is
        queued in the local DB and the sync thread writes it to DynamoDB, so nothing is lost
        while offline; otherwise it goes through the emitter (MQTT -> IoT bridge) as before.
        terrarium.main can call this for hydro/vision items too."""
        if self.store and self.store.sync_enabled:
            return self.store.outbox(kind, item)
        if self.emitter:
            return self.emitter.cloud(kind, item)
        return False

    def _alert(self, node, level, ref, message, **extra):
        """emitter.alert + an `events` row for the dashboard."""
        if self.emitter:
            self.emitter.alert(level, ref, message, **extra)
        if self.store:
            self.store.add_event("alert", node, level, message)

    # ---------------- Pi I2C sensors ----------------
    def _start_pi_sensors(self):
        if not self.pi_enabled or self._pi_thread is not None:
            return
        default = int(self.pi_cfg.get("i2c_bus", 1))
        sensors = PiSensors({"BH1750": int(self.pi_cfg.get("bh1750_bus", default)),
                             "AHT20": int(self.pi_cfg.get("aht20_bus", default)),
                             "BMP280": int(self.pi_cfg.get("bmp280_bus", default))})
        if not sensors.enabled:
            self._pi_thread = False                 # don't try again
            return
        print(f"Pi sensors -> every {self.pi_interval:g} s (merged into tank rows)")
        self._pi_thread = threading.Thread(target=self._pi_loop, args=(sensors,),
                                           name="pi-sensors", daemon=True)
        self._pi_thread.start()

    def _pi_loop(self, sensors):
        self._pi_started = time.monotonic()         # grace period before the Pi-only fallback
        first = True
        while not self._pi_stop.is_set():
            try:
                r = sensors.read()
                with self._pi_lock:
                    self._pi_latest, self._pi_time = r, time.monotonic()
                if self.store:
                    self.store.add_weather(r)
                if first:
                    print(f"[{now_str()}] [PI] First reading: " + self._pi_line(r))
                    first = False
                self._pi_only_fallback(r)
            except Exception as e:                 # keep the thread alive
                print(f"[{now_str()}] [PI] Sensor error: {e}")
            self._pi_stop.wait(self.pi_interval)

    def pi_weather(self):
        """Latest Pi reading, or {} if there is none or it is older than 3 intervals."""
        with self._pi_lock:
            if self._pi_latest is None or time.monotonic() - self._pi_time > 3 * self.pi_interval:
                return {}
            return dict(self._pi_latest)

    @staticmethod
    def _pi_line(r):
        return (f"Light {fmt(r.get('light_lux'), ' lux')} | Air {fmt(r.get('air_temp_c'), ' C')} | "
                f"Hum {fmt(r.get('humidity_pct'), ' %')} | Press {fmt(r.get('pressure_hpa'), ' hPa')}")

    def _pi_only_fallback(self, r):
        """When the tank node has been quiet, still print/send the Pi weather on its own."""
        quiet_after = max(3 * self.pi_interval, 30)
        last = self._last_tank_rx if self._last_tank_rx is not None else self._pi_started
        if time.monotonic() - last < quiet_after:
            return                                  # tank rows carry the Pi values
        if not any(r.get(k) is not None for k in PI_FIELDS):
            return
        every = self.cfg.get("cloud", {}).get("water_interval_s", 60)
        now = time.monotonic()
        if self._last_pi_env_cloud is not None and now - self._last_pi_env_cloud < every:
            return
        self._last_pi_env_cloud = now
        print(f"[{now_str()}] [PI] (no tank data) " + self._pi_line(r))
        if not self.emitter:
            return
        with self._cloud_lock:
            self.send_cloud("env", {
                "node": "tank",                             # same node as the merged rows
                "air_temp_c": r["air_temp_c"],
                "humidity": r["humidity_pct"],              # table column is `humidity`
                "light_lux": r["light_lux"],
                "rain": None,
                "rain_level": None,
                "rain_pct": None,
                "pressure_hpa": r["pressure_hpa"],
            })

    # ---------------- handlers ----------------
    def handle_image(self, data):
        # Quick check that this is a JPEG (starts with FF D8)
        if len(data) < 4 or data[:2] != b"\xff\xd8":
            print(f"[{now_str()}] [CAM] Ignored non-JPEG payload ({len(data)} bytes)")
            return
        t_recv = time.monotonic()
        name = datetime.now().strftime("img_%Y%m%d_%H%M%S_%f")[:-3] + ".jpg"
        if self.save_images:
            with open(os.path.join(self.img_dir, name), "wb") as f:
                f.write(data)
            write_atomic(self.latest_img, data)
        print(f"[{now_str()}] [CAM] {'Saved' if self.save_images else 'Got'} {name} ({len(data)} bytes)")
        try:
            self.images.put_nowait((name[:-4], bytes(data), t_recv))
        except queue.Full:  # pipeline is behind: drop the oldest frame, keep the newest
            self.images.get_nowait()
            self.images.put_nowait((name[:-4], bytes(data), t_recv))
        self.send_image_cloud(name[:-4], data)

    def send_image_cloud(self, frame_id, data):
        """Queue the JPEG for upload to s3://cloud.s3_bucket/cloud.image_key (boto3, background
        thread). No MQTT and no IoT Rule involved, so there is no 128 KB limit."""
        c = self.cfg.get("cloud", {})
        bucket = c.get("s3_bucket") if c.get("enabled") else None
        if not bucket or not self.emitter:         # tools (bench) never upload
            return
        if len(data) > c.get("image_max_kb", 2048) * 1024:
            print(f"[{now_str()}] [CAM] {frame_id} is {len(data) // 1024} KB > image_max_kb: kept local only")
            return
        now = time.monotonic()
        every = c.get("image_interval_s", 60)
        if self._last_image_cloud is not None and now - self._last_image_cloud < every:
            return
        if not self._start_uploader(c):
            return
        key = c.get("image_key", "vision/{frame_id}.jpg").format(frame_id=frame_id)
        try:
            self._uploads.put_nowait((bucket, key, bytes(data)))
        except queue.Full:                         # S3 slow/offline: skip this frame
            print(f"[{now_str()}] [CAM] upload queue full, {frame_id} kept local only")
            return
        self._last_image_cloud = now
        self._cloud_images[frame_id] = key
        while len(self._cloud_images) > 50:        # forget keys the pipeline never asked for
            self._cloud_images.pop(next(iter(self._cloud_images)))

    def _start_uploader(self, c):
        """Create the S3 client and upload thread once. False if boto3/credentials are missing."""
        if self._uploader is not None:
            return bool(self._uploader)            # False = already failed once, stay local
        try:
            import boto3
            self._s3 = boto3.client("s3", region_name=c.get("s3_region", "ap-southeast-1"))
        except Exception as e:
            print(f"[{now_str()}] [CAM] S3 disabled ({e}); install python3-boto3 and run aws configure")
            self._uploader = False
            return False
        self._uploader = threading.Thread(target=self._upload_loop, name="s3-upload", daemon=True)
        self._uploader.start()
        return True

    def _upload_loop(self):
        while True:
            bucket, key, data = self._uploads.get()
            try:
                self._s3.put_object(Bucket=bucket, Key=key, Body=data, ContentType="image/jpeg")
                print(f"[{now_str()}] [CAM] -> s3://{bucket}/{key} ({len(data) // 1024} KB)")
            except Exception as e:                 # keep running; the local copy is still saved
                print(f"[{now_str()}] [CAM] S3 upload failed for {key}: {e}")

    def image_key(self, frame_id):
        """S3 key of this frame if it was uploaded, else None (for the hydro/vision item)."""
        return self._cloud_images.pop(frame_id, None)

    def handle_cam_status(self, status):
        print(f"[{now_str()}] [CAM] Status: {status}")
        online = status == "online"
        if online == self.camera_online:
            return
        was_known, self.camera_online = self.camera_online is not None, online
        if self.store:
            self.store.add_event("status", "camera", "online" if online else "offline")
        cap = self.cfg["capture"]
        if self.emitter:
            with self._cloud_lock:
                self.send_cloud("status", {"node": "camera", "status": "online" if online else "offline"})
        if online and self.set_camera_interval:
            # Camera (re)booted with its 5 s default: use the Pi's period instead
            self.send_cam(f"interval:{int(cap['interval_s'] * 1000)}")
            self.send_cam("flash_on" if cap.get("flash") else "flash_off")
        if self.emitter and not online:
            self._alert("camera", "warning", None, "Camera offline")
        elif self.emitter and was_known:
            self._alert("camera", "info", None, "Camera back online")

    def handle_tank(self, data):
        try:
            d = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            print(f"[{now_str()}] [TANK] Bad JSON ({e}): {data[:100]!r}")
            return
        if not isinstance(d, dict):
            print(f"[{now_str()}] [TANK] Ignored non-object JSON: {data[:100]!r}")
            return
        self._last_tank_rx = time.monotonic()

        # Rain comes from the tank node; light/air/humidity/pressure from the Pi's I2C sensors.
        # If the Pi has no value (sensor missing or Pi sensors off), fall back to whatever the
        # tank node sent (older firmware still sends those fields).
        weather = {k: d.get(k) for k in WEATHER_FIELDS}
        pi = self.pi_weather()
        for k in PI_FIELDS:
            if pi.get(k) is not None:
                weather[k] = pi[k]

        t1 = d.get("tank1", {}) or {}
        t2 = d.get("tank2", {}) or {}
        pump = d.get("pump", {}) or {}
        row = {
            "time": now_str(),
            "tds_ppm": d.get("tds_ppm"),
            "ec_us_cm": d.get("ec_us_cm"),
            "tds_v": d.get("tds_v"),
            "k_value": d.get("k_value"),
            "tank1_level": t1.get("level"),
            "tank1_switch": t1.get("switch"),
            "tank2_level": t2.get("level"),
            "tank2_switch": t2.get("switch"),
            **weather,
            "pump_state": pump.get("state"),
            "pump_mode": pump.get("mode"),
            "pump_locked": pump.get("locked"),
            "pump_reason": pump.get("reason"),
            "pump_run_s": pump.get("run_s"),
            "reason": d.get("reason"),
            "rssi": d.get("rssi"),
            "uptime_s": d.get("uptime_s"),
        }

        with open(self.tank_csv, "a", newline="") as f:
            csv.DictWriter(f, fieldnames=CSV_FIELDS).writerow(row)
        write_atomic(self.tank_latest, json.dumps(row, indent=2), mode="w")
        if self.store:
            self.store.add_tank(row, datetime.now(timezone.utc))

        flag = {"tank1_change": "  <-- FLOAT CHANGED", "tank2_change": "  <-- FLOAT CHANGED",
                "pump_on": "  <-- PUMP ON", "pump_off": "  <-- PUMP OFF"}.get(row["reason"], "")
        pump_txt = ("LOCKED" if row["pump_locked"] else fmt(row["pump_state"])) if pump else "-"
        print(f"[{row['time']}] [TANK] TDS {fmt(row['tds_ppm'], ' ppm')} | "
              f"EC {fmt(row['ec_us_cm'], ' uS/cm')} | "
              f"Tank1 {row['tank1_level']} | Tank2 {row['tank2_level']} | Pump {pump_txt}{flag}")
        print(f"{'':22}[WEATHER] Light {fmt(row['light_lux'], ' lux')} | "
              f"Air {fmt(row['air_temp_c'], ' C')} | Hum {fmt(row['humidity_pct'], ' %')} | "
              f"Press {fmt(row['pressure_hpa'], ' hPa')} | "
              f"Rain {fmt(row['rain'])} ({fmt(row['rain_pct'], '%')}) | RSSI {fmt(row['rssi'])}")

        if self.emitter:
            self.emitter.emit("tank", {k: v for k, v in row.items() if k != "time"})
            self.check_tank_alerts(row)
            self.send_water_cloud(row)

    def send_water_cloud(self, row):
        """hydro/water + hydro/env items: every cloud.water_interval_s (firmware sends every 5 s)
        and on every float change. Column names match the DynamoDB table."""
        every = self.cfg.get("cloud", {}).get("water_interval_s", 60)
        now = time.monotonic()
        changed = row["reason"] in IMMEDIATE_REASONS
        if not changed and self._last_water_cloud is not None and now - self._last_water_cloud < every:
            return
        with self._cloud_lock:
            sent = self.send_cloud("water", {
                "node": "tank",
                "tds_ppm": row["tds_ppm"],
                "ec_us_cm": row["ec_us_cm"],
                "tank1_level": row["tank1_level"],
                "tank2_level": row["tank2_level"],
                "pump_state": row["pump_state"],
                "pump_locked": row["pump_locked"],
                "pump_reason": row["pump_reason"],
                "reason": row["reason"],
                "rssi": row["rssi"],
                "uptime_s": row["uptime_s"],
            })
            if any(row[k] is not None for k in WEATHER_FIELDS):
                sent = self.send_cloud("env", {
                    "node": "tank",
                    "air_temp_c": row["air_temp_c"],
                    "humidity": row["humidity_pct"],          # table column is `humidity`
                    "light_lux": row["light_lux"],
                    "rain": rain_number(row["rain"]),          # table column is a Number
                    "rain_level": row["rain"] if isinstance(row["rain"], str) else None,
                    "rain_pct": row["rain_pct"],
                    "pressure_hpa": row["pressure_hpa"],
                }) or sent
        if sent:
            self._last_water_cloud = now

    def handle_tank_status(self, status):
        print(f"[{now_str()}] [TANK] Status: {status}")
        online = status == "online"
        if online == self.tank_online:
            return
        was_known, self.tank_online = self.tank_online is not None, online
        if self.store:
            self.store.add_event("status", "tank", "online" if online else "offline")
        if self.emitter:
            with self._cloud_lock:
                self.send_cloud("status", {"node": "tank", "status": "online" if online else "offline"})
        if self.emitter and not online:
            self._alert("tank", "warning", None, "Tank sensor node offline")
        elif self.emitter and was_known:
            self._alert("tank", "info", None, "Tank sensor node back online")

    def send_pump(self, cmd):
        """"on [seconds]" | "off" | "auto" | "reset" | "" (status)  -> tank/cmd "pump ..." """
        self.send_tank(f"pump {cmd}".strip())

    def check_pump_alerts(self, row):
        """Refill pump (Tank 2 -> Tank 1) alerts, on transitions only."""
        if row["pump_state"] is None:                # older firmware without a pump
            return
        on, locked, why = row["pump_state"] == "ON", bool(row["pump_locked"]), row["pump_reason"]
        prev, self._pump_prev = self._pump_prev, (on, locked, why)
        if prev is None:                             # first reading after start
            if locked:
                self._alert("pump", "warning", None, f"Refill pump is LOCKED: {PUMP_REASON_TEXT.get(why, why)}. "
                            "Fix it, then send 'pump reset'.", pump_reason=why)
            return
        was_on, was_locked, _ = prev
        if on and not was_on:
            self._alert("pump", "info", None, "Refill pump ON (manual)" if why == "manual"
                        else "Refill pump ON - Tank 1 LOW, filling from Tank 2", pump_reason=why)
        elif was_on and not on:
            run = row["pump_run_s"]
            if why == "source_empty":
                self._alert("pump", "warning", None, "Refill pump stopped - Tank 2 (reserve) is empty, "
                            "refill Tank 2", pump_reason=why)
            elif why != "timeout":                   # timeout is reported as LOCKED below
                text = {"full": "Tank 1 full", "manual_off": "switched off", "manual_done": "manual run done"}
                self._alert("pump", "info", None, f"Refill pump OFF - {text.get(why, why)}"
                            + (f" (ran {run} s)" if run is not None else ""), pump_reason=why)
        if locked and not was_locked:
            self._alert("pump", "warning", None, f"Refill pump LOCKED: {PUMP_REASON_TEXT.get(why, why)}. "
                        "Check pump, hose and floats, then send 'pump reset'.", pump_reason=why)
        elif was_locked and not locked:
            self._alert("pump", "info", None, "Refill pump unlocked", pump_reason=why)

    def check_tank_alerts(self, row):
        """Alerts fire on transitions only, never on every 5 s reading."""
        self.check_pump_alerts(row)
        for tank in ("tank1", "tank2"):
            level, prev = row[f"{tank}_level"], self._level[tank]
            self._level[tank] = level
            name = tank.replace("tank", "Tank ")
            if level == "LOW" and prev != "LOW":
                self._alert("tank", "warning", None, f"{name} water LOW - refill needed", tank=tank)
            elif level == "HIGH" and prev == "LOW":
                self._alert("tank", "info", None, f"{name} water back to HIGH", tank=tank)

        tds = row["tds_ppm"]
        lo, hi = self.cfg.get("tank", {}).get("tds_min_ppm"), self.cfg.get("tank", {}).get("tds_max_ppm")
        if not isinstance(tds, (int, float)) or lo is None or hi is None:
            return
        state = "low" if tds < lo else "high" if tds > hi else "ok"
        prev, self._tds_state = self._tds_state, state
        if state == prev:
            return
        if state == "low":
            self._alert("tank", "warning", None, f"Nutrient TDS low: {tds:.0f} ppm (< {lo})", tds_ppm=tds)
        elif state == "high":
            self._alert("tank", "warning", None, f"Nutrient TDS high: {tds:.0f} ppm (> {hi})", tds_ppm=tds)
        elif prev is not None:
            self._alert("tank", "info", None, f"Nutrient TDS back in range: {tds:.0f} ppm", tds_ppm=tds)

    # ---------------- MQTT callbacks ----------------
    def on_connect(self, client, userdata, flags, rc, properties=None):
        print(f"[{now_str()}] Connected to broker (rc={rc})")
        topics = [(self.TOPIC_CAM_IMAGE, 0), (self.TOPIC_CAM_STATUS, 1)]
        if self.tank:
            topics += [(self.TOPIC_TANK_DATA, 0), (self.TOPIC_TANK_STATUS, 1)]
        client.subscribe(topics)

    def on_disconnect(self, client, userdata, *args):
        print(f"[{now_str()}] Disconnected from broker, reconnecting...")

    def on_message(self, client, userdata, msg):
        try:
            if msg.topic == self.TOPIC_CAM_IMAGE:
                self.handle_image(msg.payload)
            elif msg.topic == self.TOPIC_TANK_DATA:
                self.handle_tank(msg.payload)
            elif msg.topic == self.TOPIC_CAM_STATUS:
                self.handle_cam_status(msg.payload.decode(errors="ignore").strip())
            elif msg.topic == self.TOPIC_TANK_STATUS:
                self.handle_tank_status(msg.payload.decode(errors="ignore").strip())
        except Exception as e:  # keep running even if one message fails
            print(f"[{now_str()}] Error handling {msg.topic}: {e}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="path to config.yaml")
    ap.add_argument("--host", default=None, help="broker host (default: mqtt.host in config)")
    ap.add_argument("--port", type=int, default=None, help="broker port (default: mqtt.port in config)")
    args = ap.parse_args()

    cfg = C.load(args.config)
    # Own client id so it can run next to terrarium.main without kicking it off the broker
    rx = Receiver(cfg, host=args.host, port=args.port, id_suffix="-receiver")
    rx.emitter = Emitter(cfg, C.path(cfg, "logs"), publish=rx.publish)
    rx.run_forever()


if __name__ == "__main__":
    main()