"""Config loading: config.yaml deep-merged with tuned.yaml (written by tools)."""
from __future__ import annotations

import copy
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


def load(path: str | Path | None = None) -> dict:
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
