# IoT Term Project: Presentation Content Draft

> Slide-by-slide content for `2110575_IoT_Term_Project_Presentation_Outline (1).pptx`. The slide order matches the pptx (slides 1–26).
> Sources:
> - the hardware wiring diagram `CONTEXT/hydroponic_esp32s3_final_wiring_pi_two_buses.png` / `.svg`
> - the team's answers on the Pi wiring, plant count, cloud path and raindrop purpose
> - the code in this repo (source of truth for software): `main` at `b376067` (Dec 1)
> - the rubric PDF `IoT_Project___Metric_2026_1_07_11_2026.pdf`
>
> **Deadline:** slides and video go on myCourseVille by **Dec 2, 2026, 9:00 a.m.**

**Markers used everywhere in this file**

| Marker | Meaning |
|---|---|
| ✅ | Done; the evidence is in the repo |
| ⬜ **TBD** | Unknown or not yet measured. Someone has to fill it in (names, photos, results, screenshots) |
| ⚠️ **VERIFY** | Built, but the code, the diagram and the config disagree. Check on the real hardware before presenting |
| ❌ **NOT DONE** | Not implemented. **Points at risk** |

> ⚠️ **One thing to check before presenting**
> **The relay may be inverted twice.**
>    - The diagram drives relay IN through an NPN transistor (C458). The transistor already inverts: IO21 HIGH → IN pulled LOW → relay ON.
>    - The firmware *also* inverts: `RELAY_ACTIVE_LOW = true` in `Sensor_Node/src/main.cpp`, so it sets IO21 **LOW** for ON and **HIGH** for OFF, including at boot.
>    - If both are true, the pump runs when it should be off. Test it on the hardware. If the pump is ON at boot, set `RELAY_ACTIVE_LOW = false`.
>    - (The header comment in `main.cpp` also still says GPIO 7, but the code uses IO21.)

---

## Rubric status at a glance

| # | Requirement (pts) | Status | Evidence / gap |
|---|---|---|---|
| 1 | ≥5 different sensor types (1) | ✅ **7 types** | Camera OV2640, TDS, raindrop, float switch (×2 = one type), AHT20, BMP280, BH1750. All have code |
| 2 | ≥1 I2C (1) | ✅ | 3 I2C sensors on the **Pi**: AHT20+BMP280 on bus 1 (pins 3/5), BH1750 on bus 3 (pins 16/18). `smbus2` drivers in `raspi/terrarium/receiver.py` |
| 3 | ≥2 sensors on the Sensor Node (1) | ✅ | ESP32-S3: TDS, raindrop (AO + DO), 2 float switches (`esp32-controller/Sensor_Node/src/main.cpp`) |
| 4 | ≥2 sensors on the Gateway (1) | ✅ | Raspberry Pi 5 (gateway + broker) reads BH1750, AHT20 and BMP280 itself |
| 5 | ≥1 actuator (1) | ✅ ⚠️ | 12 V refill pump via relay HW-307, with automatic control and safety locks (`Sensor_Node/src/pump_ctrl.h`). ⚠️ Check the relay polarity (see above) |
| 6 | Camera (1) | ✅ | ESP32-CAM OV2640 → MQTT (`Esp32-CAM/src/main.cpp`) |
| 7.1 | OpenCV / pretrained method (1) | ✅ | Lid detection + perspective crop, HSV green segmentation, per-hole area → growth stage (`raspi/terrarium/vision.py`, `stage.py`) |
| 7.2 | AI service (1) | ✅ | **Google Gemini** (`gemini-flash-lite-latest`) writes a health caption for each frame (`raspi/terrarium/caption.py`) |
| 8 | Image output affects the system (1) | ✅ | "Ready to harvest" alert to **Discord** with the annotated image; results go to MQTT, TimescaleDB, DynamoDB and the Grafana dashboard |
| 9.1 | Quantitative eval: **fps and accuracy** (1) | ⬜ **TBD** | Tools exist (`tools/evaluate.py`, `tools/bench_mqtt.py`), but no labels or results are in the repo |
| 9.2 | Qualitative eval (1) | ⬜ **TBD** | `tools/evaluate.py` writes `reports/gallery/{correct,incorrect}.jpg` once labels exist |
| 10 | MQTT, ≥3 topics (3) | ✅ | 9 local topics + 4 `hydro/*` cloud topics (slide 23) |
| 11 | On-premise / cloud server (1) | ✅ | Pi 5: Mosquitto, the Python service (systemd), and Docker (TimescaleDB, Grafana, nginx). Cloud: AWS IoT Core → DynamoDB, S3 |
| 12 | Time-series DB (1) | ✅ | **TimescaleDB** (PostgreSQL 17) on the Pi: hypertables, hourly continuous aggregates, compression, retention. DynamoDB in the cloud as an archive |
| 13 | Dashboard, real-time + historical (**2**) | ✅ | **Grafana**: "Farm - Live" (5 s refresh, camera + Gemini caption) and "Farm - History" (hourly averages, kept forever) |
| 14 | Slides (5) | ⬜ this file | 14.5 commercial comparison still blank |
| 15 | Video ~5 min (2) | ⬜ **TBD** | |

**Estimated score:** about **16/25** from the working system, **+4** from slides 14.1–14.4 (content drafted) ≈ **20/25**.
Still open: 9.1 (1), 9.2 (1), 14.5 (1), video (2).

> Note: the pptx outline says item 13 is worth 1 point, but the rubric PDF says **2**. The PDF also says 9.1 must include **fps and accuracy**.

---

## Slide 1: Title

- **IoT Term Project**, 2110575 IoT Systems and Digital Solutions (2026/1)
- Project name: *Smart Hydroponic Lettuce Box* ⬜ (confirm the final name)
- Group: ⬜ **TBD** (group number)
- Members:

| Student ID | Name Surname | ชื่อ-นามสกุล |
|---|---|---|
| 6733282021 | Hattakorn Hattakarn | หัฏฐกร หัตถการ |
| 6733118821 | Napasorn Suwannakij | นภัสร สุวรรณกิจ |
| 6733041021 | Chanawee Jantaraksa | ชนวีร์ จันทรักษา |
| 6733283621 | Ashira Boonfongmanee | อชิระ บุญฟองมณี |
| 6733075421 | Tawan Jitroongruangnij | ตะวัน จิตรุ่งเรืองนิจ |
| 6733157221 | Pongsakron Mungmor | พงศกร เหมืองหม้อ |

