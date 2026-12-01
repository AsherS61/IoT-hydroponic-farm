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
    # frame="lid": holes are in the straightened lid image (image_size = lid_cm * px_per_cm),
    # and every camera frame is first cropped to the lid (LidView). frame="camera": holes are in
    # camera pixels (tools/calibrate.py, predict --grid).
    frame: str = "camera"
    lid_cm: tuple[float, float] | None = None              # (long, short) side of the lid
    lid_corners: list[list[float]] | None = None           # fallback TL,TR,BR,BL in a reference frame
    lid_corners_size: tuple[int, int] | None = None        # (w, h) of that reference frame

    @classmethod
    def load(cls, path: str | Path) -> "Calibration":
        d = json.loads(Path(path).read_text())
        t = lambda k: tuple(d[k]) if d.get(k) else None
        return cls(d["px_per_cm"], d["holes"], t("image_size"), d.get("frame", "camera"),
                   t("lid_cm"), d.get("lid_corners"), t("lid_corners_size"))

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


def roi_masks(shape, cal: Calibration, vcfg: dict) -> list[np.ndarray]:
    """One uint8 0/255 mask per hole (same order as cal.holes).

    vision.roi = "cell"  : every pixel belongs to its NEAREST hole, up to vision.cell_max_cm away,
                           so a big plant is measured over its whole canopy and never counted twice.
    vision.roi = "circle": the circle of radius r around each hole (caps area at pi*r^2)."""
    if vcfg.get("roi", "circle") != "cell":
        return [circle_mask(shape, h["cx"], h["cy"], h["r"]) for h in cal.holes]
    hh, ww = shape[:2]
    yy, xx = np.mgrid[0:hh, 0:ww]
    d2 = np.stack([(xx - h["cx"]) ** 2 + (yy - h["cy"]) ** 2 for h in cal.holes]).astype(np.float32)
    nearest = d2.argmin(0)
    within = d2.min(0) <= (vcfg.get("cell_max_cm", 15) * cal.px_per_cm) ** 2
    return [((nearest == k) & within).astype(np.uint8) * 255 for k in range(len(cal.holes))]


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


