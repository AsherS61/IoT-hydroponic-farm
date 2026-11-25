"""Green segmentation and per-hole measurements (rubric 7.1, OpenCV feature extraction)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass
class Calibration:
    px_per_cm: float
    holes: list[dict]          # [{"id": 1, "cx": .., "cy": .., "r": ..}, ...]
    image_size: tuple[int, int] | None = None   # (w, h) of the calibration frame

    @classmethod
    def load(cls, path: str | Path) -> "Calibration":
        d = json.loads(Path(path).read_text())
        return cls(d["px_per_cm"], d["holes"], tuple(d["image_size"]) if d.get("image_size") else None)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(asdict(self), indent=2))


@dataclass
class HoleMeasure:
    hole: int
    green_px: int
    roi_px: int
    area_cm2: float
    coverage: float        # green_px / roi_px
    yellow_ratio: float    # yellow / (green + yellow): stress hint

    def to_dict(self) -> dict:
        return asdict(self)


def _kernel(n: int) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))


def color_masks(img_bgr: np.ndarray, vcfg: dict) -> tuple[np.ndarray, np.ndarray]:
    """Return (green_mask, yellow_mask) as uint8 0/255 images."""
    b = int(vcfg.get("blur", 5)) | 1
    hsv = cv2.cvtColor(cv2.GaussianBlur(img_bgr, (b, b), 0), cv2.COLOR_BGR2HSV)
    masks = []
    for lo, hi in (("hsv_lower", "hsv_upper"), ("yellow_lower", "yellow_upper")):
        m = cv2.inRange(hsv, np.array(vcfg[lo], np.uint8), np.array(vcfg[hi], np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, _kernel(vcfg.get("open_kernel", 3)))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, _kernel(vcfg.get("close_kernel", 5)))
        masks.append(m)
    return masks[0], masks[1]


def circle_mask(shape: tuple[int, int], cx: int, cy: int, r: int) -> np.ndarray:
    m = np.zeros(shape[:2], np.uint8)
    cv2.circle(m, (int(cx), int(cy)), int(r), 255, -1)
    return m


def scale_calibration(cal: Calibration, img_shape) -> Calibration:
    """Rescale ROIs if the frame size differs from the calibration frame size."""
    if not cal.image_size:
        return cal
    h, w = img_shape[:2]
    cw, ch = cal.image_size
    if (w, h) == (cw, ch):
        return cal
    s = w / cw
    holes = [{**h_, "cx": h_["cx"] * s, "cy": h_["cy"] * s, "r": h_["r"] * s} for h_ in cal.holes]
    return Calibration(cal.px_per_cm * s, holes, (w, h))


def measure(img_bgr: np.ndarray, cal: Calibration, vcfg: dict) -> tuple[list[HoleMeasure], np.ndarray]:
    cal = scale_calibration(cal, img_bgr.shape)
    green, yellow = color_masks(img_bgr, vcfg)
    px_cm2 = cal.px_per_cm ** 2
    out = []
    for h in cal.holes:
        roi = circle_mask(img_bgr.shape, h["cx"], h["cy"], h["r"])
        roi_px = int(np.count_nonzero(roi))
        g = int(np.count_nonzero(green & roi))
        y = int(np.count_nonzero(yellow & roi))
        out.append(HoleMeasure(
            hole=int(h["id"]),
            green_px=g,
            roi_px=roi_px,
            area_cm2=round(g / px_cm2, 2),
            coverage=round(g / roi_px, 4) if roi_px else 0.0,
            yellow_ratio=round(y / (g + y), 4) if (g + y) else 0.0,
        ))
    return out, green


def crop_hole(img: np.ndarray, hole: dict, pad: float = 1.0) -> np.ndarray:
    r = int(hole["r"] * pad)
    cx, cy = int(hole["cx"]), int(hole["cy"])
    h, w = img.shape[:2]
    return img[max(cy - r, 0):min(cy + r, h), max(cx - r, 0):min(cx + r, w)]


def overlay_mask(img: np.ndarray, mask: np.ndarray, color=(255, 0, 255), alpha=0.4) -> np.ndarray:
    out = img.copy()
    layer = np.zeros_like(img)
    layer[mask > 0] = color
    sel = mask > 0
    out[sel] = cv2.addWeighted(img, 1 - alpha, layer, alpha, 0)[sel]
    return out


STAGE_COLORS = {  # BGR
    "empty": (160, 160, 160),
    "seedling": (0, 200, 255),
    "vegetative": (0, 200, 0),
    "mature": (255, 80, 0),
}


def annotate(img: np.ndarray, mask: np.ndarray, cal: Calibration,
             measures: list[HoleMeasure], stages: dict[int, str]) -> np.ndarray:
    cal = scale_calibration(cal, img.shape)
    out = img.copy()
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(out, contours, -1, (255, 0, 255), 1, cv2.LINE_AA)
    by_id = {m.hole: m for m in measures}
    font, fs = cv2.FONT_HERSHEY_SIMPLEX, 0.45
    for h in cal.holes:
        hid = int(h["id"])
        stage = stages.get(hid, "?")
        color = STAGE_COLORS.get(stage, (255, 255, 255))
        cx, cy, r = int(h["cx"]), int(h["cy"]), int(h["r"])
        cv2.circle(out, (cx, cy), r, color, 2)
        m = by_id.get(hid)
        label = f"#{hid} {stage} {m.area_cm2:.0f}cm2" if m else f"#{hid}"
        (tw, th), base = cv2.getTextSize(label, font, fs, 1)
        x, y = max(cx - tw // 2, 0), max(cy - r - 6, th + 4)
        cv2.rectangle(out, (x - 3, y - th - 4), (x + tw + 3, y + base), color, -1)
        cv2.putText(out, label, (x, y), font, fs, (255, 255, 255), 1, cv2.LINE_AA)
    return out


def decode_jpeg(payload: bytes) -> np.ndarray | None:
    return cv2.imdecode(np.frombuffer(payload, np.uint8), cv2.IMREAD_COLOR)
