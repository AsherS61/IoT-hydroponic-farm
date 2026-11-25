"""MQTT link to the ESP32-CAM: send capture commands, receive and pair meta + JPEG."""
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


@dataclass
class Frame:
    frame_id: str
    jpeg: bytes
    meta: dict
    t_cmd: float | None          # time.monotonic() when the capture cmd was sent
    t_recv: float                # time.monotonic() when the image arrived
    timings: dict = field(default_factory=dict)


class CameraClient:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.t = cfg["topics"]
        m = cfg["mqtt"]
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=m["client_id"])
        if m.get("username"):
            self.client.username_pw_set(m["username"], os.environ.get(m.get("password_env", ""), None))
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.frames: queue.Queue[Frame] = queue.Queue()
        self._pending_meta: dict | None = None
        self._cmd_times: dict[str, float] = {}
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
            client.subscribe(self.t[key], qos=0)
        self.connected.set()

    def publish(self, topic: str, payload: str | bytes, retain: bool = False) -> None:
        self.client.publish(topic, payload, qos=0, retain=retain)

    # --- receive ----------------------------------------------------------
    def _on_message(self, client, userdata, msg):
        # Keep this fast: never process images on the network thread.
        if msg.topic == self.t["status"]:
            self.camera_online = msg.payload.decode(errors="ignore") == "online"
            log.info("camera %s", "online" if self.camera_online else "offline")
        elif msg.topic == self.t["meta"]:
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
                fid = meta.get("frame_id") or datetime.now().strftime("%Y%m%dT%H%M%S_%f")[:-3]
                t_cmd = self._cmd_times.pop(fid, None)
            self.frames.put(Frame(fid, bytes(msg.payload), meta, t_cmd, t_recv))

    # --- capture ----------------------------------------------------------
    def request_capture(self, flash: bool = False, frame_id: str | None = None) -> str:
        fid = frame_id or datetime.now().strftime("%Y%m%dT%H%M%S_%f")[:-3]
        with self._lock:
            self._cmd_times[fid] = time.monotonic()
        self.publish(self.t["cmd"], json.dumps({"cmd": "capture", "frame_id": fid, "flash": flash}))
        return fid

    def capture(self, flash: bool = False, timeout: float = 10, retries: int = 1) -> Frame | None:
        """Request one frame and wait for it (re-requests on timeout)."""
        for attempt in range(retries + 1):
            # drop stale frames from earlier requests
            while not self.frames.empty():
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
        return None
