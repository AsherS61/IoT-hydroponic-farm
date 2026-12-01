# raspi — gateway, MQTT broker and vision model

The Pi runs Mosquitto and one MQTT receiver (`terrarium/receiver.py`) for both boards. The
ESP32-CAM auto-captures every `capture.interval_s` (the receiver sets this when the camera comes
online); for every JPEG the Pi measures the green area in each of the 8 planting holes (OpenCV HSV
segmentation) and classifies each hole as `empty | growing | ready` (ready to harvest).
Results are logged to `logs/*.jsonl` and published back to MQTT.
Camera topics and commands match the firmware in `../Esp32-CAM/src/main.cpp` (`esp32cam/*`).
It also receives the tank monitor (`../esp32-controller/Sensor_Node`, `tank/*`): TDS/EC and two
float switches, logged to CSV/JSONL with alerts on low water, TDS out of range and node offline.

The "model" is a set of area thresholds (cm²) fitted on labelled images — see *Training* below.
Design rationale: `../CONTEXT/camera-ai-plan.md`.

## Layout
```
terrarium/      pipeline package
  config.py       config.yaml + tuned.yaml loader
  vision.py       lid detection + crop (find_lid, LidView), HSV green mask, per-hole area/coverage, annotated image
  stage.py        thresholds -> stage, K-reading smoothing
  receiver.py     the one MQTT receiver for both boards (paho-mqtt 1.x/2.x):
                    esp32cam/image -> data/raw/ + data/latest.jpg + queue for the pipeline
                    tank/data      -> tank + weather: data/tank_log.csv + tank_latest.json + logs, alerts on transitions
  events.py       emit() -> logs/*.jsonl + MQTT, alerts
  notify.py       alerts -> Discord webhook (background thread, retry, dedupe)
  caption.py      Gemini caption per camera frame -> data/caption.json (Grafana camera panel) + terrarium/camera/ai
  dataset.py      labels/sessions/split helpers
  main.py         main loop (live or --image offline)
tools/          predict, calibrate, tune_hsv, label, fit_thresholds, evaluate, bench_mqtt, notify_test
config/         config.yaml (defaults), tuned.yaml (written by tools), rois.json (calibration)
deploy/         mosquitto.conf, terrarium.service
data/           raw/ annotated/ (git-ignored), labels.csv, sessions.csv, split.json
logs/  reports/
```

## Install
```sh
cd raspi
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt      # on a laptop use opencv-python instead of -headless for the GUI tools
export MQTT_PASSWORD=...             # only if you enable broker auth; never commit it
```

Broker: `sudo apt install mosquitto mosquitto-clients`, copy `deploy/mosquitto.conf` to
`/etc/mosquitto/conf.d/terrarium.conf`, then `sudo systemctl restart mosquitto`. It allows anonymous
LAN clients to match the firmware default; the file explains how to turn on a login.
Quick check: `mosquitto_sub -t "esp32cam/status" -v` and `mosquitto_pub -t esp32cam/cmd -m capture`;
tank node: `mosquitto_sub -t "tank/#" -v` and `mosquitto_pub -t tank/cmd -m "cal 707"`.

### Discord alerts (optional)
Every alert (tank LOW, TDS out of range, pump ON/OFF/LOCKED, camera or tank node offline,
"Hole #N ready to harvest" with the annotated photo) is also posted to a Discord channel.
1. Discord: channel settings → **Integrations → Webhooks → New Webhook → Copy Webhook URL**.
2. Test it: `export DISCORD_WEBHOOK_URL='https://discord.com/api/webhooks/...'` then `python -m tools.notify_test`.
3. For the systemd service, add the same `DISCORD_WEBHOOK_URL=...` line to `/etc/terrarium.env`
   and `sudo systemctl restart terrarium`.

Keep the URL secret (anyone with it can post) and never commit it. Without it nothing changes.
Settings (`min_level`, `attach_image`, `dedupe_s`) are under `notify.discord` in `config.yaml`.
Offline runs (`--image`, `tools.predict`) never post. This is separate from Grafana.

### Gemini image captions (optional)
Each processed camera frame (at most once per `ai.interval_s`, default 60 s) is sent to Gemini with
the measured stages; the short caption appears under the image in the Grafana camera panel.
1. Free API key: https://aistudio.google.com/apikey
2. Live run: `export GEMINI_API_KEY='...'` then `python -m terrarium.main`.
   Service: add `GEMINI_API_KEY=...` to `/etc/terrarium.env` and `sudo systemctl restart terrarium`.
