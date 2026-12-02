"""
Discord alerts: every Emitter.alert() is also posted to a Discord channel through a webhook.

Setup (once):
  1. Discord: channel settings -> Integrations -> Webhooks -> New Webhook -> Copy Webhook URL
  2. On the Pi add this line to /etc/terrarium.env (the systemd service reads it):
         DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...
     or `export DISCORD_WEBHOOK_URL=...` in the shell before running by hand.
     Never commit it: anyone who has the URL can post to the channel.
  3. Test: python -m tools.notify_test

No URL set -> alerts go to the console / logs / MQTT only, exactly as before.

Sending runs on a background thread, so a slow or dead internet never blocks the vision loop
or the MQTT thread. A message that fails is retried a few times, then dropped (the alert is
still in logs/alerts.jsonl, the `events` table and the Grafana alerts panel).
Only the Python standard library is used (no extra pip install).

config.yaml:
    notify:
      discord:
        enabled: true
        webhook_env: DISCORD_WEBHOOK_URL
        min_level: warning     # info | warning | error/critical
        attach_image: true     # "ready to harvest" alerts carry the annotated frame
        dedupe_s: 120          # same text again within this many seconds is not re-sent
        username: Hydroponic Farm
"""
from __future__ import annotations

import atexit
import json
import logging
import os
import queue
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("terrarium.notify")

LEVELS = {"info": 0, "warning": 1, "error": 2, "critical": 2}
STYLE = {  # level -> (embed title, embed colour)
    "info": ("ℹ️ Info", 0x2ECC71),
    "warning": ("⚠️ Warning", 0xF1C40F),
    "error": ("🚨 Error", 0xE74C3C),
    "critical": ("🚨 Critical", 0xE74C3C),
}
MAX_IMAGE_BYTES = 8 * 1024 * 1024   # Discord's upload limit for a server without boosts
MIN_GAP_S = 0.5                     # webhooks allow ~5 requests / 2 s
# Discord (Cloudflare) refuses the default "Python-urllib" user agent
USER_AGENT = "DiscordBot (terrarium-notify, 1.0)"


