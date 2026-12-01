"""Growth-stage classification from green area + temporal smoothing."""
from __future__ import annotations

from collections import defaultdict, deque

STAGES = ["empty", "growing", "ready"]       # ready = ready to harvest
READY = STAGES[-1]
# Old 4-stage labels (labels.csv written before the switch) map onto the new stages
LEGACY = {"seedling": "growing", "vegetative": "growing", "mature": "ready"}


def classify(area_cm2: float, thresholds: list[float]) -> str:
    """thresholds = [t_empty, t_ready] in cm2: < t_empty empty, < t_ready growing, else ready."""
    if len(thresholds) != len(STAGES) - 1:
        raise ValueError(f"stage.thresholds_cm2 needs {len(STAGES) - 1} values for {STAGES}, got {thresholds} "
                         "(an old 3-value entry in config/tuned.yaml? rerun tools.fit_thresholds)")
    for stage, t in zip(STAGES, thresholds):
        if area_cm2 < t:
            return stage
    return READY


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