---

## Slide 2: Overall Project *(section divider)*

---

## Slide 3: 14.1 Project Objectives and 2–3 SDGs [1 point]

### Explanation

**Setup:**
- The **planting box** (ลังปลูกผัก) is one white foam box, 39 × 54 × 20 cm, holding about 24 L of nutrient water (hydroponic). It is kept **outdoors**.
- The lid has 8 holes. **6 hold plants**; holes 3 and 8 are used for wiring.
- The crop is lettuce (Green Oak, Cos, Butterhead) grown with AB fertiliser.
- A separate **refill tank** (ถังเติมน้ำ) holds reserve water. A pump moves it into the planting box.

**Objectives**
1. Monitor the nutrient solution: TDS/EC and the water level in both tanks, with alerts when water is low or TDS goes out of range.
2. **Refill the planting box automatically** from the refill tank with a 12 V pump. Safety locks stop it running dry or forever.
3. Monitor the outdoor growing environment: air temperature, humidity, pressure, light and **rain**.
4. Track the growth stage of each plant from a top-down camera (`empty → growing → ready`). Alert on Discord when a plant is ready to harvest.
5. Add an AI (Gemini) caption describing plant health.
6. Store history in a local time-series DB with a live dashboard, and archive to the cloud (AWS DynamoDB + S3).

**SDGs** *(suggested; the team should confirm)*
- **SDG 2: Zero Hunger.** Low-cost home or community food production.
- **SDG 6: Clean Water and Sanitation.** Hydroponics uses less water. Level sensing and automatic refill with safety locks prevent waste, dry-running and overflow.
- **SDG 12: Responsible Consumption and Production.** Harvest at the right time to reduce waste, and dose nutrients based on TDS.

---

## Slide 4: 14.2 System Architecture: Explanation and Discussion [1 point]

### System Architecture Diagram

![Hardware wiring and system architecture](hydroponic_esp32s3_final_wiring_pi_two_buses.png)

*(file: `CONTEXT/hydroponic_esp32s3_final_wiring_pi_two_buses.png` / `.svg`)*

Logical view (for a simpler second slide):

```
 SENSE / ACT (ESP32)                   GATEWAY + SERVER (Raspberry Pi 5, on-premise)                CLOUD (AWS, ap-southeast-1)
┌──────────────────────────────┐      ┌──────────────────────────────────────────────────┐
│ ESP32-CAM + OV2640           │─img─►│ Mosquitto broker :1883                           │
│                              │◄cmd──│                                                  │  hydro/*   ┌──────────────────────┐
└──────────────────────────────┘      │ terrarium.main  (systemd)                        │──bridge──►│ AWS IoT Core → Rule  │
┌──────────────────────────────┐      │  • receiver: MQTT + I2C sensors                  │   (TLS)   │ → DynamoDB           │
│ ESP32-S3 sensor node         │─tank►│  • vision: lid crop → HSV → cm² → stage          │           │   hydro_readings     │
│  TDS, raindrop, 2× float     │◄cmd──│  • alerts → Discord                              │           └──────────────────────┘
│  pump logic → relay → pump   │      │  • Gemini caption ───────────────► Google Gemini API      ┌──────────────────────┐
└──────────────────────────────┘      │  • images (≤ 1 per 30 s) ──────── boto3 ─────────────────►│ S3: images + nightly │
                                      │ I2C: AHT20+BMP280 (bus 1), BH1750 (bus 3)        │           │     DB backups       │
                                      │ Docker: TimescaleDB · Grafana :3000 · nginx :8081│           └──────────────────────┘
                                      └──────────────────────────────────────────────────┘
```

### Explanation
- **Sense / act layer: two ESP32 boards** on Wi-Fi → MQTT.
  - **ESP32-S3 WROOM-1 sensor node** (N16R8, USB power):
    - Analog (ADC1): TDS (IO1), raindrop AO (IO2)
    - Digital: raindrop DO (IO6), float 1 / planting box (IO4), float 2 / refill tank (IO5)
    - **Pump control runs on the ESP32 itself**, so it works even without Wi-Fi or the Pi: IO21 → 0.9 kΩ → C458 NPN → relay HW-307 → 12 V pump
  - **ESP32-CAM + OV2640**, with its own 5 V supply. It only captures and sends JPEGs.
- **Gateway + server layer: Raspberry Pi 5** (5 V 5 A PSU).
  - **Own sensors on I2C:** AHT20+BMP280 (bus 1) and BH1750 (its own bus 3), read every 5 s.
  - **Mosquitto** broker.
  - **`terrarium.main`** (systemd): one MQTT receiver for both boards plus the I2C reader, the OpenCV vision pipeline, the alert logic (→ Discord), and Gemini captions.
  - **Docker Compose:**
    - **TimescaleDB** (local time-series DB, 127.0.0.1:5432)
    - **Grafana** (:3000)
    - **nginx** (:8081), serving the latest camera image + caption to Grafana
- **Cloud layer: AWS.**
  - The Pi publishes items on `hydro/*`. A Mosquitto bridge (TLS) forwards them to **AWS IoT Core**, and an IoT Rule `SELECT * FROM 'hydro/+'` writes them to **DynamoDB** (`hydro_readings`).
  - Camera images go to **S3** with `boto3`, at most one every 30 s.
  - A nightly `pg_dump` backup of TimescaleDB also goes to S3.
- **Timing.** The Pi sets the camera to capture every 60 s (`capture.interval_s: 60`). The sensor node publishes every 5 s and immediately on any float or pump change.

### Discussion
- **Three layers: sense (ESP32) → gateway/server (Pi) → archive (cloud).**
  - The Pi does the heavy work (vision, alerts, DB, dashboard) next to the farm, so the dashboard works without internet.
  - The cloud keeps an off-site copy: DynamoDB items, S3 images and DB backups.
- **Safety-critical control at the edge.** The pump logic runs on the ESP32, not the Pi, so a Wi-Fi, Pi or internet failure cannot leave the pump running.
- **Two local copies + one cloud copy:**
  - TimescaleDB holds 90 days of raw data and hourly averages forever.
  - CSV/JSONL logs are a plain-file fallback.
  - DynamoDB and S3 are off-site.
