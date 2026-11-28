# IoT Term Project: Presentation Content Draft

> Slide-by-slide content for `2110575_IoT_Term_Project_Presentation_Outline (1).pptx`. The slide order matches the pptx (slides 1–26).
> Sources:
> - the hardware wiring diagram `CONTEXT/hydroponic_esp32_devkitc_v4_wiring_relay.png` / `.svg` (**source of truth for hardware**)
> - the code in this repo (source of truth for software)
> - `README.md`, `raspi/README.md`, `CONTEXT/camera-ai-plan.md`
> - the rubric PDF `IoT_Project___Metric_2026_1_07_11_2026.pdf`
>
> **Deadline:** slides and video go on myCourseVille by **Dec 2, 2026, 9:00 a.m.**

**Markers used everywhere in this file**

| Marker | Meaning |
|---|---|
| ✅ | Done; the evidence is in the repo |
| 🔧 **WIRED, NO CODE** | In the wiring diagram, but no firmware or software for it in the repo yet. Points depend on finishing it |
| ⬜ **TBD** | Unknown or not yet measured. Someone has to fill it in (names, photos, results, screenshots) |
| ❌ **NOT DONE / AT RISK** | Not implemented, or the design may not meet the rubric. **Points at risk** |
| 🕒 **PLANNED** | Designed or written down in the plan, but not built |

> ⚠️ **Firmware and wiring don't match.** The wiring diagram uses an **ESP32 WROOM-32 (DevKitC V4)**, but `esp32-controller/Sensor_Node` targets the **ESP32-S3-N16R8**, with different pins:
>
> | Signal | Diagram (WROOM-32) | Current code (S3) |
> |---|---|---|
> | TDS | IO34 | GPIO1 |
> | Float switch 1 | IO25 | GPIO4 |
> | Float switch 2 | IO26 | GPIO5 |
>
> The firmware has to be ported (PlatformIO `board = esp32dev`, new pins) and extended with the raindrop sensor, the I2C sensors and the relay.

---

## Rubric status at a glance

| # | Requirement (pts) | Status | Evidence / gap |
|---|---|---|---|
| 1 | ≥5 different sensor types (1) | 🔧 **7 types wired** | Camera OV2640, TDS, raindrop, float switch (×2 = one type), AHT20, BMP280, BH1750. Firmware exists for 3 of them (camera, TDS, float), and the TDS/float code is for the S3 pins |
| 2 | ≥1 I2C (1) | 🔧 **WIRED, NO CODE** | BH1750 + AHT20/BMP280 combo board on I2C (SDA IO21, SCL IO22) |
| 3 | ≥2 sensors on the Sensor Node (1) | ✅ / 🔧 | ESP32 WROOM-32 sensor node has 6 sensor types. The firmware exists only for TDS + floats, on the S3 |
| 4 | ≥2 sensors on the Gateway (1) | ❌ **AT RISK** | By design the Raspberry Pi 5 is compute only (broker), with nothing wired to it. ⬜ Ask the instructor what counts as the gateway (slide 13) |
| 5 | ≥1 actuator (1) | 🔧 **WIRED, NO CODE** | 12 V pump AD20P-1230B switched by relay HW-307 (IN ← IO23) |
| 6 | Camera (1) | ✅ | ESP32-CAM OV2640 → MQTT (`Esp32-CAM/src/main.cpp`) |
| 7.1 | OpenCV / pretrained method (1) | ✅ | HSV green segmentation → per-hole area → growth stage (`raspi/terrarium/vision.py`, `stage.py`) |
| 7.2 | AI service (1) | ❌ **NOT DONE** | `ai.enabled: false` in `raspi/config/config.yaml`; there is no `ai_service.py` |
| 8 | Image output affects the system (1) | ✅ | Stage-change events, "ready to harvest" alert, published to MQTT (`main.py`, `events.py`) |
| 9.1 | Quantitative eval: **fps and accuracy** (1) | ⬜ **TBD** | Tools exist (`tools/evaluate.py`, `tools/bench_mqtt.py`), but there is no data yet: `sessions.csv` has only the header, no `labels.csv`, and `reports/` is empty |
| 9.2 | Qualitative eval (1) | ⬜ **TBD** | `tools/evaluate.py` writes `reports/gallery/{correct,incorrect}.jpg` once the labels exist |
| 10 | MQTT, ≥3 topics (3) | ✅ | 8 topics in use (see slide 23) |
| 11 | On-premise / cloud server (1) | ✅ | On-premise: Mosquitto + Python pipeline on the Raspberry Pi 5, run by systemd |
| 12 | Time-series DB (1) | ❌ **NOT DONE / AT RISK** | Design: Pi → **AWS DynamoDB**. No upload code yet. DynamoDB is a key-value/NoSQL DB, **not a dedicated time-series DB**, so it must be used with a timestamp sort key (slide 25). ⬜ Check the grader accepts it |
| 13 | Dashboard, real-time + historical (**2**) | ❌ **NOT DONE** | ⬜ Tool TBD |
| 14 | Slides (5) | ⬜ this file | |
| 15 | Video ~5 min (2) | ⬜ **TBD** | |

