# Smart Terrarium — Camera & AI Image Pipeline Plan

> Context file for Claude Code. Covers rubric items **6–9** (camera, image processing, AI service, output → behaviour, evaluation) of the course project *2110575 IoT Systems and Digital Solutions 2026/1*.
> Items 1–5 (sensors) and 10–13 (MQTT, server, time-series DB, dashboard) are **out of scope for now**, but this code must be easy to plug into them later (see §9).
>
> **Hard deadline:** slides + video submitted by **Dec 2, 2026, 9:00 a.m. (Asia/Bangkok)**. Today is Nov 25, 2026. Prefer simple and working over clever.

---

## 1. Project context

- **Setup:** one white foam box, **39 × 54 × 20 cm**, about 24 L of nutrient water inside (hydroponic, Kratky/top-up style). The lid has **8 planting holes** with net cups and sponges.
- **Crops:** lettuce, 3 varieties: **Green Oak, Cos (Romaine), Butterhead**. Nutrients: AB fertiliser.
- **Water:** a pump tops up the water when the level drops (handled by the sensor part, not this plan).
- **Camera:** **ESP32-CAM with OV2640** (assumed AI-Thinker board; confirm), mounted on an arm at the side of the box, looking **straight down** at the lid and centred over it.
- **Gateway / processing:** **Raspberry Pi** (model TBD) on the same WiFi network.
- **Time available:** about 1 week. There is **no time to grow plants through a full cycle** (lettuce takes 30–45 days).

## 2. Key design decision: classify growth stage by plant size (OpenCV), not a trained CNN

**Why:**
- With about 1 week there's no time to collect a real growth-cycle dataset, and online images don't match the camera's look.
- The camera is fixed, top-down, over **white foam**, so green leaves segment very cleanly with HSV thresholding.
- Pixels per cm is constant (fixed camera), so green area converts to real **cm²**.
- It's explainable, needs no training data, and runs fast on the Pi.
- It satisfies rubric 7.1 ("image feature extraction … using OpenCV").

**Stages (per planting hole):**

| Stage | Meaning |
|---|---|
| `empty` | No plant / no green detected |
| `seedling` | Small green area |
| `vegetative` | Medium area, actively growing |
| `mature` | Large area, filling its region → harvest ready |

Stage thresholds (in cm² and/or coverage ratio) are **learned from labelled images** (see §6). They are not guessed.

`bolting` is **not** detectable from size alone. Leave it to the AI service (§5) as a text observation.

## 3. Architecture (camera part only)

All image processing and AI run on the **Raspberry Pi**. The ESP32-CAM only captures and sends images. Transport is **MQTT** (Mosquitto broker on the Pi).

```
ESP32-CAM (OV2640)                         Raspberry Pi
  subscribes terrarium/camera/cmd   ◄──────  publishes {"cmd":"capture","frame_id":...}
  captures JPEG                               (every N minutes, from config)
  publishes raw JPEG bytes ────────────────► terrarium/camera/image
  publishes metadata JSON  ────────────────► terrarium/camera/meta
  publishes online/offline ────────────────► terrarium/camera/status (LWT)
        │
        ▼
Raspberry Pi — Python pipeline (paho-mqtt subscriber)
  1. receive image        → save raw/ (timestamped, frame_id)
  2. crop 8 hole ROIs     (from config/rois.json)
  3. HSV green mask + morphology
  4. green area px → cm²  (from calibration px_per_cm)
  5. stage = thresholds(area_cm2, coverage)
  6. temporal smoothing   (median of last K readings per hole)
  7. detect stage changes → events
  8. AI service (daily + on stage change) → health caption JSON
  9. outputs: log (JSONL/CSV now), alert, annotated image
        │
        ▼  (later) MQTT: terrarium/camera/growth, terrarium/alerts → InfluxDB → Grafana
```

### MQTT topics (camera part)

| Topic | Direction | Payload | Purpose |
|---|---|---|---|
| `terrarium/camera/cmd` | Pi → ESP32 | JSON `{"cmd":"capture","frame_id":"20261126T101500","flash":false}` | Pi controls when to capture, so timing lives in one place |
| `terrarium/camera/image` | ESP32 → Pi | **raw JPEG bytes** (no base64, which adds ~33%) | The image itself |
| `terrarium/camera/meta` | ESP32 → Pi | JSON `{"frame_id", "bytes", "capture_ms", "framesize", "rssi"}` | Matches the image to its request; timing for the FPS breakdown |
| `terrarium/camera/status` | ESP32 → Pi | `online` / `offline` (retained, offline set as Last Will) | Detects that the camera dropped off WiFi |

