"""Labelled-data helpers shared by label.py, fit_thresholds.py and evaluate.py."""
from __future__ import annotations

import csv
import json
import random
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import cv2

from .stage import LEGACY, STAGES
from .vision import Calibration, measure

LABEL_FIELDS = ["image", "hole", "plant_id", "variety", "label", "area_cm2", "coverage"]


def frame_time(stem: str) -> datetime | None:
    """frame_id / file stem is YYYYmmddTHHMMSS (optionally with a suffix)."""
    try:
        return datetime.strptime(stem[:15], "%Y%m%dT%H%M%S")
    except ValueError:
        return None


class Sessions:
    """data/sessions.csv: session_id,start,end,hole,plant_id,variety  (start/end ISO local time)."""

    def __init__(self, path: Path):
        self.rows = []
        if path.exists():
            with open(path) as f:
                for r in csv.DictReader(f):
                    r["start"] = datetime.fromisoformat(r["start"])
                    r["end"] = datetime.fromisoformat(r["end"])
                    r["hole"] = int(r["hole"])
                    self.rows.append(r)

    def lookup(self, stem: str, hole: int) -> tuple[str, str]:
        t = frame_time(stem)
        if t is None:
            return "", ""
        for r in self.rows:
            if r["hole"] == hole and r["start"] <= t <= r["end"]:
                return r["plant_id"], r.get("variety", "")
        return "", ""


def read_labels(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path) as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["hole"] = int(r["hole"])
        r["area_cm2"] = float(r["area_cm2"] or 0)
        r["coverage"] = float(r["coverage"] or 0)
        r["label"] = LEGACY.get(r["label"], r["label"])
    return rows


def append_label(path: Path, row: dict) -> None:
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, LABEL_FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in LABEL_FIELDS})


def recompute(rows: list[dict], raw_dir: Path, cal: Calibration, vcfg: dict) -> list[dict]:
    """Re-measure area with the *current* HSV/calibration so features match the live pipeline."""
    by_image = defaultdict(list)
    for r in rows:
        by_image[r["image"]].append(r)
    for name, rs in by_image.items():
        img = cv2.imread(str(raw_dir / name))
        if img is None:
            continue                      # keep the stored values
        img = lid_view(img, cal, vcfg)
        if img is None:
            continue                      # lid not found: keep the stored values
        ms = {m.hole: m for m in measure(img, cal, vcfg)[0]}
        for r in rs:
            if r["hole"] in ms:
                r["area_cm2"] = ms[r["hole"]].area_cm2
                r["coverage"] = ms[r["hole"]].coverage
    return rows


def group_of(r: dict) -> str:
    """Split unit. Each physical plant is one group; empty holes are grouped per hole."""
    return r["plant_id"] or f"empty_h{r['hole']}"


def make_split(rows: list[dict], test_frac: float = 0.4, seed: int = 0) -> dict:
    """Group split by plant_id (no leakage between near-identical frames), stratified by
    each group's majority label so every class appears in both halves when possible."""
    labels_by_group = defaultdict(list)
    for r in rows:
        labels_by_group[group_of(r)].append(r["label"])
    by_class = defaultdict(list)
    for g, ls in labels_by_group.items():
        by_class[Counter(ls).most_common(1)[0][0]].append(g)
    rng = random.Random(seed)
    test = []
    for cls in STAGES:
        gs = sorted(by_class.get(cls, []))
        rng.shuffle(gs)
        n_test = round(len(gs) * test_frac)
        if len(gs) >= 2:
            n_test = min(max(n_test, 1), len(gs) - 1)
        test += gs[:n_test]
    fit = sorted(set(labels_by_group) - set(test))
    return {"seed": seed, "test_frac": test_frac, "fit": fit, "test": sorted(test)}


def save_split(path: Path, split: dict) -> None:
    path.write_text(json.dumps(split, indent=2))


def load_split(path: Path) -> dict:
    return json.loads(path.read_text())