> Note: the pptx outline says item 13 is worth 1 point, but the rubric PDF says **2**. The PDF also says 9.1 must include **fps and accuracy**.

---

## Slide 1: Title

- **IoT Term Project**, 2110575 IoT Systems and Digital Solutions (2026/1)
- Project name: *Smart Hydroponic Lettuce Box* ⬜ (confirm the final name)
- Group: ⬜ **TBD**
- Members:

| Student ID | Name Surname |
|---|---|
| ⬜ | ⬜ |
| ⬜ | ⬜ |
| ⬜ | ⬜ |
| ⬜ | ⬜ |

---

## Slide 2: Overall Project *(section divider)*

---

## Slide 3: 14.1 Project Objectives and 2–3 SDGs [1 point]

### Explanation

**Setup:** one white foam box, 39 × 54 × 20 cm, holding about 24 L of nutrient water (hydroponic, Kratky / top-up style). The lid has **8 planting holes** with net cups. The crops are 3 lettuce varieties (Green Oak, Cos, Butterhead) grown with AB fertiliser.

**Objectives**
1. Monitor the nutrient solution automatically: TDS/EC and the water level in 2 tanks, with alerts when water is low or TDS goes out of range.
2. Top up water automatically with a 12 V pump switched by a relay.
3. Monitor the growing environment: air temperature, humidity, pressure, light, and rain/water drops.
4. Track the growth stage of each plant from a top-down camera (`empty → seedling → vegetative → mature`) and alert when a plant is ready to harvest.
5. Process data on a local Raspberry Pi and store history in the cloud (AWS DynamoDB) for a dashboard.

**SDGs** *(suggested; the team should confirm)*
- **SDG 2: Zero Hunger.** Low-cost home or community food production.
- **SDG 6: Clean Water and Sanitation.** Hydroponics uses less water. Level sensing and automatic top-up prevent waste and overflow.
- **SDG 12: Responsible Consumption and Production.** Harvest at the right time to reduce waste, and dose nutrients based on TDS.

---

## Slide 4: 14.2 System Architecture: Explanation and Discussion [1 point]

### System Architecture Diagram

![Hardware wiring and system architecture](hydroponic_esp32_devkitc_v4_wiring_relay.png)

*(file: `CONTEXT/hydroponic_esp32_devkitc_v4_wiring_relay.png` / `.svg`)*

Logical view (for a simpler second slide if needed):

```
  SENSE / ACT (ESP32)                         COMPUTE (Raspberry Pi 5, on-premise)      CLOUD (AWS)
 ┌───────────────────────────────┐
 │ ESP32-CAM + OV2640            │ esp32cam/image ─►┌──────────────────────────────┐
 │ (own 5 V supply)              │ ◄─ esp32cam/cmd  │ Mosquitto broker :1883       │
 └───────────────────────────────┘                  │ terrarium.receiver           │
 ┌───────────────────────────────┐                  │ terrarium.main               │       ┌───────────────┐
 │ ESP32 WROOM-32 (DevKitC V4)   │ sensor data ────►│  • vision: HSV → cm² → stage │ ────► │ DynamoDB      │
 │  TDS, raindrop, 2× float      │ ◄─ cmd / pump    │  • alerts, logs              │ Inter-│ (history)     │
 │  AHT20+BMP280, BH1750 (I2C)   │                  │  • ⬜ pump logic?            │ net   └──────┬────────┘
 │  relay HW-307 → 12 V pump     │                  │  • ⬜ DynamoDB uploader      │              │
 └───────────────────────────────┘                  └──────────────────────────────┘       ┌──────▼────────┐
                                                                                          │ ⬜ Dashboard   │
                                                                                          └───────────────┘
```

### Explanation
- **Sense / act layer: two ESP32 boards.** All sensors and the actuator are wired to these. Both publish over Wi-Fi → MQTT.
  - **ESP32 WROOM-32 (DevKitC V4) sensor node**, powered by micro-USB 5 V:
    - **Analog:** TDS (IO34) and raindrop AO (IO35)
    - **Digital:** raindrop DO (IO33), float switch 1 (IO25), float switch 2 (IO26)
    - **I2C bus** (SDA IO21, SCL IO22): BH1750 and the AHT20+BMP280 combo board
    - **Actuator:** relay HW-307 (IN ← IO23) switches the 12 V pump AD20P-1230B from a separate 12 V PSU
  - **ESP32-CAM + OV2640** (2 MP, 24-pin FFC), with its own 5 V supply. It only captures and sends JPEGs; all processing happens on the Pi.
- **Compute layer: Raspberry Pi 5** (5 V 5 A PSU). It only does computing; nothing is wired to it.
  - It runs the **Mosquitto** broker and one Python service (`terrarium.main`, run by systemd).
  - **Receiver:** one MQTT connection for all boards.
  - **Vision pipeline:** OpenCV.
  - **Emitter:** writes every result to JSONL and publishes it back to MQTT.
  - ⬜ **DynamoDB uploader:** not in the repo yet.