- **One sensor per I2C bus where it helps.** The BH1750 has its own bus, so a sensor that locks up its bus does not take the others down.
- **SD-card-friendly DB settings:** batched writes, `synchronous_commit=off`, compression after 7 days, capped container logs, and a nightly clean-up of local images older than 2 days.
- **Rule-based vision instead of a trained CNN.** Lettuce takes 30–45 days to grow, too long to collect a growth-cycle dataset, so:
  - Vision **finds the white lid** and straightens it to 54 × 39 cm, which gives a fixed scale of 10 px/cm.
  - Green area then converts directly to cm².
- **Trade-offs:**
  - Local MQTT is anonymous; only the AWS bridge uses TLS.
  - The Pi is a single point of failure for everything except the pump.
  - Cloud upload uses the MQTT bridge path (`db.cloud_sync: mqtt`). An outbox path with retries (TimescaleDB → DynamoDB with `boto3`) exists in `db.py` but is not enabled.
- ⬜ Anything else the team wants to discuss

---

## Slide 5: 14.3 Input/Output Explanation [1 point]

### Explanation

| Inputs | Sensor → pin | Format / notes |
|---|---|---|
| Top-down image of the lid | OV2640 → ESP32-CAM | JPEG 800×600 (SVGA, quality 12) every 60 s. Falls back to QVGA 320×240 without PSRAM |
| TDS (ppm), EC (µS/cm) | TDS AO → ESP32-S3 IO1 (ADC1) | 30-sample median, temperature-compensated (25 °C default, set with `temp <C>`), calibration `cal <ppm>` saved in flash |
| Rain | Raindrop AO → IO2, DO → IO6 | `rain_mv`, `rain_pct` (0–100 from dry/wet calibration), `rain_do` WET/DRY, level `DRY / LIGHT / RAIN / HEAVY` |
| Water level, planting box (Tank 1) / refill tank (Tank 2) | Float 1 → IO4, float 2 → IO5 | `HIGH` / `LOW`, 50 ms debounce, published at once on change |
| Air temperature (°C), humidity (%) | AHT20 → Pi I2C bus 1 (0x38) | every 5 s |
| Air pressure (hPa) | BMP280 → Pi I2C bus 1 (0x77/0x76) | every 5 s |
| Light (lux) | BH1750 → Pi I2C bus 3 (0x23/0x5C) | every 5 s |
| Commands | User/Pi → MQTT `esp32cam/cmd`, `tank/cmd` | Camera: `capture`, `flash_on/off`, `interval:<ms>`. Sensor node: `cal <ppm>`, `temp <C>`, `reset`, `pump on [s]`, `pump off`, `pump auto`, `pump reset`, `pump` |

| Outputs | Destination |
|---|---|
| **12 V refill pump ON/OFF** (refill tank → planting box), driven by IO21 → transistor → relay | Automatic refill; state in every `tank/data` (`pump.state/mode/locked/reason/run_s/runs_1h`) |
| Per-hole `area_cm2`, `coverage`, `yellow_ratio`, `stage` | MQTT `terrarium/camera/growth`, `logs/growth.jsonl`, DynamoDB `hydro/vision` |
| Annotated image (lid crop, ROIs, leaf contours, labels) | `data/annotated/<frame_id>.jpg`, attached to Discord harvest alerts |
| Raw image | `data/raw/` (kept 2 days), `data/latest.jpg` (Grafana), S3 `vision/<frame_id>.jpg` |
| Gemini caption (≤ 25 words) | `data/caption.json` (Grafana camera panel), MQTT `terrarium/camera/ai`, `logs/ai.jsonl` |
| Alerts (listed below) | **Discord** webhook, MQTT `terrarium/alerts`, `logs/alerts.jsonl`, TimescaleDB `events`, Grafana alerts table |
| Sensor history | TimescaleDB `tank_readings`, `weather_readings` (every 5 s) + hourly views; CSV/JSONL; DynamoDB `hydro/water`, `hydro/env` (≤ every 60 s + every float/pump change) |

The alerts:
- **Plants:** hole ready to harvest
- **Camera:** offline / back online, no image received
- **Water:** Tank 1 or Tank 2 LOW / back to HIGH, TDS < 400 or > 1000 ppm
- **Pump:** ON / OFF / LOCKED / unlocked, refill tank empty
- **Sensor node:** offline / back online

---

## Slide 6: 14.4 Strengths and Limitations [1 point]

### Strengths
- **Low cost, open hardware:** ESP32 boards plus a Pi. All software is open source (Mosquitto, TimescaleDB, Grafana).
- **Diverse sensing:** 7 sensor types cover water quality, water level, air temperature, humidity and pressure, light, rain, and images.
- **Safe automatic refill:**
  - 5 s LOW confirmation (ripples), and at least 60 s between runs
  - stops when the box is full or the refill tank is empty
  - **locks** after a 2-minute run or more than 6 starts per hour (leak or stuck float)
  - the lock survives a reboot, and it all works without Wi-Fi
- **Works offline:** the dashboard, DB and alerts run on the Pi. The cloud is only an archive.
- **Robust vision:**
  - finds the lid each frame, so a small camera bump doesn't break the hole positions
  - cell ROIs and "attached to the hole centre" logic stop a big plant from being counted in its neighbour's hole
  - K=3 smoothing stops flicker
- **AI explanation:** the Gemini caption describes plant health in plain words next to the numbers.
- **Real-time alerts:** Discord, with no spam (only state changes, and duplicates are dropped within 120 s). Harvest alerts carry the annotated photo.
- **Resilient I/O:**
  - LWT online/offline status for each board
  - auto-reconnect
  - a sensor that fails is dropped and retried, and the BH1750 is on its own bus
- **Data lifecycle handled:** compression, retention, hourly averages kept forever, nightly backup to S3, and local image clean-up.

### Limitations
- **Vision measures top-down area only:**
  - upright **Cos** looks smaller than it is
  - **bolting** can't be detected
  - stage thresholds (`[5, 200] cm²`) were hand-set from one frame, not fitted on labelled data