- Order: the ESP32 publishes `meta` first, then `image`. The Pi pairs them by arrival order or `frame_id` and discards an image with no matching meta after a timeout.
- QoS 0 is fine (PubSubClient only publishes QoS 0). The Pi re-requests a frame if nothing arrives within ~10 s.
- Optional `"cmd":"burst","n":N` for FPS testing (capture and publish N frames back-to-back).

### ESP32-CAM firmware
- Arduino IDE, ESP32 board package, `esp_camera` + **PubSubClient** (or `espMqttClient`).
- **Large-message gotcha:** PubSubClient's default buffer is 256 bytes and a JPEG is roughly 20–80 KB. Use **streaming publish**: `beginPublish(topic, len, false)` → `write(fb->buf, fb->len)` (in chunks if needed) → `endPublish()`. This avoids allocating a second full-size buffer. (The alternative, `setBufferSize(100000)`, wastes heap.)
- Use PSRAM for the frame buffer (`fb_location = CAMERA_FB_IN_PSRAM`, `fb_count = 1`). Return the frame buffer (`esp_camera_fb_return`) right after publishing.
- Increase the MQTT keepalive and socket timeout so a big publish doesn't drop the connection. Reconnect automatically on WiFi/MQTT loss.
- Frame size: **SVGA (800×600)** or **XGA (1024×768)** JPEG at quality ~12, which is enough for 8 crops. Fix the settings: disable auto white balance drift if possible; keep exposure consistent.
- **Flash LED (GPIO4) off** by default, because it causes glare on wet leaves. Turn it on only when the `cmd` asks for it (night captures), and echo that in `meta`.
- Broker address, WiFi and topic names go in a `config.h` (not committed if it has passwords).

### Raspberry Pi
- **Mosquitto** broker installed on the Pi (this same broker is reused later for the sensor topics in item 10). Bind it to the LAN; add a username/password.
- Python 3.11+. Libraries: `paho-mqtt` (v2 API), `opencv-python-headless`, `numpy`, `pyyaml`, `scikit-learn` (metrics), `matplotlib`, plus the AI provider SDK.
- Decode with `cv2.imdecode(np.frombuffer(payload, np.uint8), cv2.IMREAD_COLOR)`.
- In the MQTT callback, only put the image on a `queue.Queue`; process it in a worker thread so the network loop never blocks.
- Runs as a `systemd` service. The capture interval is in config (default 15 min; 1 min during data collection).

## 4. Image processing details

### 4.1 One-time calibration (`tools/calibrate.py`)
- Capture a frame with a **ruler or 10 cm reference square** lying on the lid → compute `px_per_cm`.
- Click the **8 hole centres** → save `config/rois.json` with `{id, cx, cy, radius_px}`.
  - Default ROI radius is about half the distance between neighbouring holes, so ROIs don't overlap.
- Re-run calibration if the camera is moved.

### 4.2 Green segmentation (`terrarium/vision.py`)
- Gaussian blur (5×5) → BGR→HSV.
- Starting range (OpenCV H is 0–179): **H 30–90, S ≥ 40, V ≥ 40**. Butterhead is pale green, so the S lower bound may need lowering. Tune with the tool below.
- Morphology: open (3×3) to remove specks, then close (5×5) to fill gaps between leaves.
- Mask each ROI with a circular mask, then compute:
  - `green_px`, `area_cm2 = green_px / px_per_cm²`
  - `coverage = green_px / roi_px` (0–1)
  - optional: `yellow_ratio` (H about 15–30) as a stress hint for the AI and for failure analysis
- **Tuning tool** (`tools/tune_hsv.py`): run on a laptop with OpenCV trackbars over saved images; write the chosen values to `config/config.yaml`.

### 4.3 Stage classification (`terrarium/stage.py`)
- Rule: `empty` if `area_cm2 < t0`, `seedling` if `< t1`, `vegetative` if `< t2`, else `mature`.
- `t0..t2` are loaded from config, produced by `tools/fit_thresholds.py` (§6.3).
- **Smoothing:** a stage only changes after K consecutive readings (default K=3) agree, which stops flicker from lighting changes.

### 4.4 Annotated output
- Draw the ROI circles, the green mask overlay, and per-hole labels (`#3 vegetative 84 cm²`) → save to `annotated/`. Used in the dashboard, slides and video.