- **Storage layer: AWS DynamoDB**, reached over the internet. It holds history for the dashboard.
- **The Pi controls camera timing.** When the camera comes online, the Pi sends `interval:900000`, so the camera captures every 15 min (`capture.interval_s: 900`). The firmware's own default is 5 s.

### Discussion
- **Three layers: sense (ESP32) → compute (Pi) → store (cloud).**
  - The ESP32 boards are cheap I/O.
  - The Pi does the heavy work (vision, alert logic) close to the data, so images never leave the LAN; only small JSON results go to AWS.
  - The cloud makes history reachable from anywhere.
- **Separate power domains.** The 12 V pump runs from its own PSU through a relay, and the ESP32-CAM has its own 5 V supply. This keeps pump current and camera current spikes away from the sensor ESP32.
- **One I2C bus for 3 sensors** (BH1750 + AHT20 + BMP280): only 2 GPIO pins are needed, because each sensor has a different address.
- **Analog sensors on ADC1 pins (IO34, IO35).** ADC1 still works while Wi-Fi is on; ADC2 pins do not.
- **Rule-based vision instead of a trained CNN.** There was only about 1 week, and lettuce takes 30–45 days to grow, so a growth-cycle dataset was impossible. The camera is fixed, top-down, over a white lid, so green leaves segment cleanly and pixels convert to cm².
- **Trade-offs:**
  - MQTT is anonymous on the LAN.
  - The Pi is a single point of failure: if it goes down, nothing reaches AWS. ⬜ Is data buffered on the Pi when the internet is down?
  - With no sensors on the Pi, rubric item 4 is at risk.
- ⬜ Anything else the team wants to discuss

---

## Slide 5: 14.3 Input/Output Explanation [1 point]

### Explanation

| Inputs | Sensor → pin | Format / notes |
|---|---|---|
| Top-down image of the 8 holes | OV2640 → ESP32-CAM | JPEG 800×600 (SVGA, quality 12). Falls back to QVGA 320×240 when there is no PSRAM |
| TDS (ppm), EC (µS/cm) | TDS sensor AO → IO34 (ADC1) | 30-sample median filter, temperature-compensated (fixed 25 °C, settable with `temp <C>`) *(from the existing S3 code)* |
| Rain / water drops | Raindrop AO → IO35 (analog), DO → IO33 (digital threshold) | ⬜ units/threshold TBD |
| Tank 1 / Tank 2 water level | Float switch 1 → IO25, float switch 2 → IO26 | `HIGH` / `LOW`, 50 ms debounce, published at once on any change *(from the existing S3 code)* |
| Air temperature (°C), relative humidity (%) | AHT20 → I2C (IO21/IO22) | ⬜ interval TBD |
| Air pressure (hPa), temperature (°C) | BMP280 → I2C (IO21/IO22) | ⬜ interval TBD |
| Light intensity (lux) | BH1750 → I2C (IO21/IO22) | ⬜ interval TBD |
| Commands | Pi or user → MQTT | Camera: `capture`, `flash_on/off`, `interval:<ms>`. Sensor node: `cal <ppm>`, `temp <C>`, `reset`. ⬜ pump command |

| Outputs | Destination |
|---|---|
| **12 V pump ON/OFF**: IO23 → relay HW-307 IN; relay COM/NO switch 12 V PSU → pump | Tank top-up. ⬜ Control logic TBD (slide 14) |
| Per-hole `area_cm2`, `coverage`, `yellow_ratio`, `stage` | `terrarium/camera/growth`, `logs/growth.jsonl` |
| Annotated image (ROIs, leaf contours, labels like `#3 vegetative 84cm2`) | `data/annotated/<frame_id>.jpg` |
| Stage-change events, per-cycle timings | `logs/events.jsonl` |
| Alerts: harvest ready, camera offline/online, no image received, Tank 1/2 LOW/back to HIGH, TDS < 400 or > 1000 ppm, sensor node offline | `terrarium/alerts`, `logs/alerts.jsonl`, console |
| Sensor history | Local: `data/tank_log.csv`, `logs/tank.jsonl`, `data/tank_latest.json`. Cloud: ⬜ DynamoDB |

---

## Slide 6: 14.4 Strengths and Limitations [1 point]

### Strengths
- **Low cost.** ESP32 boards plus a Pi. Images are processed locally, so only small JSON records go to AWS (⬜ AWS cost TBD).
- **Diverse sensing.** 7 sensor types cover water quality, water level, air environment, light, rain and images.
- **Simple wiring.** 3 I2C sensors share one 2-wire bus.
- **Safe pump switching.** A relay isolates the 12 V pump circuit from the 3.3 V ESP32.
- **Explainable vision.** Area in cm² maps to a stage, needs no training data, and runs fast on the Pi.
- **Stage smoothing.** A stage changes only after K=3 consecutive readings agree, so lighting changes don't cause flicker.
- **Robust connectivity:**
  - LWT `online`/`offline` status
  - auto-reconnect
  - a no-image watchdog alert
  - alerts fire only on state transitions, so there is no spam every 5 s