- **HSV colour is sensitive to lighting** (glare, shadows, night). Pale Butterhead may be partly missed.
- **Gemini** needs internet and a free-tier API key with daily limits. The caption is shown to people but does not trigger actions.
- **TDS temperature compensation uses a fixed value.** There is no water-temperature sensor; AHT20 and BMP280 measure air.
- **Hardware:**
  - resistive raindrop plates corrode over time
  - float switches only report HIGH/LOW, not volume
- **Security and coverage:**
  - local MQTT is anonymous without TLS
  - only 6 of the 8 holes are monitored (2 are used for wiring)
- **Single point of failure:** the Pi (except the pump, which runs on the ESP32).
- ⬜ Add any others the team finds in testing

---

## Slide 7: 14.5 Comparison with Existing Commercial Solutions [1 point]

### Explanation / Table comparison

| Feature | **Our system** | ⬜ Commercial product A | ⬜ Commercial product B |
|---|---|---|---|
| Price | ⬜ (sum the BOM) | ⬜ | ⬜ |
| Plant capacity | 6 plants | ⬜ | ⬜ |
| Water-level sensing | 2 float switches + alerts | ⬜ | ⬜ |
| Automatic water refill | 12 V pump with safety locks | ⬜ | ⬜ |
| Nutrient sensing | TDS/EC + range alert | ⬜ | ⬜ |
| Environment sensing | Temperature, humidity, pressure, light, rain | ⬜ | ⬜ |
| Camera / growth tracking | Per-plant stage (OpenCV) + Gemini caption | ⬜ | ⬜ |
| Alerts | Discord (harvest with photo, water, pump, offline) | ⬜ | ⬜ |
| Dashboard | Grafana live + history, works offline | ⬜ | ⬜ |
| Storage | Local TimescaleDB + AWS DynamoDB/S3 | ⬜ | ⬜ |
| Open / customisable | Yes | ⬜ | ⬜ |

⬜ **TBD:** pick 2–3 real products (smart garden kits or commercial hydroponic controllers) and fill in verified specs and prices.

---

## Slide 8: 15. Video ~5 min [2 points]

- Video: ⬜ **TBD** (link or file)
- Criteria: Content [1], Quality [1]
- Suggested shot list ⬜ (adjust as needed):
  1. Hardware tour: planting box, refill tank, camera arm, ESP32-S3 node, the Pi with its I2C sensors (show the diagram)
  2. Lift float 1 to LOW → after 5 s the relay clicks and the pump runs → float back to HIGH → pump stops → Discord shows "Refill pump ON / OFF"
  3. Cover the BH1750 (lux drops), breathe on the AHT20 (humidity rises), drip water on the raindrop plate → the Grafana Live panels change
  4. `mosquitto_sub -t '#' -v` showing the topics
  5. Camera frame → annotated image with each hole's stage → Gemini caption in the Grafana camera panel → "ready to harvest" on Discord with the photo
  6. Grafana History dashboard (hourly averages)
  7. DynamoDB items and S3 images in the AWS console

---

## Slide 9: Part 1: IoT Hardware, Sensor and Actuator Integration *(section divider)*

---

## Slide 10: 1. At least 5 different sensor types [1 point]

| # | Sensor | Board / pin | Short description | Image |
|---|---|---|---|---|
| 1 | **OV2640 camera** (2 MP, 24-pin FFC) | ESP32-CAM | Captures 800×600 JPEGs of the lid from above every 60 s | ⬜ |
| 2 | **TDS sensor** (analog) | ESP32-S3 IO1 | Dissolved nutrients (ppm) and conductivity (µS/cm) in the planting box | ⬜ |
| 3 | **Raindrop sensor** (AO + DO) | ESP32-S3 IO2 / IO6 | Detects rain on the outdoor planting box: level DRY/LIGHT/RAIN/HEAVY plus a digital WET/DRY | ⬜ |
| 4 | **Float switch** ×2 | ESP32-S3 IO4 / IO5 | Water level HIGH/LOW in the planting box (Tank 1) and the refill tank (Tank 2) | ⬜ |
| 5 | **AHT20** temperature & humidity | Pi I2C bus 1 | Air temperature (°C) and relative humidity (%) | ⬜ |
| 6 | **BMP280** barometric pressure | Pi I2C bus 1 (same board as AHT20) | Air pressure (hPa) | ⬜ |
| 7 | **BH1750** ambient light | Pi I2C bus 3 | Light intensity (lux) reaching the plants | ⬜ |

> **7 types** (the two float switches count as one type), above the 5 required.

---

## Slide 11: 2. At least 1 I2C integration [1 point]

### Data read/write from the sensors over I2C ✅
- **Two I2C buses on the Raspberry Pi 5:**

  | Pi header pin | Connects to |
  |---|---|
  | Pin 1 (3V3) | BH1750 VCC |
  | Pin 17 (3V3) | AHT20+BMP280 VCC |
  | Pin 3 (GPIO2, **bus 1 SDA**) | AHT20+BMP280 SDA |
  | Pin 5 (GPIO3, **bus 1 SCL**) | AHT20+BMP280 SCL |
  | Pin 16 (GPIO23, **bus 3 SDA**) | BH1750 SDA |
  | Pin 18 (GPIO24, **bus 3 SCL**) | BH1750 SCL |
  | Pin 6 (GND) | both boards |

- **How the buses are set up:**
  - Bus 1 is the Pi's hardware I2C (`sudo raspi-config nonint do_i2c 0`).
  - Bus 3 is a software bus from the `i2c-gpio` overlay in `/boot/firmware/config.txt`. ⬜ Paste the exact `dtoverlay=` line from the Pi.
  - Why separate buses: if one sensor locks up its bus, it doesn't take the others down (`PiSensors` in `receiver.py`).
- **Addresses:**
  - `i2cdetect -y 1` → `38` (AHT20), `77` or `76` (BMP280, checked by chip ID 0x58)
  - `i2cdetect -y 3` → `23` (BH1750, or `5c` if its ADDR pin is high)
- **How each one is read** (`raspi/terrarium/receiver.py`, plain `smbus2`):
  - **AHT20:** if not calibrated, send init `0xBE 0x08 0x00`. Write trigger `0xAC 0x33 0x00`, wait until the busy bit clears, then read 6 bytes and convert to °C and %RH.
  - **BMP280:** read the 24-byte factory calibration from `0x88` once and set the mode (`0xF4`, `0xF5`). Then read 6 raw bytes from `0xF7` and apply the compensation formula.
  - **BH1750:** power on (`0x01`), continuous high-resolution mode (`0x10`), read 2 bytes. lux = raw / 1.2.