class DiscordNotifier:
    def __init__(self, url: str, *, min_level: str = "warning", dedupe_s: float = 120,
                 attach_image: bool = True, username: str = "Hydroponic Farm",
                 device: str | None = None, max_queue: int = 100, timeout_s: float = 10):
        self.url = url
        self.min_level = LEVELS.get(min_level, 0)
        self.dedupe_s = dedupe_s
        self.attach_image = attach_image
        self.username = username
        self.device = device
        self.timeout_s = timeout_s
        self._q: queue.Queue = queue.Queue(maxsize=max_queue)
        self._recent: dict[str, float] = {}       # message text -> when it was last queued
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, name="discord-notify", daemon=True)
        self._thread.start()
        atexit.register(self.close)

    @classmethod
    def from_config(cls, cfg: dict) -> "DiscordNotifier | None":
        """None when notify.discord is disabled or the webhook env var is not set."""
        d = (cfg.get("notify") or {}).get("discord") or {}
        if not d.get("enabled", False):
            return None
        env = d.get("webhook_env", "DISCORD_WEBHOOK_URL")
        url = os.environ.get(env, "").strip()
        if not url:
            log.info("Discord alerts off: %s is not set", env)
            return None
        if not url.startswith(("https://", "http://")):
            log.warning("Discord alerts off: %s is not a URL", env)
            return None
        log.info("Discord alerts on (min level %s)", d.get("min_level", "warning"))
        return cls(url,
                   min_level=d.get("min_level", "warning"),
                   dedupe_s=float(d.get("dedupe_s", 120)),
                   attach_image=bool(d.get("attach_image", True)),
                   username=d.get("username", "Hydroponic Farm"),
                   device=(cfg.get("cloud") or {}).get("device"))

    # ---------------- called by Emitter.alert (any thread) ----------------
    def send(self, level: str, message: str, hole: int | None = None,
             image: str | Path | None = None) -> bool:
        """Queue one alert. Returns False if it was filtered, a duplicate or the queue is full."""
        level = level if level in LEVELS else "warning"
        if LEVELS[level] < self.min_level:
            return False
        now = time.monotonic()
        with self._lock:
            last = self._recent.get(message)
            if last is not None and now - last < self.dedupe_s:
                return False                      # e.g. a float switch bobbing LOW/HIGH
            self._recent[message] = now
            if len(self._recent) > 500:
                self._recent = {m: t for m, t in self._recent.items() if now - t < self.dedupe_s}
        item = (level, message, hole, image if self.attach_image else None, datetime.now(timezone.utc))
        try:
            self._q.put_nowait(item)
        except queue.Full:
            log.warning("Discord queue full, dropped: %s", message)
            return False
        return True

    def close(self, timeout: float = 3.0) -> None:
        """Give queued messages a moment to go out (runs at exit, e.g. after --once)."""
        deadline = time.monotonic() + timeout
        while self._q.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.05)

    # ---------------- background thread ----------------
    def _run(self) -> None:
        while True:
            item = self._q.get()
            try:
                self._deliver(*item)
            except Exception as e:  # never let one bad message kill the thread
                log.warning("Discord send failed: %s", e)
            finally:
                self._q.task_done()
            time.sleep(MIN_GAP_S)

    def _deliver(self, level, message, hole, image, ts) -> None:
        payload, files = self._build(level, message, hole, image, ts)
        for attempt in range(4):
            status, retry_after = self._post(payload, files)
            if status is not None and 200 <= status < 300:
                return
            if status == 429:                                   # rate limited: wait as told
                time.sleep(min(retry_after or 1.0, 30))
            elif status is None or status >= 500:               # no internet / Discord down
                time.sleep(2 * 2 ** attempt)
            else:                                               # 401/403/404: bad or deleted webhook
                log.warning("Discord rejected the alert (HTTP %s) - check the webhook URL", status)
                return
        log.warning("Discord alert dropped after retries: %s", message)

    def _build(self, level, message, hole, image, ts):
        title, colour = STYLE[level]
        embed = {"title": title, "description": message[:4000], "color": colour,
                 "timestamp": ts.isoformat()}
        if hole is not None:
            embed["fields"] = [{"name": "Hole", "value": f"#{hole}", "inline": True}]
        if self.device:
            embed["footer"] = {"text": self.device}
        payload = {"username": self.username, "embeds": [embed],
                   "allowed_mentions": {"parse": []}}     # alert text can never ping @everyone
        files = []
        if image:
            p = Path(image)
            try:
                data = p.read_bytes()
            except OSError as e:
                log.warning("Discord: cannot attach %s: %s", p, e)
                data = None
            if data and len(data) <= MAX_IMAGE_BYTES:
                ctype = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
                embed["image"] = {"url": f"attachment://{p.name}"}
                files.append((p.name, data, ctype))
        return payload, files

    def _post(self, payload: dict, files: list) -> tuple[int | None, float | None]:
        """POST once. Returns (HTTP status or None if unreachable, retry_after seconds on 429)."""
        if files:
            boundary = uuid.uuid4().hex
            body = _multipart(payload, files, boundary)
            ctype = f"multipart/form-data; boundary={boundary}"
        else:
            body = json.dumps(payload).encode()
            ctype = "application/json"
        req = urllib.request.Request(self.url, data=body, method="POST",
                                     headers={"Content-Type": ctype, "User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                return r.status, None
        except urllib.error.HTTPError as e:
            retry = None
            if e.code == 429:
                try:
                    retry = float(json.loads(e.read() or b"{}").get("retry_after", 1))
                except (ValueError, AttributeError):
                    retry = float(e.headers.get("Retry-After") or 1)
            return e.code, retry
        except (urllib.error.URLError, OSError) as e:    # DNS, refused, timeout
            log.debug("Discord unreachable: %s", e)
            return None, None


def _multipart(payload: dict, files: list, boundary: str) -> bytes:
    """multipart/form-data body: payload_json + files[i] (what Discord expects for uploads)."""
    sep = f"--{boundary}\r\n".encode()
    out = [sep, b'Content-Disposition: form-data; name="payload_json"\r\n',
           b"Content-Type: application/json\r\n\r\n", json.dumps(payload).encode(), b"\r\n"]
    for i, (name, data, ctype) in enumerate(files):
        out += [sep, f'Content-Disposition: form-data; name="files[{i}]"; filename="{name}"\r\n'.encode(),
                f"Content-Type: {ctype}\r\n\r\n".encode(), data, b"\r\n"]
    out.append(f"--{boundary}--\r\n".encode())
    return b"".join(out)
