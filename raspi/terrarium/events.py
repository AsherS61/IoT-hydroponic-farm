"""Outputs -> system behaviour (rubric 8). Everything goes through emit()."""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("terrarium.events")
BKK = timezone(timedelta(hours=7))


def now_iso() -> str:
    return datetime.now(BKK).isoformat(timespec="seconds")


class Emitter:
    """Writes every record to logs/<name>.jsonl and (optionally) publishes it to MQTT.

    `publish` is any callable(topic: str, payload: str) - e.g. Receiver.publish.
    Thread-safe: the vision loop (main thread) and the Receiver (MQTT thread) both emit.
    """

    def __init__(self, cfg: dict, log_dir: Path, publish=None):
        self.topics = cfg["topics"]
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.publish = publish if cfg["mqtt"].get("publish_results") else None
        self._lock = threading.Lock()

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

    def alert(self, level: str, hole: int | None, message: str, **extra) -> None:
        notify(f"[{level.upper()}] {message}")
        self.emit("alerts", {"level": level, "hole": hole, "message": message, **extra})


def notify(message: str) -> None:
    """Pluggable notification channel. Console for now; Telegram/LINE bot later."""
    log.warning(message)