- **Reading loop:** a background thread reads all three every 5 s (`pi_sensors.interval_s`). A sensor that fails is dropped and retried on the next read.
- ⬜ Screenshot of `i2cdetect -y 1` and `i2cdetect -y 3`

### Picture of the sensors that use I2C
⬜ **TBD** (photo of the Pi header with both boards)

### Code snapshot: how to read/write over I2C
`raspi/terrarium/receiver.py`: classes `BH1750`, `AHT20`, `BMP280`, `PiSensors`. ⬜ Pick a short excerpt (e.g. `BH1750.read_lux` and `AHT20.read`)

---

## Slide 12: 3. At least 2 sensors on the Sensor Node platform [1 point]

### Explanation
- Board: **ESP32-S3 WROOM-1 (N16R8)**, USB power. Firmware `esp32-controller/Sensor_Node/src/main.cpp` (PlatformIO, Arduino; PubSubClient + ArduinoJson).

  | Sensor | Pin | Processing |
  |---|---|---|
  | TDS | IO1 (ADC1) | sampled every 40 ms, median of 30, temperature compensation × `kValue` (saved in flash) |
  | Raindrop | AO IO2 (ADC1), DO IO6 | average of 10 reads → 0–100 % from dry/wet calibration → DRY/LIGHT/RAIN/HEAVY |
  | Float 1, planting box | IO4 | internal pull-up, 50 ms debounce |
  | Float 2, refill tank | IO5 | internal pull-up, 50 ms debounce |

- Publishes `tank/data` every 5 s, and immediately on any float change or pump ON/OFF (`reason`).
- Example payload (format from the code; values ⬜ from a real run):
  ```json
  {"tds_ppm": ⬜, "ec_us_cm": ⬜, "tds_v": ⬜, "k_value": ⬜,
   "tank1": {"level": "HIGH", "switch": "CLOSED"},
   "tank2": {"level": "HIGH", "switch": "CLOSED"},
   "rain_mv": ⬜, "rain_pct": ⬜, "rain_do": "DRY", "rain": "DRY",
   "pump": {"state": "OFF", "mode": "AUTO", "locked": false, "manual": false,
            "reason": "full", "run_s": ⬜, "runs_1h": ⬜},
   "reason": "interval", "rssi": ⬜, "uptime_s": ⬜}
  ```

### Screenshot of the Sensor Node platform
⬜ **TBD** (Serial Monitor output and a photo of the wired board)

---

## Slide 13: 4. At least 2 sensors on the Gateway platform [1 point]

### Explanation
- Gateway: **Raspberry Pi 5**. It runs the broker, the pipeline, the DB and the dashboard, and it has **3 sensors of its own**:
  - **AHT20:** air temperature and humidity (I2C bus 1)
  - **BMP280:** air pressure (I2C bus 1)
  - **BH1750:** light (I2C bus 3)
- Wiring: see the pin table on slide 11.
- The Pi reads them every 5 s and:
  - writes them to TimescaleDB `weather_readings`
  - merges the latest values into each tank row (`data/tank_log.csv`, `logs/tank.jsonl`)
  - sends them to the cloud as `hydro/env`

  If the ESP32 goes quiet, the Pi still sends its own readings, so environment data keeps flowing.

### Screenshot of the gateway platform
⬜ **TBD** (photo of the Pi with the sensors, and the console line or the Grafana weather panels)

---

## Slide 14: 5. At least 1 actuator [1 point]

### Explanation
- Actuator: **12 V pump AD20P-1230B** in the refill tank. It moves water from the **refill tank (Tank 2) into the planting box (Tank 1)**.
- Driver: **relay HW-307** (12 V coil), switched by an **NPN transistor C458**:
  - ESP32-S3 **IO21 → 0.9 kΩ → C458 base**
  - collector → relay IN, emitter → GND
- Power:
  - Relay VCC and COM ← **12 V 1 A PSU** +
  - **NO → pump +**, pump − → PSU −
  - GND is shared with the ESP32
- **Control logic runs on the ESP32** (`Sensor_Node/src/pump_ctrl.h`), so it works without Wi-Fi or the Pi:
  - **Start (AUTO):** Tank 1 LOW for **5 s**, Tank 2 not LOW, not locked, at least **60 s** since the last run
  - **Stop:** Tank 1 HIGH (`full`), or Tank 2 LOW (`source_empty`, so it never runs dry)
  - **Lock (safety):**
    - ran **2 min** without filling (`timeout`)
    - or more than **6 starts per hour** (`too_many_runs`, a leak or a stuck float)
    - stays off until `pump reset`, and the lock survives a reboot
  - **Manual over MQTT** (`tank/cmd`): `pump on [s]`, `pump off` (also disables AUTO), `pump auto`, `pump reset`, `pump` (status)
  - **Boot:** the relay pin is set to OFF before anything else runs
- The Pi turns pump changes into alerts on Discord and in Grafana (ON, OFF, LOCKED, refill tank empty). Pump history goes to TimescaleDB (`pump_1h`: minutes ON and starts per hour).
- ⚠️ **Check the relay polarity:** the NPN stage inverts, and the firmware also inverts (`RELAY_ACTIVE_LOW = true`). See the top of this file.

### Image and short description of the actuator
⬜ **TBD** (photos of the pump, relay and transistor; flow rate)

---

## Slide 15: Part 2: IoT Application Design *(section divider)*

---

## Slide 16: 6. Camera module to capture data [1 point]

- **ESP32-CAM (AI-Thinker) + OV2640** (2 MP), with its own 5 V supply, on an arm looking straight down at the lid.
- Firmware: `Esp32-CAM/src/main.cpp`
  - SVGA 800×600 JPEG at quality 12, frame buffer in PSRAM
  - Raw JPEG bytes streamed to `esp32cam/image` (`beginPublish`, no extra buffer)
  - Flash LED (GPIO4) off by default because it glares on wet leaves
- The Pi sets the capture interval to 60 s when the camera comes online.
- Each frame is saved to `data/raw/` and `data/latest.jpg` (the Grafana camera panel) and uploaded to S3 (at most every 30 s).
- Show data sample: ⬜ **TBD** (one raw frame and its annotated version)