# ---------------------------------------------------------------------------------------------
# Lid detection: find the white foam lid in the camera frame, then crop + straighten it so the
# hole ROIs (in lid coordinates) do not depend on where the camera is pointed.
# ---------------------------------------------------------------------------------------------
def find_lid(img_bgr: np.ndarray, vcfg: dict) -> np.ndarray | None:
    """Corners TL, TR, BR, BL (float32, frame pixels) of the lid, or None.

    Lid edges are straight lines with the bright lid on one side and darker background on the
    other; plants (green) sit on the lid and are ignored. Hough segments are sorted into the
    four sides by orientation and which side is brighter, the strongest group per side is
    fitted with a line, and adjacent lines are intersected. Assumes the camera looks roughly
    straight down with the lid within lid.max_tilt_deg of the frame axes."""
    lcfg = vcfg.get("lid", {})
    max_tilt, offset = lcfg.get("max_tilt_deg", 15), lcfg.get("edge_offset_px", 6)
    min_contrast = lcfg.get("min_contrast", 25)
    h, w = img_bgr.shape[:2]
    blur = cv2.GaussianBlur(img_bgr, (5, 5), 0)
    hsv = cv2.cvtColor(blur, cv2.COLOR_BGR2HSV)
    V = hsv[..., 2].astype(np.float32)
    green = cv2.inRange(hsv, np.array(vcfg["hsv_lower"], np.uint8), np.array(vcfg["hsv_upper"], np.uint8)) > 0
    edges = cv2.Canny(cv2.cvtColor(blur, cv2.COLOR_BGR2GRAY), 25, 80)
    segs = cv2.HoughLinesP(edges, 1, np.pi / 360, 40, minLineLength=int(0.07 * w), maxLineGap=20)
    if segs is None:
        return None

    cands: dict[str, list] = {"top": [], "bottom": [], "left": [], "right": []}
    for x1, y1, x2, y2 in segs.reshape(-1, 4).tolist():
        length = float(np.hypot(x2 - x1, y2 - y1))
        ang = np.degrees(np.arctan2(y2 - y1, x2 - x1)) % 180
        horiz, vert = ang < max_tilt or ang > 180 - max_tilt, abs(ang - 90) < max_tilt
        if not (horiz or vert):
            continue
        # Sample both sides; "a" = below (horizontal) / right (vertical) of the segment
        n = max(int(length // 4), 8)
        xs, ys = np.linspace(x1, x2, n), np.linspace(y1, y2, n)
        dx, dy = (0, offset) if horiz else (offset, 0)
        ax, ay = np.clip(np.rint(xs + dx), 0, w - 1).astype(int), np.clip(np.rint(ys + dy), 0, h - 1).astype(int)
        bx, by = np.clip(np.rint(xs - dx), 0, w - 1).astype(int), np.clip(np.rint(ys - dy), 0, h - 1).astype(int)
        ok = ~(green[ay, ax] | green[by, bx])               # samples touching plants say nothing
        if ok.mean() < 0.5:
            continue
        d = float(np.mean(V[ay, ax][ok] - V[by, bx][ok]))   # the lid is the brighter side
        if abs(d) < min_contrast:
            continue
        pos = (y1 + y2) / 2 if horiz else (x1 + x2) / 2
        side = ("top" if d > 0 else "bottom") if horiz else ("left" if d > 0 else "right")
        cands[side].append((pos, length * min(abs(d), 120) / 120, (x1, y1, x2, y2)))

    lines = {}
    for side, cs in cands.items():
        if not cs:
            return None
        cs.sort()                                           # group segments within 12 px of each other
        groups, cur = [], [cs[0]]
        for c in cs[1:]:
            if c[0] - cur[-1][0] <= 12:
                cur.append(c)
            else:
                groups.append(cur)
                cur = [c]
        groups.append(cur)
        best = max(groups, key=lambda g: sum(c[1] for c in g))
        pts = np.array([p for c in best for p in ((c[2][0], c[2][1]), (c[2][2], c[2][3]))], np.float32)
        lines[side] = cv2.fitLine(pts, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()

    def meet(a, b):
        (vx1, vy1, x1, y1), (vx2, vy2, x2, y2) = a, b
        t = np.linalg.solve(np.array([[vx1, -vx2], [vy1, -vy2]]), [x2 - x1, y2 - y1])
        return x1 + vx1 * t[0], y1 + vy1 * t[0]

    try:
        quad = np.array([meet(lines["top"], lines["left"]), meet(lines["top"], lines["right"]),
                         meet(lines["bottom"], lines["right"]), meet(lines["bottom"], lines["left"])], np.float32)
    except np.linalg.LinAlgError:
        return None
    return quad if _plausible(quad, (w, h), lcfg) else None


def _plausible(quad: np.ndarray, size: tuple[int, int], lcfg: dict) -> bool:
    w, h = size
    if not cv2.isContourConvex(quad.reshape(-1, 1, 2)):
        return False
    margin = 0.1
    if (quad[:, 0] < -margin * w).any() or (quad[:, 0] > (1 + margin) * w).any() \
            or (quad[:, 1] < -margin * h).any() or (quad[:, 1] > (1 + margin) * h).any():
        return False
    if cv2.contourArea(quad) < lcfg.get("min_area_frac", 0.2) * w * h:
        return False
    top, left = np.linalg.norm(quad[1] - quad[0]), np.linalg.norm(quad[3] - quad[0])
    long_, short = max(top, left), min(top, left)
    want = lcfg.get("aspect", 54 / 39)
    return abs(long_ / short - want) / want <= lcfg.get("aspect_tol", 0.25)


def warp_lid(img_bgr: np.ndarray, quad: np.ndarray, out_size: tuple[int, int], rotate_180: bool = False) -> np.ndarray:
    """Crop + straighten the lid to out_size (w, h), long side horizontal."""
    q = np.asarray(quad, np.float32)
    if np.linalg.norm(q[1] - q[0]) < np.linalg.norm(q[3] - q[0]):
        q = q[[3, 0, 1, 2]]                                 # lid is portrait in the frame: turn it
    if rotate_180:
        q = q[[2, 3, 0, 1]]
    w, h = int(out_size[0]), int(out_size[1])
    dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], np.float32)
    return cv2.warpPerspective(img_bgr, cv2.getPerspectiveTransform(q, dst), (w, h))


class LidView:
    """Per-camera state: detects the lid each frame, remembers the last good corners (the camera
    is fixed, so they rarely change), and falls back to cal.lid_corners. `source` says which
    corners the last frame used: detected | last | calibrated | frame (camera-frame ROIs)."""

    def __init__(self, cal: Calibration, vcfg: dict):
        self.cal = cal
        lcfg = dict(vcfg.get("lid", {}))
        if cal.lid_cm:                                      # plausibility check uses the real lid shape
            lcfg.setdefault("aspect", max(cal.lid_cm) / min(cal.lid_cm))
        self.vcfg = {**vcfg, "lid": lcfg}
        self.rotate_180 = lcfg.get("rotate_180", False)
        self.last: np.ndarray | None = None                 # corners as fractions of the frame size
        self.source: str | None = None
        self.quad: np.ndarray | None = None                 # corners used for the last frame (pixels)

    def __call__(self, img_bgr: np.ndarray) -> np.ndarray | None:
        if self.cal.frame != "lid":
            self.source, self.quad = "frame", None
            return img_bgr
        h, w = img_bgr.shape[:2]
        quad = find_lid(img_bgr, self.vcfg)
        if quad is not None:
            self.last, self.source = quad / [w, h], "detected"
        elif self.last is not None:
            quad, self.source = self.last * [w, h], "last"
        elif self.cal.lid_corners and self.cal.lid_corners_size:
            cw, ch = self.cal.lid_corners_size
            quad, self.source = np.array(self.cal.lid_corners, np.float32) * [w / cw, h / ch], "calibrated"
        else:
            self.source, self.quad = None, None
            return None
        self.quad = np.asarray(quad, np.float32)
        return warp_lid(img_bgr, self.quad, self.cal.image_size, self.rotate_180)


def lid_view(img_bgr: np.ndarray, cal: Calibration, vcfg: dict) -> np.ndarray | None:
    """One-off LidView for tools: the image the ROIs apply to (cropped lid, or the frame itself)."""
    return LidView(cal, vcfg)(img_bgr)


def attached(plant: np.ndarray, cx: float, cy: float, radius_px: float, bridge_px: int = 0) -> np.ndarray:
    """Keep only the connected pieces of `plant` (uint8 0/255) that reach within radius_px of the
    hole centre. A plant always covers its own hole; leaves of a neighbour that only spill into
    this hole's ROI do not, so an empty hole next to a big plant stays empty. Pieces closer than
    bridge_px to each other count as connected (loose lettuce leaves)."""
    if not plant.any():
        return plant
    link = cv2.dilate(plant, _kernel(2 * bridge_px + 1)) if bridge_px > 0 else plant
    n, labels = cv2.connectedComponents(link, connectivity=8)
    core = circle_mask(plant.shape, cx, cy, radius_px) > 0
    keep = np.unique(labels[core & (link > 0)])
    keep = keep[keep > 0]
    return np.where(np.isin(labels, keep), plant, 0).astype(np.uint8)


def measure(img_bgr: np.ndarray, cal: Calibration, vcfg: dict) -> tuple[list[HoleMeasure], np.ndarray]:
    """Per-hole green area. Returns (measures, mask of the green that was counted)."""
    cal = scale_calibration(cal, img_bgr.shape)
    green, yellow = color_masks(img_bgr, vcfg)
    px_cm2 = cal.px_per_cm ** 2
    core_cm = vcfg.get("core_cm", 4)             # 0 = count all green in the ROI
    counted = np.zeros_like(green)
    out = []
    for h, roi in zip(cal.holes, roi_masks(img_bgr.shape, cal, vcfg)):
        plant = (green | yellow) & roi
        if core_cm:
            plant = attached(plant, h["cx"], h["cy"], core_cm * cal.px_per_cm,
                             int(vcfg.get("bridge_cm", 1.5) * cal.px_per_cm / 2))
        counted |= green & plant
        roi_px = int(np.count_nonzero(roi))
        g = int(np.count_nonzero(green & plant))
        y = int(np.count_nonzero(yellow & plant))
        out.append(HoleMeasure(
            hole=int(h["id"]),
            green_px=g,
            roi_px=roi_px,
            area_cm2=round(g / px_cm2, 2),
            coverage=round(g / roi_px, 4) if roi_px else 0.0,
            yellow_ratio=round(y / (g + y), 4) if (g + y) else 0.0,
        ))
    return out, counted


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
    "growing": (0, 170, 0),
    "ready": (0, 140, 255),                                 # orange: harvest
}


def annotate(img: np.ndarray, mask: np.ndarray, cal: Calibration,
             measures: list[HoleMeasure], stages: dict[int, str], vcfg: dict | None = None) -> np.ndarray:
    cal = scale_calibration(cal, img.shape)
    out = img.copy()
    cells = roi_masks(img.shape, cal, vcfg) if vcfg and vcfg.get("roi") == "cell" else None
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(out, contours, -1, (255, 0, 255), 1, cv2.LINE_AA)
    by_id = {m.hole: m for m in measures}
    font, fs = cv2.FONT_HERSHEY_SIMPLEX, 0.45
    for h in cal.holes:
        hid = int(h["id"])
        stage = stages.get(hid, "?")
        color = STAGE_COLORS.get(stage, (255, 255, 255))
        cx, cy, r = int(h["cx"]), int(h["cy"]), int(h["r"])
        if cells is not None:                               # outline the hole's cell
            k = cal.holes.index(h)
            cs, _ = cv2.findContours(cells[k], cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(out, cs, -1, color, 2, cv2.LINE_AA)
            r = 18                                          # label just above the hole centre
        else:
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