- **Modular.** One `emit()` writes to logs and MQTT, so the cloud uploader and dashboard just subscribe.
- **Works offline.** `python -m terrarium.main --image ...` and `tools.predict --demo` run without any hardware.

### Limitations
- **Top-down image area only:**
  - upright **Cos** looks smaller than it is
  - **bolting** can't be detected
  - big plants spill into the neighbouring hole's ROI
- **HSV is sensitive to lighting:** glare, shadows, and night or flash images. Pale **Butterhead** may be partly missed.
- **Yellow or brown leaves are not counted as green**, so a sick plant looks smaller.
- **Placeholders:** the stage thresholds and `px_per_cm` are not yet fitted or calibrated.
- **TDS temperature compensation uses a fixed value.** There is no water-temperature sensor; AHT20 and BMP280 measure air, not water.
- **Resistive raindrop sensors corrode** over time when powered continuously.
- **Float switches are binary**, so they report HIGH/LOW, not the actual volume.
- **DynamoDB is not a native time-series DB** (slide 25).
- **No security on the LAN:** MQTT is anonymous, with no TLS.
- **Not built yet:** firmware for the WROOM-32 node (raindrop, I2C sensors, relay), the DynamoDB upload, the dashboard and the AI service.
- ⬜ Add any others the team finds in testing

---

## Slide 7: 14.5 Comparison with Existing Commercial Solutions [1 point]

### Explanation / Table comparison

| Feature | **Our system** | ⬜ Commercial product A | ⬜ Commercial product B |
|---|---|---|---|
| Price | ⬜ (sum the BOM) | ⬜ | ⬜ |
| Plant capacity | 8 holes | ⬜ | ⬜ |
| Water-level sensing | 2 float switches + alert | ⬜ | ⬜ |
| Automatic water top-up | 12 V pump via relay | ⬜ | ⬜ |
| Nutrient sensing | TDS/EC + range alert | ⬜ | ⬜ |
| Air environment sensing | Temperature, humidity, pressure, light, rain | ⬜ | ⬜ |
| Camera / growth tracking | Per-plant growth stage (OpenCV) | ⬜ | ⬜ |
| Processing / storage | Local Pi (vision, alerts) + AWS DynamoDB (history) | ⬜ | ⬜ |
| App / dashboard | ⬜ | ⬜ | ⬜ |
| Open / customisable | Yes | ⬜ | ⬜ |

⬜ **TBD:** pick 2–3 real products (smart garden kits or commercial hydroponic controllers) and fill in verified specs and prices.

---

## Slide 8: 15. Video ~5 min [2 points]

- Video: ⬜ **TBD** (link or file)
- Criteria: Content [1], Quality [1]
- Suggested shot list ⬜ (adjust as needed):
  1. The box, the camera arm, the ESP32 sensor node, and the wiring (show the diagram)
  2. A float switch drops to LOW → the relay clicks → the pump runs → the float returns to HIGH → the pump stops
  3. The I2C sensors reacting: cover the BH1750 (lux drops), breathe on the AHT20 (humidity rises), drip water on the raindrop sensor
  4. `mosquitto_sub -t '#' -v` showing the topics
  5. The camera capturing → annotated image with the stage of each hole
  6. Data arriving in DynamoDB (AWS console)
  7. The dashboard showing real-time and historical data

---

## Slide 9: Part 1: IoT Hardware, Sensor and Actuator Integration *(section divider)*

---

## Slide 10: 1. At least 5 different sensor types [1 point]

| # | Sensor | Board / pin | Short description | Image |
|---|---|---|---|---|
| 1 | **OV2640 camera** (2 MP, 24-pin FFC) | ESP32-CAM | Captures 800×600 JPEGs of the 8 holes from above | ⬜ |
| 2 | **TDS sensor** (analog) | ESP32 WROOM-32, AO → IO34 | Measures dissolved nutrients (ppm) and conductivity (µS/cm). Calibrated with `cal <ppm>` | ⬜ |
| 3 | **Raindrop sensor** (AO + DO) | ESP32 WROOM-32, AO → IO35, DO → IO33 | Detects water drops on its sensing plate: an analog level plus a digital wet/dry output. ⬜ Purpose in this project (rain, leaks or splashes?) | ⬜ |
| 4 | **Float switch** ×2 | ESP32 WROOM-32, IO25 / IO26 | Water level HIGH/LOW for tank 1 and tank 2 | ⬜ |
| 5 | **AHT20** temperature & humidity | ESP32 WROOM-32, I2C (IO21/IO22) | Air temperature (°C) and relative humidity (%) around the plants | ⬜ |
| 6 | **BMP280** barometric pressure | ESP32 WROOM-32, I2C (IO21/IO22) | Air pressure (hPa) and temperature (°C). Same combo board as the AHT20 | ⬜ |
| 7 | **BH1750** ambient light | ESP32 WROOM-32, I2C (IO21/IO22) | Light intensity (lux) reaching the plants | ⬜ |