---

## Slide 17: 7.1 OpenCV / pretrained-model method [1 point]

### List and explain: image feature extraction with OpenCV (`raspi/terrarium/vision.py`, `stage.py`)
1. **Lid detection and perspective crop:**
   - Canny edges → `HoughLinesP` segments, sorted into top, bottom, left and right by angle and by which side is brighter (white lid vs background)
   - Fit one line per side and intersect them to get the 4 corners
   - Check the shape is plausible (aspect ratio 54:39 ± 25 %, area ≥ 20 % of the frame)
   - `warpPerspective` to a straight **540 × 390 px = 54 × 39 cm** lid, so the scale is a fixed **10 px/cm**
   - If the lid isn't found: use the last good corners, then the calibrated corners
2. **Pre-processing:** 5×5 Gaussian blur, BGR → HSV.
3. **Colour masks:**
   - Green: `inRange` H 30–90, S ≥ 40, V ≥ 40 (OpenCV H is 0–179)
   - Yellow: H 15–30, as a stress hint
   - Then morphological open (3) and close (5)
4. **One region per hole** (`vision.roi: cell`, 6 holes from `config/rois.json`):
   - Every lid pixel belongs to its nearest hole (up to 15 cm away), so the whole canopy is measured and nothing is counted twice.
   - Only leaves **connected to the hole centre** (within 4 cm, gaps < 1.5 cm bridged) count, so an empty hole next to a big plant stays empty.
5. **Per-hole features:**
   - `area_cm2 = green_px / 10²`
   - `coverage = green_px / roi_px`
   - `yellow_ratio`
6. **Stage:**
   - `< 5 cm² → empty`, `< 200 cm² → growing`, otherwise **`ready`** to harvest
   - Thresholds were hand-set from one frame: small plants ≈ 80–100 cm², big lettuces ≈ 230–270 cm²
   - `tools/fit_thresholds.py` can fit them from labelled data (train/test split by plant ID)
7. **Smoothing:** a stage changes only after K=3 consecutive readings agree.
8. **Annotated output:** lid crop, ROIs, leaf contours, and labels per hole.

---

## Slide 18: 7.2 At least one AI service [1 point]

### List and explain ✅ (`raspi/terrarium/caption.py`)
- **Service:** Google **Gemini API**, model `gemini-flash-lite-latest` (free tier), over HTTPS.
- **Input:** the camera JPEG plus the measured stages and areas from 7.1, in this prompt:
  > "...a white lid with planting holes (lettuce). Our vision system measured each hole: hole 1: growing (85 cm2), ... Write ONE short caption (at most 25 words) for a farm dashboard: how the plants look (size, colour, health) and anything that needs attention."
- **Output:** a short health caption, written to:
  - `data/caption.json`, shown under the live image in the Grafana camera panel (nginx `view.html`)
  - MQTT `terrarium/camera/ai`
  - `logs/ai.jsonl`, with latency
- **Rate and robustness:**
  - at most one call every 60 s (`ai.interval_s`, because of free-tier daily limits)
  - runs in a background thread, so a slow or failing API never delays the pipeline
  - only the newest frame is queued
- **Setup:** `GEMINI_API_KEY` in `/etc/terrarium.env`. Test with `python -m tools.caption_test`.
- ⬜ Screenshot of a caption in the Grafana camera panel

---

## Slide 19: 8. Image output affects system behaviour [1 point]

### Explanation (`raspi/terrarium/main.py`, `events.py`, `notify.py`)
- **A hole reaches `ready`** (after smoothing):
  - alert **"Hole #N ready to harvest"**
  - posted to **Discord** with the **annotated photo attached**
  - also sent to `terrarium/alerts`, TimescaleDB `events`, and the Grafana alerts table
- **Every frame:**
  - per-hole stage/area/coverage published to `terrarium/camera/growth`
  - one `hydro/vision` item sent to DynamoDB, with the S3 image key
  - the frame is sent to Gemini for a caption
- **Stage change:** a `stage_change` event goes to `logs/events.jsonl`.
- **No image within 2×interval + timeout:** a "No camera image" warning alert.
- **Lid not found:** a `lid_not_found` event; the frame is skipped (or the last good corners are used).
- ⬜ Screenshot of a Discord harvest alert

---

## Slide 20: 9.1 Quantitative evaluation (fps and accuracy) [1 point]

### Explanation
- **Number of test data:** ⬜ **TBD** (labelled hole crops and plants; test split = 40 % of plant IDs)
- **Evaluation metrics** (`python -m tools.label` → `python -m tools.fit_thresholds` → `python -m tools.evaluate` → `reports/metrics.md`):

| Metric | Value |
|---|---|
| Accuracy (test split, 3 classes: empty / growing / ready) | ⬜ |
| Per-class precision / recall / F1 | ⬜ |
| Confusion matrix | ⬜ `reports/confusion_matrix.png` |
| Processing time per frame (lid crop + 6 holes) / processing FPS | ⬜ ms / ⬜ FPS |

- **FPS / latency** (`python -m tools.bench_mqtt -n 100` and `--burst -n 30` → `reports/bench_mqtt*.json`):

| Measure | Mean | p95 |
|---|---|---|
| Command → image received | ⬜ | ⬜ |
| Processing | ⬜ | ⬜ |
| End-to-end | ⬜ | ⬜ |
| Burst throughput (images/s, KB/image) | ⬜ | — |
| Gemini caption latency (`logs/ai.jsonl` `latency_ms`) | ⬜ | ⬜ |

- Hardware during the test: Raspberry Pi 5, ESP32-CAM AI-Thinker, SVGA 800×600

---

## Slide 21: 9.2 Qualitative evaluation [1 point]

`tools/evaluate.py` → `reports/gallery/correct.jpg` and `incorrect.jpg`

### Successful cases
⬜ **TBD** (annotated images)

### Unsuccessful cases
⬜ **TBD** (images and their cause). Likely failure causes:
- Cos grows upright, so its top-down area is small and it shows as `growing` too long
- Yellow or brown leaves are not counted as green area, so a sick plant looks smaller
- Glare, shadows and night frames
- Pale Butterhead partly missed by the HSV range
- The lid is not detected (cables or a hand over the edge) and old corners are used
- Gemini captions that are wrong or vague (show one good and one bad)