## 5. AI service (rubric 7.2)

- **When:** once per day, plus whenever any hole changes stage, plus on demand (CLI flag).
- **Input:** the annotated full-box image (hole numbers visible) and the per-hole measurements as text.
- **Prompt:** ask for **strict JSON**, one entry per hole:
  ```json
  {"hole": 3, "health": "healthy|stressed|unknown",
   "issues": ["yellowing lower leaves"], "bolting": false,
   "caption": "Green Oak, healthy rosette, ~vegetative"}
  ```
  plus an overall one-sentence summary for the whole box.
- **Provider:** keep it behind a small interface (`terrarium/ai_service.py` → `analyze(image, measurements) -> dict`) so Gemini, Claude or another vision API can be swapped. Provider and model are set in config; the **API key comes from an env var**, never committed.
- **Safety:** timeout and retry once. On failure, log the error and continue; the pipeline must never block on the AI.
- **Cost control:** resize the image to about 1024 px on the long side before sending.

## 6. Data collection & labelling (must fit in about 1 week)

### 6.1 Getting real images fast
1. **Day 1:** sow seeds in the kit's seed tray. Lettuce usually sprouts in 2–5 days, which gives real `seedling` samples.
2. **Day 1–2:** buy hydroponic lettuce **with roots** from the market in **several sizes** (small, medium, large heads) for `vegetative` and `mature` samples.
3. Place the plants in different holes, **move them around between sessions**, and leave some holes empty (`empty` class).
4. Capture at **different times of day** (morning, noon, evening; with and without the flash at night) for lighting variety.
5. Capture interval during collection: 1–5 min. Each frame gives 8 crops.

Give every physical plant an ID (e.g. `P01`…) and log which hole it sits in for each session (`data/sessions.csv`: `session_id, start, end, hole, plant_id, variety`). This is needed for a leak-free split.

### 6.2 Labelling tool (`tools/label.py`)
- Shows each hole crop. Keys `0` empty, `1` seedling, `2` vegetative, `3` mature, `s` skip, `b` back.
- Writes `data/labels.csv`: `image, hole, plant_id, label, area_cm2, coverage`.
- Label a few hundred crops in total, with all 4 classes represented.

### 6.3 Threshold fitting (`tools/fit_thresholds.py`)
- **Split by `plant_id`**, never randomly. Neighbouring frames are near-identical, so a random split would leak. Roughly 60% of plants for fitting, 40% for testing.
- On the fit split: search for `t0 < t1 < t2` that maximise accuracy (a simple 1-D grid search). Write the result to config.
- Report the result on the **test split only** (§7).

## 7. Evaluation (rubric 9)

### 7.1 Quantitative (`tools/evaluate.py`) → `reports/`
- **Accuracy** on the test split, **per-class precision/recall/F1**, a **confusion matrix** (PNG), and **within-one-stage accuracy** (most errors are expected between neighbouring stages).
- **Area check:** for about 5 plants, measure the canopy diameter with a ruler, compare it with the camera estimate, and report the mean absolute error.
- **FPS / latency:** over ≥100 runs, report mean and p95 for:
  - capture on the ESP32 (`capture_ms` from `meta`)
  - transfer over MQTT (Pi sends `cmd` → Pi receives image, minus `capture_ms`)
  - processing (segmentation + classification for 8 holes)
  - end-to-end
  - → FPS = 1 / end-to-end time. Also report processing-only FPS.
  - Note the AI service latency separately; it isn't part of the real-time loop.
  - Use the `burst` command to measure maximum camera→Pi throughput (images per second and KB per image) at each frame size.
- Record the hardware (Pi model, ESP32 board, frame size).

### 7.2 Qualitative (`tools/gallery.py`) → `reports/gallery/`
- Auto-generate grids of **correct** and **incorrect** crops with the mask overlay, predicted and true label, and area.
- Tag failures by cause (fill in after review). Expected ones:
  - **Cos** grows upright, so it looks smaller from above → under-staged
  - big plants **spilling into a neighbouring ROI**
  - **yellow/brown leaves** not counted as green → a sick plant looks smaller
  - glare, shadows, night/flash images, a fogged lens
  - pale Butterhead partly missed by the HSV range
- Include a couple of AI-service captions next to the matching images (both good and wrong ones).

## 8. Output → system behaviour (rubric 8)

