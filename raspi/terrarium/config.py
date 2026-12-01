"""Config loading: config.yaml deep-merged with tuned.yaml (written by tools)."""
from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent          # raspi/
CONFIG_DIR = ROOT / "config"
TUNED_PATH = CONFIG_DIR / "tuned.yaml"


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_env(path: Path = ROOT / "docker" / ".env") -> None:
    """Secrets from docker/.env (FARM_DB_PASSWORD, GEMINI_API_KEY, ...) so they live in one file.
    Variables already set in the environment (e.g. /etc/terrarium.env via systemd) win."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.removeprefix("export ").split("=", 1)
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
            val = val[1:-1]
        os.environ.setdefault(key.strip(), val)


def load(path: str | Path | None = None) -> dict:
    load_env()
    path = Path(path) if path else CONFIG_DIR / "config.yaml"
    cfg = yaml.safe_load(path.read_text())
    if TUNED_PATH.exists():
        cfg = _merge(cfg, yaml.safe_load(TUNED_PATH.read_text()) or {})
    return cfg


def path(cfg: dict, key: str) -> Path:
    """Resolve a cfg['paths'] entry relative to raspi/."""
    p = Path(cfg["paths"][key])
    return p if p.is_absolute() else ROOT / p


def save_tuned(section: str, values: dict) -> None:
    """Update one section of tuned.yaml (keeps the other sections)."""
    tuned = yaml.safe_load(TUNED_PATH.read_text()) if TUNED_PATH.exists() else {}
    tuned = tuned or {}
    tuned[section] = {**tuned.get(section, {}), **values}
    TUNED_PATH.write_text(yaml.safe_dump(tuned, sort_keys=False))
