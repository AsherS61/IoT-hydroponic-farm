"""Outputs -> system behaviour (rubric 8). Everything goes through emit()."""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .notify import DiscordNotifier

log = logging.getLogger("terrarium.events")
BKK = timezone(timedelta(hours=7))


def now_iso() -> str:
    return datetime.now(BKK).isoformat(timespec="seconds")


def cloud_ts(dt: datetime | None = None) -> str:
    """DynamoDB sort key format: Bangkok time, milliseconds, no offset - 2026-11-26T20:25:50.264"""
    return (dt or datetime.now(BKK)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]


class Emitter:
    """Writes every record to logs/<name>.jsonl and (optionally) publishes it to MQTT.

    `publish` is any callable(topic: str, payload: str) - e.g. Receiver.publish.
    Thread-safe: the vision loop (main thread) and the Receiver (MQTT thread) both emit.

    cloud() publishes DynamoDB items on hydro/* (cfg['cloud']); the Mosquitto bridge on the Pi
    forwards those topics to AWS IoT Core, where an IoT Rule writes them to the table
    (partition key `topic`, sort key `ts`).
    """

    def __init__(self, cfg: dict, log_dir: Path, publish=None, remote_notify: bool | None = None):
        self.topics = cfg["topics"]
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.publish = publish if cfg["mqtt"].get("publish_results") else None
        self._lock = threading.Lock()
        c = cfg.get("cloud", {})
        self.cloud_topics = (c.get("topics") or {}) if c.get("enabled") else {}
        self.cloud_device = c.get("device")
        self._cloud_publish = publish                 # independent of publish_results
        self._cloud_last: dict[str, datetime] = {}    # topic -> last ts, keeps (topic, ts) unique
        # Discord (notify.discord in config.yaml). Default: only live runs (they pass `publish`),
        # so offline --image runs over old photos never post to the channel.
        if remote_notify is None:
            remote_notify = publish is not None
        self.notifier = DiscordNotifier.from_config(cfg) if remote_notify else None

    def emit(self, kind: str, payload: dict) -> None:
        """kind is a key of cfg['topics'] (growth, ai, alerts) or a log-only name (events, tank)."""
        payload = {"ts": now_iso(), **payload}
        line = json.dumps(payload)
        with self._lock, open(self.log_dir / f"{kind}.jsonl", "a") as f:
            f.write(line + "\n")
        if self.publish and kind in self.topics:
            try:
                self.publish(self.topics[kind], line)
            except Exception as e:  # never let output break the loop
                log.warning("publish %s failed: %s", kind, e)

    def cloud(self, key: str, fields: dict) -> bool:
        """Publish one DynamoDB item {topic, ts, device, **fields} to cloud.topics[key].
        None values are dropped. Also logged to logs/cloud.jsonl. Returns True if published."""
        topic = self.cloud_topics.get(key)
        if not topic or not self._cloud_publish:
            return False
        with self._lock:
            # (topic, ts) is the primary key: two items in the same millisecond would overwrite
            dt = datetime.now(BKK)
            last = self._cloud_last.get(topic)
            if last and dt <= last:
                dt = last + timedelta(milliseconds=1)
            self._cloud_last[topic] = dt
            item = {"topic": topic, "ts": cloud_ts(dt)}
            if self.cloud_device:
                item["device"] = self.cloud_device
            item.update({k: v for k, v in fields.items() if v is not None})
            line = json.dumps(item)
            with open(self.log_dir / "cloud.jsonl", "a") as f:
                f.write(line + "\n")
        try:
            self._cloud_publish(topic, line)
            return True
        except Exception as e:  # never let output break the loop
            log.warning("cloud publish %s failed: %s", topic, e)
            return False

    def alert(self, level: str, hole: int | None, message: str, image: str | Path | None = None,
              **extra) -> None:
        """level: info | warning | critical. image: optional file attached to the Discord post."""
        notify(f"[{level.upper()}] {message}")
        if self.notifier:
            self.notifier.send(level, message, hole=hole, image=image)
        self.emit("alerts", {"level": level, "hole": hole, "message": message, **extra})


def notify(message: str) -> None:
    """Console line for every alert (Discord is sent by Emitter.alert, see notify.py)."""
    log.warning(message)