Implemented now, without MQTT:
- **Stage-change event** → append to `logs/events.jsonl` and print/notify.
- **`mature` reached** → "Hole #N ready to harvest" alert.
- **AI says `stressed` or `bolting: true`** → warning alert including the AI caption.
- **Every cycle** → append per-hole measurements to `logs/growth.jsonl` (later these go to InfluxDB as growth curves).
- Alert channel: console + a pluggable `notify()` function (Telegram bot or LINE Messaging API later; note that LINE Notify has been discontinued).

## 9. Hooks for later (items 10–13, not now)

- The Mosquitto broker already exists because of the camera, so the results can be published right away.
- All outputs go through one function: `emit(topic: str, payload: dict)`. It writes JSONL **and** publishes to MQTT (config flag), so the later server/DB/dashboard only needs to subscribe.
- Result topics:
  - `terrarium/camera/growth`: per-hole area, coverage and stage, every cycle
  - `terrarium/camera/ai`: AI service results
  - `terrarium/alerts`: harvest ready, stress warnings
- Payloads must include `ts` (ISO 8601, UTC+7 shown in the UI), `hole`, and numeric fields, so they map directly to InfluxDB fields and tags.

## 10. Suggested repo layout

```
terrarium-vision/
├─ firmware/esp32cam/           # Arduino sketch (MQTT capture + streaming publish)
├─ terrarium/
│  ├─ receiver.py              # one MQTT receiver for both boards: camera images + tank sensors
│  ├─ vision.py                # ROI masks, HSV segmentation, measurements
│  ├─ stage.py                 # thresholds + smoothing
│  ├─ ai_service.py            # provider-agnostic vision AI call
│  ├─ events.py                # emit(), notify(), stage-change detection
│  └─ main.py                  # main loop
├─ tools/  calibrate.py  tune_hsv.py  label.py  fit_thresholds.py  evaluate.py  gallery.py
├─ config/ config.yaml  rois.json
├─ data/   raw/  annotated/  labels.csv  sessions.csv
├─ logs/   growth.jsonl  events.jsonl
└─ reports/
```

`config/config.yaml` holds: MQTT broker host/port/credentials and topic names, capture interval, HSV ranges, morphology kernel sizes, `px_per_cm`, stage thresholds, smoothing K, AI provider/model, and alert settings. No hard-coded values in the code.

## 11. Build order (for Claude Code)

1. `vision.py` + `stage.py` working on **saved/sample images** first, with no hardware needed. Use any top-down lettuce photos as stand-ins.
2. `tune_hsv.py`, `calibrate.py`.
3. Install Mosquitto on the Pi. ESP32-CAM firmware + `receiver.py`; confirm a `capture` cmd results in a decoded image on the Pi. Test with `mosquitto_sub -t 'terrarium/camera/#' -v` first.
4. `main.py` loop with logging, annotated output and `emit()`.
5. `label.py` → collect data → `fit_thresholds.py`.
6. `ai_service.py` + alerts.
7. `evaluate.py` + `gallery.py` → figures for the slides.

Keep each step runnable and testable on its own. Add a `--dry-run` / `--image path.jpg` mode to `main.py` so the pipeline can be demoed without the camera.

## 12. Schedule (Nov 25 – Dec 2)

| Day | Date | Camera/AI tasks |
|---|---|---|
| 1 | Nov 25 | Sow seeds, buy market lettuce, flash ESP32-CAM, mount the camera, steps 1–2 |
| 2 | Nov 26 | Mosquitto + MQTT image transfer, calibrate, main loop (steps 3–4), start capturing |
| 3 | Nov 27 | Data-collection sessions (move plants, vary lighting) |
| 4 | Nov 28 | Label, fit thresholds, AI service + alerts |
| 5 | Nov 29 | Seedlings in → more data; evaluation + gallery |
| 6 | Nov 30 | Slides/video material (annotated images, metrics, failure cases) |
| 7 | Dec 1 | Buffer / fixes. **Submit before Dec 2, 9:00 a.m.** |

## 13. Open questions / to confirm

- [ ] Exact ESP32-CAM board (AI-Thinker vs ESP32-S3 variant) and the OV2640 lens FOV → determines the mounting height (adjust until the full lid plus a small margin fits the frame).
- [ ] Raspberry Pi model (affects FPS numbers).
- [ ] AI provider (Gemini / Claude / other) and API key.
- [ ] Exact hole positions on the lid (set in `calibrate.py`).
- [ ] Whether the course counts the Pi doing the vision as "edge" (it is on-premise, so it should).
