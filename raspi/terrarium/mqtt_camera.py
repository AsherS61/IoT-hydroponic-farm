"""MQTT link to the ESP32-CAM (firmware in ../Esp32-CAM).

Firmware protocol (plain-text commands on topics.cmd):
  "capture"         take & publish one JPEG now
  "flash_on"/"flash_off"
  "interval:<ms>"   auto-capture period (0 = off)
The camera publishes raw JPEG bytes on topics.image and "online"/"offline" on topics.status.

The Pi owns the capture timing: whenever the camera comes online we send "interval:0"
(turn off auto-capture) and then request frames ourselves. The firmware sends no frame id,
so the first image that arrives after a request is that request's frame; the Pi assigns
the frame_id. If topics.meta is set and the firmware publishes JSON meta before the image,
it is attached (gives capture_ms for the latency breakdown).
"""
from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime

import paho.mqtt.client as mqtt

log = logging.getLogger("terrarium.mqtt")

CMD_CAPTURE = "capture"
CMD_FLASH_ON = "flash_on"
CMD_FLASH_OFF = "flash_off"


def cmd_interval(ms: int) -> str:
    return f"interval:{int(ms)}"


def new_frame_id() -> str:
    return datetime.now().strftime("%Y%m%dT%H%M%S_%f")[:-3]


@dataclass
class Frame:
    frame_id: str
    jpeg: bytes
    meta: dict
    t_cmd: float | None          # time.monotonic() when the capture cmd was sent (None = unrequested)
    t_recv: float                # time.monotonic() when the image arrived
    timings: dict = field(default_factory=dict)


class CameraClient:
    def __init__(self, cfg: dict, disable_auto_capture: bool | None = None):
        self.cfg = cfg
        self.t = cfg["topics"]
        m = cfg["mqtt"]
        self.disable_auto = (cfg["capture"].get("disable_camera_auto_capture", True)
                             if disable_auto_capture is None else disable_auto_capture)
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=m["client_id"])
        if m.get("username"):
            self.client.username_pw_set(m["username"], os.environ.get(m.get("password_env") or "", None))
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.frames: queue.Queue[Frame] = queue.Queue()
        self._pending_meta: dict | None = None
        self._request: tuple[str, float] | None = None    # (frame_id, t_cmd) awaiting an image
        self._lock = threading.Lock()
        self.camera_online = False
        self.connected = threading.Event()

    # --- connection -------------------------------------------------------
    def start(self) -> None:
        m = self.cfg["mqtt"]
        self.client.connect(m["host"], m["port"], keepalive=60)
        self.client.loop_start()
        if not self.connected.wait(10):
            raise TimeoutError(f"could not connect to MQTT broker {m['host']}:{m['port']}")

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("MQTT connect failed: %s", reason_code)
            return
        log.info("MQTT connected")
        for key in ("image", "meta", "status"):
            if self.t.get(key):
                client.subscribe(self.t[key], qos=0)
        self.connected.set()

    def publish(self, topic: str, payload: str | bytes, retain: bool = False) -> None:
        self.client.publish(topic, payload, qos=0, retain=retain)

    def send_cmd(self, cmd: str) -> None:
        self.publish(self.t["cmd"], cmd)

    # --- receive ----------------------------------------------------------
    def _on_message(self, client, userdata, msg):
        # Keep this fast: never process images on the network thread.
        if msg.topic == self.t["status"]:
            online = msg.payload.decode(errors="ignore").strip() == "online"
            if online and not self.camera_online and self.disable_auto:
                self.send_cmd(cmd_interval(0))       # camera (re)booted: Pi controls timing
            self.camera_online = online
            log.info("camera %s", "online" if online else "offline")
        elif self.t.get("meta") and msg.topic == self.t["meta"]:
            try:
                meta = json.loads(msg.payload)
            except ValueError:
                log.warning("bad meta payload")
                return
            with self._lock:
                self._pending_meta = meta
        elif msg.topic == self.t["image"]:
            t_recv = time.monotonic()
            with self._lock:
                meta, self._pending_meta = self._pending_meta or {}, None
                req, self._request = self._request, None
            fid, t_cmd = req if req else (meta.get("frame_id") or new_frame_id(), None)
            self.frames.put(Frame(fid, bytes(msg.payload), meta, t_cmd, t_recv))

    # --- capture ----------------------------------------------------------
    def request_capture(self, flash: bool = False) -> str:
        fid = new_frame_id()
        if flash:
            self.send_cmd(CMD_FLASH_ON)
            time.sleep(0.15)
        with self._lock:
            self._request = (fid, time.monotonic())
        self.send_cmd(CMD_CAPTURE)
        return fid

    def capture(self, flash: bool = False, timeout: float = 10, retries: int = 1) -> Frame | None:
        """Request one frame and wait for it (re-requests on timeout)."""
        try:
            for attempt in range(retries + 1):
                while not self.frames.empty():       # drop stale / unrequested frames
                    self.frames.get_nowait()
                fid = self.request_capture(flash)
                deadline = time.monotonic() + timeout
                while (left := deadline - time.monotonic()) > 0:
                    try:
                        fr = self.frames.get(timeout=left)
                    except queue.Empty:
                        break
                    if fr.frame_id == fid:
                        return fr
                log.warning("no frame for %s (attempt %d)", fid, attempt + 1)
                with self._lock:
                    self._request = None
            return None
        finally:
            if flash:
                self.send_cmd(CMD_FLASH_OFF)