---

## Slide 22: Part 3: IoT Systems, System Implementation *(section divider)*

---

## Slide 23: 10. Message queue (MQTT) with ≥3 topics [3 points]

### Explanation

**What are your topics? What is the data source and purpose of each?**

Local broker (Mosquitto on the Pi):

| Topic | Direction | Data source | Payload | Purpose |
|---|---|---|---|---|
| `esp32cam/image` | Camera → Pi | ESP32-CAM OV2640 | Raw JPEG bytes | Image for growth-stage analysis and Gemini |
| `esp32cam/status` | Camera → Pi | ESP32-CAM | `online` / `offline` (retained, LWT) | Camera offline alert; the Pi pushes its capture interval when the camera comes online |
| `esp32cam/cmd` | Pi → Camera | Pi / user | `capture`, `flash_on/off`, `interval:<ms>` | Remote control of capture timing and the flash |
| `tank/data` | Sensor node → Pi | ESP32-S3: TDS, raindrop, 2 floats, pump state | JSON (slide 12), every 5 s + on change | Water, rain and pump monitoring, DB, alerts |
| `tank/status` | Sensor node → Pi | ESP32-S3 | `online` / `offline` (retained, LWT) | Sensor node offline alert |
| `tank/cmd` | Pi → Sensor node | Pi / user | `cal <ppm>`, `temp <C>`, `reset`, `pump on [s]/off/auto/reset` | TDS calibration and **manual pump control** |
| `terrarium/camera/growth` | Pi → subscribers | Vision pipeline | JSON per hole: `area_cm2`, `coverage`, `yellow_ratio`, `stage` | Growth results |
| `terrarium/camera/ai` | Pi → subscribers | Gemini | JSON: caption, model, latency | AI health caption |
| `terrarium/alerts` | Pi → subscribers | Vision, tank and pump logic | JSON `{level, hole, message}` | Every alert (also posted to Discord) |

Cloud topics (bridged to AWS IoT Core → IoT Rule → DynamoDB `hydro_readings`; every item is `{topic, ts, device, node, ...fields}`):

| Topic | Data source | Fields | Timing |
|---|---|---|---|
| `hydro/water` | ESP32-S3 | `tds_ppm`, `ec_us_cm`, `tank1_level`, `tank2_level`, `pump_state`, `pump_locked`, `pump_reason`, `reason`, `rssi`, `uptime_s` | ≤ every 60 s + every float/pump change |
| `hydro/env` | Pi I2C sensors + ESP32 raindrop | `air_temp_c`, `humidity`, `light_lux`, `pressure_hpa`, `rain` (0–3), `rain_level`, `rain_pct` | same |
| `hydro/vision` | Vision pipeline | `frame_id`, `image_key` (S3), `hole<N>_stage`, `hole<N>_area_cm2`, `hole<N>_coverage` | one per frame |
| `hydro/status` | Both ESP32 boards | `node` (camera/tank), `status` (online/offline) | on every change |

> The Pi's own I2C sensors are read directly over I2C, not over MQTT. Their values reach MQTT in `hydro/env`.

**Do you use AI in your implementation? If so, how?**
- **Computer vision (OpenCV, on the Pi):** lid detection, HSV segmentation and the per-hole growth stage. Results go to `terrarium/camera/growth`, `hydro/vision` and `terrarium/alerts`.
- **AI service (Google Gemini):** a health caption per frame on `terrarium/camera/ai`, shown on the Grafana dashboard.

### Screenshot of the message queue with at least 3 topics
⬜ **TBD** (`mosquitto_sub -t '#' -v` or MQTT Explorer)

---

## Slide 24: 11. On-premise / cloud server [1 point]

### Explanation
- **Where is the message queue deployed?** **On-premise**, on a **Raspberry Pi 5** (5 V 5 A PSU) on the same LAN as both ESP32 boards. The Pi is the gateway and the server.
- **How do you deploy it?**
  1. **Mosquitto:**
     - `sudo apt install mosquitto mosquitto-clients`
     - copy `raspi/deploy/mosquitto.conf` to `/etc/mosquitto/conf.d/terrarium.conf`: `listener 1883 0.0.0.0`, `allow_anonymous true`, `max_packet_size 1 MB` for JPEGs
  2. **AWS IoT bridge:** a second file in `/etc/mosquitto/conf.d/` (`topic hydro/<x> out 1`, TLS certificates). ⬜ It is only on the Pi; add a copy without keys to `raspi/deploy/` for the slide.
  3. **Database + dashboard:** `cd raspi/docker && docker compose up -d` starts three containers:
     - `farm-db`: TimescaleDB pg17, only on 127.0.0.1:5432
     - `farm-grafana`: Grafana on :3000, with provisioned dashboards
     - `farm-camimg`: nginx on :8081, for the camera image and caption
  4. **Processing service:**
     - `python -m terrarium.main` runs as **systemd** `terrarium.service` (`After=mosquitto.service`, `Restart=on-failure`)
     - secrets live in `/etc/terrarium.env`: DB password, Discord webhook, Gemini key
  5. **Nightly maintenance (cron 03:30):** `python -m terrarium.maintenance` deletes local images older than 2 days, streams a `pg_dump` backup to S3, and warns when disk space is low.
- **What it processes:**
  - receives images and sensor data, reads the I2C sensors
  - runs vision and Gemini
  - raises alerts (Discord)
  - writes TimescaleDB and republishes results
- **Cloud side (AWS `ap-southeast-1`):**
  - AWS IoT Core receives `hydro/*`, and an IoT Rule writes to DynamoDB
  - images and DB backups go to S3 with `boto3` (IAM policy in `raspi/docker/iam-policy.json`)

---

## Slide 25: 12. Time-series database [1 point]

### Explanation ✅
- **Main DB: TimescaleDB** (PostgreSQL 17 + the Timescale extension) on the Pi, in Docker. It is a dedicated time-series database. Schema: `raspi/docker/db/init/`.

**What type of data is stored?**

