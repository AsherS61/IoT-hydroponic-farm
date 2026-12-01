"""Gemini caption for camera frames (config `ai`).

Each frame the pipeline processed is sent to Gemini (free API key from https://aistudio.google.com/apikey)
with the measured stages; the short caption it returns goes to
  - data/caption.json      shown under the image in the Grafana camera panel (docker/nginx/view.html)
  - logs/ai.jsonl + MQTT   topics.ai (terrarium/camera/ai)

Runs in a background thread: a slow or failing API never delays the pipeline. If a new frame
arrives while one is still being captioned, only the newest one is kept.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import queue
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config as C

log = logging.getLogger("terrarium.caption")
BKK = timezone(timedelta(hours=7))
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

PROMPT = (
    "This photo is from a camera above a small hydroponic farm: a white lid with planting holes "
    "(lettuce). Our vision system measured each hole: {holes}. "
    "Write ONE short caption (at most 25 words) for a farm dashboard: how the plants look "
    "(size, colour, health) and anything that needs attention. Plain text, no markdown."
)


class Captioner:
    @staticmethod
    def from_config(cfg: dict, emitter) -> "Captioner | None":
        a = cfg.get("ai") or {}
        if not a.get("enabled") or a.get("provider") != "gemini":
            return None
        key_env = a.get("api_key_env", "GEMINI_API_KEY")
        key = os.environ.get(key_env)
        if not key:
            log.warning("ai.enabled but %s is not set - no Gemini captions", key_env)
            return None
        return Captioner(cfg, emitter, key)

    def __init__(self, cfg: dict, emitter, key: str):
        a = cfg["ai"]
        self.key = key
        self.model = a.get("model") or "gemini-flash-lite-latest"
        self.timeout = a.get("timeout_s", 30)
        self.interval = a.get("interval_s", 60)
        self.prompt = a.get("prompt") or PROMPT
        self.out = C.path(cfg, "caption") if "caption" in cfg["paths"] else C.ROOT / "data/caption.json"
        self.emitter = emitter
        self._last = 0.0
        self._q: queue.Queue = queue.Queue(maxsize=1)
        threading.Thread(target=self._loop, name="caption", daemon=True).start()
        log.info("Gemini captions on (%s, at most every %s s)", self.model, self.interval)

    def submit(self, frame_id: str, jpeg: bytes, stages: dict[int, str], measures=()) -> None:
        """Queue one frame (never blocks). Skipped if the last caption was < interval_s ago."""
        now = time.monotonic()
        if now - self._last < self.interval:
            return
        self._last = now
        areas = {m.hole: m.area_cm2 for m in measures}
        holes = ", ".join(f"hole {h}: {s}" + (f" ({areas[h]:.0f} cm2)" if h in areas else "")
                          for h, s in sorted(stages.items())) or "no data"
        job = (frame_id, jpeg, holes)
        try:
            self._q.put_nowait(job)
        except queue.Full:                      # still busy: replace the waiting frame with this one
            try:
                self._q.get_nowait()
            except queue.Empty:
                pass
            self._q.put_nowait(job)

    def _loop(self) -> None:
        while True:
            frame_id, jpeg, holes = self._q.get()
            t0 = time.perf_counter()
            try:
                text = self._ask(jpeg, holes)
            except Exception as e:                # network, quota (HTTP 429), bad key ...
                log.warning("Gemini caption for %s failed: %s", frame_id, e)
                continue
            ms = round((time.perf_counter() - t0) * 1000)
            item = {"frame_id": frame_id, "time": datetime.now(BKK).isoformat(timespec="seconds"),
                    "caption": text, "model": self.model}
            tmp = self.out.with_suffix(".tmp")
            tmp.write_text(json.dumps(item, ensure_ascii=False))
            os.replace(tmp, self.out)             # atomic: the dashboard never reads half a file
            self.emitter.emit("ai", {**item, "latency_ms": ms})
            log.info("%s caption (%d ms): %s", frame_id, ms, text)

    def _ask(self, jpeg: bytes, holes: str) -> str:
        body = {"contents": [{"parts": [
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpeg).decode()}},
            {"text": self.prompt.format(holes=holes)},
        ]}], "generationConfig": {"temperature": 0.4}}
        req = urllib.request.Request(API.format(model=self.model), data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "x-goog-api-key": self.key})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:       # show Google's reason (quota, bad key, unknown model)
            raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from None
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        text = " ".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        if not text:
            raise RuntimeError(f"empty answer: {json.dumps(data)[:300]}")
        return " ".join(text.split())[:300]