> **7 types** in total (the two float switches count as one type), so this is above the 5 required. 🔧 Firmware is still needed for the raindrop, AHT20, BMP280 and BH1750 sensors.

---

## Slide 11: 2. At least 1 I2C integration [1 point]

### Data read/write from the sensors over I2C (🔧 WIRED, NO CODE)
- **One I2C bus:** SDA = **IO21**, SCL = **IO22** (the ESP32's default I2C pins), 3V3 and GND.
- **Devices on the bus:**
  - **BH1750:** address 0x23, or 0x5C if its ADDR pin is high
  - **AHT20:** address 0x38, on the AHT20+BMP280 combo board
  - **BMP280:** address 0x76 or 0x77, on the same combo board
- They can share the bus because each has a different address.
- How each one is read:
  - **AHT20:** write a trigger-measurement command, wait about 80 ms, then read the status and data bytes and convert them to °C and %RH.
  - **BMP280:** read the factory calibration registers once at start-up. Then read the raw pressure and temperature registers and apply the compensation formula.
  - **BH1750:** write a mode byte (e.g. continuous high-resolution), then read 2 bytes. lux = raw / 1.2.
- ⬜ Libraries used (e.g. Adafruit AHTX0, Adafruit BMP280, BH1750, all using Arduino `Wire`)
- ⬜ An I2C-scanner Serial Monitor screenshot showing the 3 addresses

### Picture of the sensors that use I2C
⬜ **TBD** (photo, or crop the BH1750 and AHT20+BMP280 part of the wiring diagram)

### Code snapshot: how to read/write over I2C
⬜ **TBD** (no code in the repo yet)

---

## Slide 12: 3. At least 2 sensors on the Sensor Node platform [1 point]

### Explanation
- Board: **ESP32 WROOM-32 (DevKitC V4)**, powered by micro-USB 5 V.
- Sensors (from the wiring diagram):

  | Sensor | Pin |
  |---|---|
  | TDS | IO34 |
  | Raindrop | AO IO35, DO IO33 |
  | Float switch 1 | IO25 |
  | Float switch 2 | IO26 |
  | AHT20 + BMP280 + BH1750 | I2C (IO21/IO22) |

- Actuator: relay → pump on IO23.
- Existing firmware `esp32-controller/Sensor_Node/src/main.cpp` (PlatformIO, Arduino framework; PubSubClient + ArduinoJson) already does TDS and the 2 floats:
  - **TDS:** sampled every 40 ms, median of 30 readings, then temperature compensation × `kValue`. `kValue` is saved in flash.
  - **Floats:** internal pull-up, 50 ms debounce.
  - Publishes `tank/data` every 5 s, and right away on a float change.
  - Accepts the commands `cal <ppm>`, `temp <C>` and `reset` on `tank/cmd`.
  - ⚠️ It is written for the **ESP32-S3** (GPIO1/4/5). ⬜ Port it to the WROOM-32 pins and add the new sensors and the relay.
- Example payload (current format; ⬜ add raindrop/AHT20/BMP280/BH1750 fields; values ⬜ from a real run):
  ```json
  {"tds_ppm": ⬜, "ec_us_cm": ⬜, "tds_v": ⬜, "k_value": ⬜,
   "tank1": {"level": "HIGH", "switch": "CLOSED"},
   "tank2": {"level": "LOW",  "switch": "OPEN"},
   "reason": "interval", "rssi": ⬜, "uptime_s": ⬜}
  ```

### Screenshot of the Sensor Node platform
⬜ **TBD** (Serial Monitor output and a photo of the wired board)

---

## Slide 13: 4. At least 2 sensors on the Gateway platform [1 point]

- Explanation: ❌ **AT RISK.** By design the Raspberry Pi 5 (gateway, MQTT broker) is compute only, with **no sensors wired to it**. Every sensor is on an ESP32.
- If the instructor counts the Raspberry Pi as the "Gateway platform", this point is lost.
- ⬜ **Ask the instructor:**
  - Does the ESP32-CAM + OV2640 count?
  - Or must 2 sensors be wired to the Pi?
- ⬜ Explanation and screenshot of the gateway platform: fill in after the answer.

---

## Slide 14: 5. At least 1 actuator [1 point]

### Explanation
- Actuator: **12 V water pump AD20P-1230B**, which tops up the nutrient tank.
- Driver: **relay module HW-307** (12 V coil).
- Wiring (from the diagram):
  - Relay **IN ← ESP32 IO23**.
  - Relay **DC+** ← 12 V PSU +, **DC−** ← GND. The GND is shared with the ESP32.
  - Relay **COM** ← 12 V PSU +, and **NO** → pump +. Pump − → PSU −.
  - So the pump runs only while the relay is energised. Because it is wired to **NO**, the pump stays off if the ESP32 resets.
- 🔧 No firmware yet. Suggested control logic (⬜ confirm what is built):
  - float switch reads `LOW` → pump ON
  - float reads `HIGH` again, or a safety time limit runs out → pump OFF
  - manual on/off over MQTT
- ⬜ Where the decision is made: on the ESP32 itself, or on the Pi (Pi reads the floats → sends a pump command)?
- ⬜ Pump command/state topics. `esp32-controller/README.md` proposed `terrarium/actuators/pump/cmd` and `/state`.
- ⬜ Check whether relay IN is active-high or active-low, and whether it triggers reliably from 3.3 V logic.

### Image and short description of the actuator
⬜ **TBD** (photos of the pump and relay, flow rate)

---

## Slide 15: Part 2: IoT Application Design *(section divider)*

---

## Slide 16: 6. Camera module to capture data [1 point]

- **ESP32-CAM (AI-Thinker) + OV2640** (2 MP, 24-pin FFC), with its own 5 V supply. It is mounted on an arm looking straight down at the lid.
- Firmware: `Esp32-CAM/src/main.cpp`
  - SVGA 800×600 JPEG at quality 12, with the frame buffer in PSRAM
  - Publishes the raw JPEG bytes to `esp32cam/image` using a streaming publish
  - The flash LED (GPIO4) is off by default because it causes glare on wet leaves
- The Pi saves every frame as `data/raw/img_YYYYMMDD_HHMMSS_mmm.jpg`.
- Show data sample: ⬜ **TBD** (a raw image and its annotated version)

---

## Slide 17: 7.1 OpenCV / pretrained-model method [1 point]

### List and explain: image feature extraction with OpenCV (`raspi/terrarium/vision.py`, `stage.py`)
1. **Calibration** (`tools/calibrate.py`): a photo with a ruler gives `px_per_cm` and the 8 hole ROIs (`config/rois.json`). The current `rois.json` holds ⬜ **placeholder** values (`px_per_cm: 10`).
2. **Pre-processing:** 5×5 Gaussian blur, then BGR → HSV.
3. **Green mask:** `inRange` H 30–90, S ≥ 40, V ≥ 40 (OpenCV H is 0–179). Then morphological open (3) and close (5).
   **Yellow mask:** H 15–30, used as a stress hint. Tuned with `tools/tune_hsv.py`.
4. **Per-hole features** inside each circular ROI:
   - `area_cm2 = green_px / px_per_cm²`
   - `coverage = green_px / roi_px`
   - `yellow_ratio`
5. **Stage classification:** `area < t0 → empty`, `< t1 → seedling`, `< t2 → vegetative`, otherwise `mature`.
   - `t0 < t1 < t2` are fitted by grid search on labelled data (`tools/fit_thresholds.py`), with a train/test split by plant ID so neighbouring frames can't leak.
   - Current values `[1, 15, 100] cm²` are ⬜ **placeholders** until fitted.
6. **Temporal smoothing:** the stage changes only after K=3 consecutive readings agree.
7. **Annotated output:** ROI circles, leaf contours, and labels like `#3 vegetative 84cm2`.

---

## Slide 18: 7.2 At least one AI service [1 point]

- List and explain: ❌ **NOT DONE** (`ai.enabled: false`, `provider: none`)
- 🕒 Plan (`CONTEXT/camera-ai-plan.md` §5):
  - Send the annotated image and the per-hole measurements to a vision LLM API, once a day and on every stage change.
  - Get strict JSON back per hole: `health`, `issues`, `bolting`, `caption`.
  - Publish to `terrarium/camera/ai` and raise an alert when the result is `stressed` or `bolting`.
- Provider / model: ⬜ **TBD** (the project already uses AWS, so an AWS vision service is one option)

---

## Slide 19: 8. Image output affects system behaviour [1 point]

### Explanation (`raspi/terrarium/main.py`, `events.py`)
- **Every cycle:** per-hole measurements and stage go to `logs/growth.jsonl` and are **published** to `terrarium/camera/growth`.
- **Stage change** (after smoothing): a `stage_change` event goes to `logs/events.jsonl`.
- **Reaches `mature`:** the alert **"Hole #N ready to harvest"** goes to `terrarium/alerts`, `logs/alerts.jsonl`, and the console.
- **No image within 2×interval + timeout:** a "No camera image" warning alert.
- An annotated image is saved for each frame.
- ⬜ Growth results stored in DynamoDB (once the uploader exists)
- 🕒 Notification channel: `notify()` only logs to the console for now. A Telegram or LINE bot is planned. ⬜
- ⬜ Screenshot of an alert

---

## Slide 20: 9.1 Quantitative evaluation (fps and accuracy) [1 point]

### Explanation
- **Number of test data:** ⬜ **TBD** (number of labelled crops and plants; test split = 40% of plant IDs)
- **Evaluation metrics** (`python -m tools.evaluate` → `reports/metrics.md`):

| Metric | Value |
|---|---|
| Accuracy (test split) | ⬜ |
| Within-one-stage accuracy | ⬜ |
| Per-class precision / recall / F1 (empty, seedling, vegetative, mature) | ⬜ |
| Confusion matrix | ⬜ `reports/confusion_matrix.png` |
| Processing time per frame (8 holes) / processing FPS | ⬜ ms / ⬜ FPS |

- **FPS / latency** (`python -m tools.bench_mqtt -n 100` and `--burst -n 30` → `reports/bench_mqtt*.json`):

| Measure | Mean | p95 |
|---|---|---|
| Command → image received | ⬜ | ⬜ |
| Processing | ⬜ | ⬜ |
| End-to-end | ⬜ | ⬜ |
| Burst throughput (images/s, KB/image) | ⬜ | — |

- Hardware during the test: Raspberry Pi 5, ESP32-CAM AI-Thinker, frame size SVGA

---

## Slide 21: 9.2 Qualitative evaluation [1 point]

`tools/evaluate.py` → `reports/gallery/correct.jpg` and `incorrect.jpg`

### Successful cases
⬜ **TBD** (images)

### Unsuccessful cases
⬜ **TBD** (images and their cause). Failure causes expected from the plan:
- Cos grows upright, so it gets classified a stage too low
- A large plant spills into the neighbouring ROI
- Yellow or brown leaves aren't counted, so the plant looks smaller
- Glare, shadows, night or flash images
- Pale Butterhead is partly missed by the HSV range

---

## Slide 22: Part 3: IoT Systems, System Implementation *(section divider)*

---

## Slide 23: 10. Message queue (MQTT) with ≥3 topics [3 points]

### Explanation

**What are your topics? What is the data source and purpose of each?**

| Topic | Direction | Data source | Payload | Purpose |
|---|---|---|---|---|
| `esp32cam/image` | Camera → Pi | ESP32-CAM OV2640 | Raw JPEG bytes | The image used for growth-stage analysis |
| `esp32cam/status` | Camera → Pi | ESP32-CAM | `online` / `offline` (retained, LWT) | Detect when the camera drops off; the Pi then pushes its capture interval |
| `esp32cam/cmd` | Pi → Camera | Pi / user | `capture`, `flash_on`, `flash_off`, `interval:<ms>` | Remote control of capture timing and the flash |
| `tank/data` | Sensor node → Pi | ESP32: TDS + 2 float switches (⬜ + raindrop, AHT20, BMP280, BH1750?) | JSON (see slide 12) | Nutrient, water-level and environment monitoring, logging, alerts |
| `tank/status` | Sensor node → Pi | ESP32 sensor node | `online` / `offline` (retained, LWT) | "Sensor node offline" alert |
| `tank/cmd` | Pi → Sensor node | Pi / user | `cal <ppm>`, `temp <C>`, `reset` | Remote TDS calibration |
| `terrarium/camera/growth` | Pi → (cloud/dashboard) | Vision pipeline | JSON per hole: `area_cm2`, `coverage`, `yellow_ratio`, `stage` | Growth history |
| `terrarium/alerts` | Pi → (cloud/dashboard) | Vision + tank logic | JSON `{level, hole, message}` | Harvest ready, camera/node offline, water LOW, TDS out of range |
| `terrarium/camera/ai` | Pi → (cloud/dashboard) | 🕒 AI service | — | 🕒 PLANNED |
| ⬜ e.g. `env/data` (or merged into `tank/data`) | Sensor node → Pi | AHT20, BMP280, BH1750, raindrop | ⬜ JSON `{temp_c, humidity, pressure_hpa, lux, rain}` | Air-environment monitoring |
| ⬜ e.g. `pump/cmd`, `pump/state` | Pi ↔ Sensor node | Relay + 12 V pump | ⬜ `{"on": true, "seconds": 10}` / `{"on": false}` | Pump control and state |

**Do you use AI in your implementation? If so, how?**
- Yes, computer vision runs on the Pi. Images from `esp32cam/image` are segmented with OpenCV HSV to get a growth stage, and the result is published to `terrarium/camera/growth` and `terrarium/alerts`. It is classical image processing, not a neural network.
- The AI service (an LLM-vision health caption) is ❌ not built yet (slide 18).

### Screenshot of the message queue with at least 3 topics
⬜ **TBD** (`mosquitto_sub -t '#' -v` or MQTT Explorer)

---

## Slide 24: 11. On-premise / cloud server [1 point]

### Explanation
- **Where is the message queue deployed?** **On-premise**, on a **Raspberry Pi 5** (5 V 5 A PSU) on the same LAN as both ESP32 boards. The Pi is the compute server; nothing is wired to it.
- **How do you deploy it?**
  1. Install with `sudo apt install mosquitto mosquitto-clients`.
  2. Copy `raspi/deploy/mosquitto.conf` to `/etc/mosquitto/conf.d/terrarium.conf`. It sets `listener 1883 0.0.0.0` and `allow_anonymous true` (a password file is optional), and allows `max_packet_size 1 MB` for JPEGs.
  3. The processing service `python -m terrarium.main` runs as **systemd** `terrarium.service` (`After=mosquitto.service`, `Restart=on-failure`).
  4. It processes the data: it receives images and sensor data, runs vision, logs, raises alerts, and republishes results.
- The Pi then forwards sensor data and results over the internet to **AWS DynamoDB** (slide 25). ⬜ Uploader not in the repo yet.

---

## Slide 25: 12. Time-series database [1 point]

- ❌ **NOT DONE.** Design: Raspberry Pi → internet → **AWS DynamoDB** (from the wiring diagram).
  - ⬜ Upload method TBD (e.g. `boto3` `put_item` / `batch_write_item` from the Pi, or AWS IoT Core rules)
  - ⬜ AWS region and credentials handling TBD. Keep the keys out of git.
- ⚠️ **DynamoDB is a key-value/NoSQL database, not a dedicated time-series DB.** To use it for time-series data, design the table around time:
  - **Partition key** = data source (e.g. `device_id` or `sensor#hole`)
  - **Sort key** = timestamp `ts` (ISO 8601 or epoch ms)
  - Historical query = `Query` on the partition key with `ts BETWEEN start AND end`, sorted by time
  - Optional TTL to expire old raw readings
  - ⬜ Check with the instructor that this counts as a "time-series database"
- Today the data is only on the Pi, as files:
  - `logs/growth.jsonl`
  - `logs/tank.jsonl`
  - `logs/events.jsonl`
  - `logs/alerts.jsonl`
  - `data/tank_log.csv`

  The payloads already have `ts`, `hole` and numeric fields, so they map straight onto items.
- **What type of data is stored?** ⬜ (when built):
  - per-hole growth
  - TDS/EC and tank levels
  - air temperature, humidity, pressure, lux and rain
  - pump on/off
  - alerts
- **How do you query historical data for the dashboard?** ⬜ **TBD** (see the query pattern above)

---

## Slide 26: 13. UI dashboard: real-time and historical data [2 points per rubric PDF]

- ❌ **NOT DONE.** ⬜ Dashboard tool TBD. History would come from DynamoDB.
- ⬜ Where real-time data comes from: the latest DynamoDB items, or live MQTT from the Pi?
- **Components of your dashboard:** ⬜ **TBD**
- **What data is displayed?** ⬜ **TBD.** Candidates:
  - **real time:**
    - latest image (`data/latest.jpg`)
    - TDS/EC, tank levels
    - temperature, humidity, pressure, lux, rain
    - pump state
    - stage per hole
    - active alerts
  - **historical:**
    - TDS trend
    - temperature, humidity and light trends
    - pump run history
    - growth curves (cm² over time per hole)
    - alert log
- Screenshot: ⬜

---

## Hardware and software reference (for the slides)

| Item | Detail | Source |
|---|---|---|
| Gateway / compute | Raspberry Pi 5, 5 V 5 A PSU, MQTT broker. Compute only, nothing wired to it | Wiring diagram |
| Cloud DB | AWS DynamoDB, reached over the internet | Wiring diagram |
| Sensor node | ESP32 WROOM-32 (DevKitC V4), micro-USB 5 V | Wiring diagram |
| Sensor node firmware | Exists for the **ESP32-S3-N16R8** only (TDS + 2 floats). ⬜ Port it to the WROOM-32 | `esp32-controller/Sensor_Node/` |
| Camera node | ESP32-CAM AI-Thinker + OV2640 (2 MP, 24-pin FFC), own 5 V supply; PlatformIO `esp32cam`, `huge_app.csv` | Wiring diagram, `Esp32-CAM/platformio.ini` |
| Analog sensors | TDS → IO34, raindrop AO → IO35 (both ADC1) | Wiring diagram |
| Digital inputs | Raindrop DO → IO33, float 1 → IO25, float 2 → IO26 | Wiring diagram |
| I2C bus | SDA IO21, SCL IO22: BH1750, AHT20+BMP280 combo | Wiring diagram |
| Actuator | Relay HW-307 (12 V coil, IN ← IO23) → 12 V pump AD20P-1230B, from a separate 12 V PSU | Wiring diagram |
| Sensor power | All sensors on 3V3, common GND | Wiring diagram |
| Broker | Mosquitto, port 1883 | `raspi/deploy/mosquitto.conf` |
| Pi software | Python, paho-mqtt ≥2.0, opencv-python-headless ≥4.8, numpy, pyyaml, scikit-learn, matplotlib | `raspi/requirements.txt` |
| Capture interval | 900 s set by the Pi (firmware default 5 s) | `raspi/config/config.yaml` |
| Sensor publish interval | 5 s, plus on float change (current S3 code) | `Sensor_Node/src/main.cpp` |
| TDS alert band | 400–1000 ppm | `raspi/config/config.yaml` |
| Bill of materials / cost | ⬜ **TBD** | |