| Table / view | Content | Rows |
|---|---|---|
| `tank_readings` (hypertable) | TDS, EC, tank levels, rain, pump state/mode/lock/reason/run time, RSSI | every 5 s |
| `weather_readings` (hypertable) | light, air temperature, humidity, pressure | every 5 s |
| `events` (hypertable) | node online/offline and every alert | on change |
| `tank_1h`, `weather_1h`, `pump_1h` (continuous aggregates) | hourly avg/min/max TDS, EC, temperature, light; % of time each tank is HIGH; pump minutes ON and starts | hourly, kept forever |
| `cloud_outbox` | items queued for DynamoDB. Only used by the optional outbox sync (`db.cloud_sync: outbox`); empty with the current MQTT-bridge path | — |

- **Policies:**
  - raw rows are kept 90 days and events 365 days
  - raw chunks are compressed after 7 days (about 10× smaller)
  - the hourly views are refreshed every 30 min
- **Write path:** the receiver buffers rows and writes them in one transaction every 5 s (`db.flush_interval_s`). If the DB is down, rows stay in memory and are written when it comes back.

**How do you query historical data for the dashboard?**
- Grafana's PostgreSQL datasource (read-only role `grafana_ro`) runs SQL over the time range picked in Grafana:
  - **Live:** raw 5 s rows, e.g. `SELECT time, tds_ppm FROM tank_readings WHERE $__timeFilter(time)`
  - **History:** the hourly views, e.g. `SELECT bucket, temp_min, temp_avg, temp_max FROM weather_1h WHERE $__timeFilter(bucket)`
- **Cloud archive:** **AWS DynamoDB** `hydro_readings`, with partition key `topic` and sort key `ts` (Bangkok time, ms). Query by `topic` with `ts BETWEEN`.
- ⬜ Screenshots: a TimescaleDB query result and the DynamoDB items

---

## Slide 26: 13. UI dashboard: real-time and historical data [2 points per rubric PDF]

### Explanation ✅ Grafana (`raspi/docker/grafana/`, generated by `make_dashboards.py`), at `http://<pi>:3000`

**Components and data displayed**

**"Farm - Live"** (home dashboard; refresh 5 s; last 6 h)
- **Now** (stat panels):
  - TDS, EC
  - Tank 1, Tank 2
  - Refill pump
  - Rain
  - Air temperature, Humidity, Light, Pressure
  - "Tank node last seen", "Pi sensors last seen"
  - "Waiting for cloud": counts `cloud_outbox`. With the current MQTT-bridge path it always shows 0, so drop it from the screenshot or say so
- **Camera panel:** the latest frame plus the Gemini caption (nginx `view.html` in an iframe, refreshed automatically)
- **Recent** (5 s data):
  - TDS and EC
  - air temperature and humidity
  - a state timeline of tank levels and the refill pump
  - light
  - rain
  - the alerts and node-status table

**"Farm - History"** (refresh 5 min; default 30 days, any range)
- **Hourly averages** (kept forever):
  - TDS min/avg/max, EC
  - air temperature min/avg/max, humidity and pressure
  - light avg/peak
  - tank level (% of time HIGH)
  - rain peak
  - tank node Wi-Fi signal
  - refill pump (minutes ON, starts)
- A **daily summary** table (Bangkok days)

- **Real-time data source:** TimescaleDB raw rows, written every 5 s, with a 5 s refresh. The camera image and caption come straight from the Pi's files.
- **Historical data source:** the TimescaleDB continuous aggregates.
- ⬜ Screenshots of both dashboards

---

## Hardware and software reference (for the slides)

| Item | Detail | Source |
|---|---|---|
| Gateway / server | Raspberry Pi 5, 5 V 5 A PSU: broker, pipeline, Docker (TimescaleDB, Grafana, nginx), I2C sensors | Diagram, `raspi/` |
| Pi I2C wiring | Bus 1: pin 3 SDA, pin 5 SCL → AHT20+BMP280 (VCC pin 17). Bus 3 (i2c-gpio): pin 16 SDA, pin 18 SCL → BH1750 (VCC pin 1). GND pin 6 | Team, `config.yaml` (`pi_sensors`) |
| Sensor node | ESP32-S3 WROOM-1 N16R8, USB power; TDS IO1, rain AO IO2 / DO IO6, float 1 IO4, float 2 IO5, relay IO21 | Diagram, `Sensor_Node/src/main.cpp` |
| Actuator | IO21 → 0.9 kΩ → C458 NPN → relay HW-307 (12 V coil) → 12 V pump AD20P-1230B; 12 V 1 A PSU; refill tank → planting box | Diagram, `pump_ctrl.h` |
| Pump safety | 5 s LOW confirm, 60 s min off, 2 min max run → lock, > 6 starts/h → lock, stops on source empty | `Sensor_Node/src/main.cpp` |
| Camera node | ESP32-CAM AI-Thinker + OV2640, own 5 V supply, SVGA q12, every 60 s | `Esp32-CAM/src/main.cpp`, `config.yaml` |
| Plants | 6 monitored holes (IDs 1, 2, 4, 5, 6, 7); holes 3 and 8 used for wiring | Team, `config/rois.json` |
| Vision | Lid 54 × 39 cm → 540 × 390 px (10 px/cm); stages empty / growing / ready at 5 / 200 cm²; K=3 | `config.yaml`, `rois.json` |
| AI service | Google Gemini `gemini-flash-lite-latest`, ≤ 1 call / 60 s | `config.yaml` (`ai`) |
| Alerts | Discord webhook, min level info, 120 s dedupe, harvest alerts carry the photo | `config.yaml` (`notify`) |
| Local DB | TimescaleDB pg17 (Docker `farm-db`), 5 s batched writes, 90 d raw / hourly forever | `docker/`, `config.yaml` (`db`) |
| Dashboard | Grafana OSS (:3000) "Farm - Live" + "Farm - History"; nginx camera panel (:8081) | `docker/grafana/` |
| Cloud | MQTT bridge → AWS IoT Core → DynamoDB `hydro_readings` (`topic` + `ts`); S3 `hydro-images-…` (images, backups); `ap-southeast-1` | `config.yaml` (`cloud`) |
| Pi Python packages | paho-mqtt, opencv-python-headless, numpy, pyyaml, scikit-learn, matplotlib, boto3, psycopg, smbus2 | `raspi/requirements.txt` |
| TDS alert band | 400–1000 ppm | `config.yaml` |
| Bill of materials / cost | ⬜ **TBD** | |
