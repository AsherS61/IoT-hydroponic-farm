"""Growth-stage classification from green area + temporal smoothing."""
from __future__ import annotations

from collections import defaultdict, deque

STAGES = ["empty", "seedling", "vegetative", "mature"]


def classify(area_cm2: float, thresholds: list[float]) -> str:
    t0, t1, t2 = thresholds
    if area_cm2 < t0:
        return "empty"
    if area_cm2 < t1:
        return "seedling"
    if area_cm2 < t2:
        return "vegetative"
    return "mature"


class StageSmoother:
    """A hole's stage changes only after K consecutive readings agree."""

    def __init__(self, k: int = 3):
        self.k = k
        self.history: dict[int, deque] = defaultdict(lambda: deque(maxlen=k))
        self.current: dict[int, str] = {}

    def update(self, hole: int, raw_stage: str) -> tuple[str, str | None]:
        """Returns (smoothed_stage, previous_stage_if_changed_else_None)."""
        hist = self.history[hole]
        hist.append(raw_stage)
        prev = self.current.get(hole)
        if prev is None:                       # first reading: accept immediately
            self.current[hole] = raw_stage
            return raw_stage, None
        if len(hist) == self.k and len(set(hist)) == 1 and raw_stage != prev:
            self.current[hole] = raw_stage
            return raw_stage, prev
        return prev, None