3. Dashboard: `cd docker && docker compose up -d` (recreates camimg with `nginx/www/view.html`).
   Check `http://<pi>:8081/view.html` and `http://<pi>:8081/caption.json`.

Without the key nothing changes (one warning at start). Model/interval/prompt: `ai` block in `config.yaml`.
Free-tier limits are per day; if captions stop with HTTP 429, raise `ai.interval_s`.

## Quick test (no hardware)
```sh
python -m tools.predict --demo                       # synthetic lid with 8 plants
python -m tools.predict photo.jpg --grid 2x4         # any top-down photo: 2x4 grid of ROIs, no calibration
python -m tools.predict photo.jpg --px-per-cm 12     # use config/rois.json, override the scale
python -m tools.predict data/raw/ --json             # folder, JSON output
```
Prints stage / area / coverage per hole and saves `reports/predict/<name>_annotated.jpg`.
Nothing is logged or published.

## Run
```sh
python -m terrarium.main --image data/raw/        # offline, no hardware
python -m terrarium.main --once                   # one live capture
python -m terrarium.main                          # loop (or install deploy/terrarium.service); also starts the tank receiver
python -m terrarium.receiver                      # receiver only: save images + tank data, no vision (don't run next to main)
```
`tank.enabled: false` in `config.yaml` turns the tank receiver off in `terrarium.main`; `--once` never starts it.

## Training workflow (all commands from `raspi/`)
1. **Calibrate** (once per camera position): photo with a ruler on the lid →
   `python -m tools.calibrate data/raw/<ruler>.jpg --ref-cm 10` → writes `config/rois.json`.
   **Not needed with the current `config/rois.json`**, which is in *lid coordinates* (`"frame": "lid"`):
   every frame is cropped to the lid automatically (`vision.find_lid` → straightened 54×39 cm lid at
   10 px/cm), so the camera position does not matter. Plant holes 1, 2, 4, 5, 6, 7; holes 3 and 8 are
   wiring/pump. Running `tools.calibrate` replaces it with camera-pixel ROIs (old behaviour).
2. **Tune HSV**: `python -m tools.tune_hsv data/raw/` → `s` saves to `config/tuned.yaml`.
3. **Collect**: set `capture.interval_s: 60`, run `python -m terrarium.main`. Give every plant an ID,
   move plants between holes between sessions, vary lighting. Record each session in
   `data/sessions.csv` (`session_id,start,end,hole,plant_id,variety`, times like `2026-11-26T10:00:00`).
4. **Label**: `python -m tools.label --every 5` → keys `0` empty, `1` growing, `2` ready, `s` skip, `b` back → `data/labels.csv`.
5. **Fit**: `python -m tools.fit_thresholds` → plant-level 60/40 split (`data/split.json`),
   grid-searches `t_empty < t_ready` on the fit split, saves to `config/tuned.yaml`.
6. **Evaluate**: `python -m tools.evaluate` → `reports/metrics.md`, `confusion_matrix.png`,
   `gallery/{correct,incorrect}.jpg` (test split only).
7. **FPS / latency** (camera online): `python -m tools.bench_mqtt -n 100` (command → image → result)
   and `--burst -n 30` (camera auto-captures as fast as it can, via `interval:1`).

## Outputs
| File / topic | Content |
|---|---|
| `logs/growth.jsonl`, `terrarium/camera/growth` | per hole, every cycle: area_cm2, coverage, yellow_ratio, stage |
| `logs/events.jsonl` | stage changes and per-cycle timings |
| `logs/alerts.jsonl`, `terrarium/alerts`, Discord | "Hole #N ready to harvest" (+ photo on Discord), camera offline, tank LOW, TDS out of range, pump ON/OFF/LOCKED, tank node offline |
| `logs/tank.jsonl`, `data/tank_log.csv` | every tank + weather reading: tds_ppm, ec_us_cm, tank1/2 level, light_lux, air_temp_c, humidity_pct, pressure_hpa, rain*, rssi, uptime (older CSV with other columns → `tank_log_old_<time>.csv`) |
| `logs/cloud.jsonl`, `hydro/water`, `hydro/env`, `hydro/vision`, `hydro/status` | DynamoDB items sent via the Mosquitto → AWS IoT bridge (see `cloud:` in config.yaml) |
| `data/tank_latest.json` | last tank reading (atomic write, for dashboards) |
| `data/raw/img_*.jpg`, `data/latest.jpg` | every camera image as received (latest = newest, atomic write) |
| `data/annotated/<frame_id>.jpg` | ROIs, leaf contours and per-hole labels |
