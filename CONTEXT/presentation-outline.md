# IoT Term Project: Presentation Content Draft

> Slide-by-slide content for `2110575_IoT_Term_Project_Presentation_Outline (1).pptx`. The slide order matches the pptx (slides 1–26).
> Sources:
> - the hardware wiring diagram `CONTEXT/hydroponic_esp32s3_final_wiring_pi_pin6.png` / `.svg` (**source of truth for hardware**)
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

> ✅ **Firmware and wiring now match.** The diagram uses the **ESP32-S3 WROOM-1** (`esp32-controller/Sensor_Node`, PlatformIO `esp32-s3-devkitc-1`, N16R8), with the same pins as the code: TDS IO1, raindrop AO IO2 / DO IO6, float 1 IO4, float 2 IO5.
> The I2C sensors (BH1750, AHT20+BMP280) were **moved to the Raspberry Pi 5** and are read there with `smbus2` (`raspi/terrarium/receiver.py`).
> 🔧 The only part still without code is the **relay / pump on IO21**.

---

## Rubric status at a glance

| # | Requirement (pts) | Status | Evidence / gap |
|---|---|---|---|
| 1 | ≥5 different sensor types (1) | ✅ **7 types** | Camera OV2640, TDS, raindrop, float switch (×2 = one type), AHT20, BMP280, BH1750. All have code |
| 2 | ≥1 I2C (1) | ✅ | BH1750 + AHT20/BMP280 combo board on the **Pi's** I2C bus 1 (pin 3 SDA, pin 5 SCL). Drivers in `raspi/terrarium/receiver.py` (`smbus2`) |
| 3 | ≥2 sensors on the Sensor Node (1) | ✅ | ESP32-S3 sensor node: TDS, raindrop (AO + DO), 2 float switches (`Sensor_Node/src/main.cpp`) |
| 4 | ≥2 sensors on the Gateway (1) | ✅ | Raspberry Pi 5 (gateway + broker) reads BH1750, AHT20 and BMP280 directly over I2C |
| 5 | ≥1 actuator (1) | 🔧 **WIRED, NO CODE** | 12 V pump AD20P-1230B, switched by relay HW-307 (active LOW). Relay IN is driven by an NPN transistor C458 from IO21 through a 0.9 kΩ resistor |
| 6 | Camera (1) | ✅ | ESP32-CAM OV2640 → MQTT (`Esp32-CAM/src/main.cpp`) |
| 7.1 | OpenCV / pretrained method (1) | ✅ | HSV green segmentation → per-hole area → growth stage (`raspi/terrarium/vision.py`, `stage.py`) |
| 7.2 | AI service (1) | ❌ **NOT DONE** | `ai.enabled: false` in `raspi/config/config.yaml`; there is no `ai_service.py` |
| 8 | Image output affects the system (1) | ✅ | Stage-change events, "ready to harvest" alert, published to MQTT (`main.py`, `events.py`) |
| 9.1 | Quantitative eval: **fps and accuracy** (1) | ⬜ **TBD** | Tools exist (`tools/evaluate.py`, `tools/bench_mqtt.py`), but there is no data yet: `sessions.csv` has only the header, no `labels.csv`, and `reports/` is empty |
| 9.2 | Qualitative eval (1) | ⬜ **TBD** | `tools/evaluate.py` writes `reports/gallery/{correct,incorrect}.jpg` once the labels exist |
| 10 | MQTT, ≥3 topics (3) | ✅ | 8 local topics + 4 `hydro/*` cloud topics (see slide 23) |
| 11 | On-premise / cloud server (1) | ✅ | On-premise: Mosquitto + Python pipeline on the Raspberry Pi 5, run by systemd. Cloud: AWS IoT Core → DynamoDB, images in S3 |
| 12 | Time-series DB (1) | ✅ code / ⚠️ | Pi publishes `hydro/*` → Mosquitto bridge → AWS IoT Core → IoT Rule → **DynamoDB** (partition key `topic`, sort key `ts`). The bridge config lives on the Pi, not in the repo. DynamoDB is **not a dedicated time-series DB** (slide 25). ⬜ Check the grader accepts it |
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
5. Process data on a local Raspberry Pi and store history in the cloud (AWS DynamoDB, images in S3) for a dashboard.

**SDGs** *(suggested; the team should confirm)*
- **SDG 2: Zero Hunger.** Low-cost home or community food production.
- **SDG 6: Clean Water and Sanitation.** Hydroponics uses less water. Level sensing and automatic top-up prevent waste and overflow.
- **SDG 12: Responsible Consumption and Production.** Harvest at the right time to reduce waste, and dose nutrients based on TDS.

---

## Slide 4: 14.2 System Architecture: Explanation and Discussion [1 point]

### System Architecture Diagram

![Hardware wiring and system architecture](hydroponic_esp32s3_final_wiring_pi_pin6.png)

*(file: `CONTEXT/hydroponic_esp32s3_final_wiring_pi_pin6.png` / `.svg`)*

Logical view (for a simpler second slide if needed):

```
  SENSE / ACT (ESP32)                     GATEWAY + COMPUTE (Raspberry Pi 5, on-premise)     CLOUD (AWS)
 ┌───────────────────────────────┐
 │ ESP32-CAM + OV2640            │ esp32cam/image ─►┌──────────────────────────────┐
 │ (own 5 V supply)              │ ◄─ esp32cam/cmd  │ Mosquitto broker :1883       │
 └───────────────────────────────┘                  │ terrarium.receiver           │  hydro/*  ┌──────────────┐
 ┌───────────────────────────────┐                  │ terrarium.main               │ ────────► │ AWS IoT Core │
 │ ESP32-S3 WROOM-1 sensor node  │ tank/data ──────►│  • vision: HSV → cm² → stage │  bridge   │  → DynamoDB  │
 │  TDS, raindrop, 2× float      │ ◄─ tank/cmd      │  • alerts, logs              │           └──────┬───────┘
 │  IO21 → C458 → relay → pump   │                  │  • ⬜ pump logic?            │  boto3    ┌──────▼───────┐
 └───────────────────────────────┘                  │ I2C bus 1 (pins 1/3/5/6):    │ ────────► │ S3 (images)  │
                                                    │  BH1750, AHT20+BMP280        │           └──────┬───────┘
                                                    └──────────────────────────────┘           ┌──────▼───────┐
                                                                                               │ ⬜ Dashboard  │
                                                                                               └──────────────┘
```

### Explanation
- **Sense / act layer: two ESP32 boards.** They publish over Wi-Fi → MQTT.
  - **ESP32-S3 WROOM-1 sensor node** (N16R8), powered over USB:
    - **Analog (ADC1):** TDS AO (IO1) and raindrop AO (IO2)
    - **Digital:** raindrop DO (IO6), float switch 1 (IO4), float switch 2 (IO5)
    - **Actuator:** IO21 → 0.9 kΩ → NPN transistor C458 → relay HW-307 IN (12 V coil, active LOW). The relay switches the 12 V pump AD20P-1230B from a separate 12 V 1 A PSU
    - All sensors on 3V3, common GND
  - **ESP32-CAM + OV2640** (2 MP, 24-pin FFC), with its own 5 V supply. It only captures and sends JPEGs; all processing happens on the Pi.
- **Gateway + compute layer: Raspberry Pi 5** (5 V 5 A PSU).
  - **Its own sensors on I2C bus 1:** BH1750 and the AHT20+BMP280 combo board share 4 wires: pin 1 3V3, pin 3 SDA (GPIO2), pin 5 SCL (GPIO3), pin 6 GND. Read every 5 s in a background thread and merged into each tank reading.
  - It runs the **Mosquitto** broker and one Python service (`terrarium.main`, run by systemd).
  - **Receiver:** one MQTT connection for both boards, plus the I2C reader.
  - **Vision pipeline:** OpenCV.
  - **Emitter:** writes every result to JSONL and publishes it back to MQTT.
- **Cloud layer: AWS.**
  - The Pi publishes DynamoDB items on `hydro/*`. A Mosquitto bridge forwards them to **AWS IoT Core**, and an IoT Rule (`SELECT * FROM 'hydro/+'`) writes them to **DynamoDB**.
  - Images go straight to **S3** with `boto3` (at most every 30 s). The `hydro/vision` item stores the S3 key.
- **The Pi controls camera timing.** When the camera comes online, the Pi sends `interval:60000`, so the camera captures every 60 s (`capture.interval_s: 60`). The firmware's own default is 5 s.

### Discussion
- **Three layers: sense (ESP32) → gateway/compute (Pi) → store (cloud).**
  - The ESP32 boards are cheap I/O.
  - The Pi does the heavy work (vision, alert logic) close to the data. Only small JSON items go to DynamoDB, and images are rate-limited to S3.
  - The cloud makes history reachable from anywhere.
- **I2C sensors on the Pi, not the ESP32.** The Pi is next to the box anyway, so it reads the air sensors itself. This also gives the gateway its own sensors (rubric item 4) and frees ESP32 pins.
- **One I2C bus for 3 sensors** (BH1750 + AHT20 + BMP280): only 2 signal pins, because each sensor has a different address.
- **Analog sensors on ADC1 pins (IO1, IO2).** ADC1 still works while Wi-Fi is on; ADC2 pins do not.
- **Transistor relay driver.** The relay has a 12 V coil and is active LOW. The C458 lets the 3.3 V IO21 pull relay IN to GND, so the ESP32 never touches 12 V.
- **Separate power domains.** The 12 V pump runs from its own PSU through the relay, and the ESP32-CAM has its own 5 V supply. This keeps pump current and camera current spikes away from the sensor ESP32.
- **Rule-based vision instead of a trained CNN.** There was only about 1 week, and lettuce takes 30–45 days to grow, so a growth-cycle dataset was impossible. The camera is fixed, top-down, over a white lid, so green leaves segment cleanly and pixels convert to cm².
- **Trade-offs:**
  - MQTT is anonymous on the LAN.
  - The Pi is a single point of failure: if it goes down, nothing reaches AWS. ⬜ Is data buffered on the Pi when the internet is down? (Local CSV/JSONL logs keep everything.)
- ⬜ Anything else the team wants to discuss

---

## Slide 5: 14.3 Input/Output Explanation [1 point]

### Explanation

| Inputs | Sensor → pin | Format / notes |
|---|---|---|
| Top-down image of the 8 holes | OV2640 → ESP32-CAM | JPEG 800×600 (SVGA, quality 12). Falls back to QVGA 320×240 when there is no PSRAM |
| TDS (ppm), EC (µS/cm) | TDS sensor AO → ESP32-S3 IO1 (ADC1) | 30-sample median filter, temperature-compensated (fixed 25 °C, settable with `temp <C>`) |
| Rain / water drops | Raindrop AO → IO2 (analog), DO → IO6 (digital threshold) | `rain_mv`, `rain_pct` (0–100 from dry/wet calibration), `rain_do` WET/DRY, level `DRY / LIGHT / RAIN / HEAVY` |
| Tank 1 / Tank 2 water level | Float switch 1 → IO4, float switch 2 → IO5 | `HIGH` / `LOW`, 50 ms debounce, published at once on any change |
| Air temperature (°C), relative humidity (%) | AHT20 → Pi I2C (address 0x38) | Read by the Pi every 5 s |
| Air pressure (hPa) | BMP280 → Pi I2C (0x77 or 0x76) | Read by the Pi every 5 s |
| Light intensity (lux) | BH1750 → Pi I2C (0x23 or 0x5C) | Read by the Pi every 5 s |
| Commands | Pi or user → MQTT | Camera: `capture`, `flash_on/off`, `interval:<ms>`. Sensor node: `cal <ppm>`, `temp <C>`, `reset`. ⬜ pump command |

| Outputs | Destination |
|---|---|
| **12 V pump ON/OFF**: IO21 HIGH → C458 on → relay IN pulled LOW → relay COM/NO close → 12 V to pump | Tank top-up. 🔧 Control logic TBD (slide 14) |
| Per-hole `area_cm2`, `coverage`, `yellow_ratio`, `stage` | `terrarium/camera/growth`, `logs/growth.jsonl`, DynamoDB `hydro/vision` |
| Annotated image (ROIs, leaf contours, labels like `#3 vegetative 84cm2`) | `data/annotated/<frame_id>.jpg` |
| Raw image | `data/raw/`, S3 `vision/<frame_id>.jpg` |
| Stage-change events, per-cycle timings | `logs/events.jsonl` |
| Alerts: harvest ready, camera offline/online, no image received, Tank 1/2 LOW/back to HIGH, TDS < 400 or > 1000 ppm, sensor node offline | `terrarium/alerts`, `logs/alerts.jsonl`, console |
| Sensor history | Local: `data/tank_log.csv`, `logs/tank.jsonl`, `data/tank_latest.json`. Cloud: DynamoDB `hydro/water`, `hydro/env` (at most every 60 s + every float change) |

---

## Slide 6: 14.4 Strengths and Limitations [1 point]

### Strengths
- **Low cost.** ESP32 boards plus a Pi. Images are processed locally, so only small JSON items go to DynamoDB and images are rate-limited to S3 (⬜ AWS cost TBD).
- **Diverse sensing.** 7 sensor types cover water quality, water level, air environment, light, rain and images.
- **Simple wiring.** 3 I2C sensors share one 4-wire bus on the Pi.
- **Safe pump switching.** A transistor and a relay isolate the 12 V pump circuit from the 3.3 V ESP32.
- **Explainable vision.** Area in cm² maps to a stage, needs no training data, and runs fast on the Pi.
- **Stage smoothing.** A stage changes only after K=3 consecutive readings agree, so lighting changes don't cause flicker.
- **Robust connectivity:**
  - LWT `online`/`offline` status
  - auto-reconnect
  - a no-image watchdog alert
  - alerts fire only on state transitions, so there is no spam every 5 s
  - an I2C sensor that fails is dropped and retried on the next read, so one bad sensor doesn't stop the rest
- **Modular.** One `emit()` writes to logs and MQTT, so the cloud bridge and dashboard just subscribe.
- **Works offline.** `python -m terrarium.main --image ...` and `tools.predict --demo` run without any hardware.

### Limitations
- **Top-down image area only:**
  - upright **Cos** looks smaller than it is
  - **bolting** can't be detected
  - big plants spill into the neighbouring hole's ROI
- **HSV is sensitive to lighting:** glare, shadows, and night or flash images. Pale **Butterhead** may be partly missed.
- **Yellow or brown leaves are not counted as green**, so a sick plant looks smaller.
- **Placeholders:** the stage thresholds are not yet fitted.
- **TDS temperature compensation uses a fixed value.** There is no water-temperature sensor; AHT20 and BMP280 measure air, not water.
- **Resistive raindrop sensors corrode** over time when powered continuously.
- **Float switches are binary**, so they report HIGH/LOW, not the actual volume.
- **DynamoDB is not a native time-series DB** (slide 25).
- **No security on the LAN:** MQTT is anonymous, with no TLS (the AWS IoT bridge itself uses TLS certificates).
- **Not built yet:** relay/pump firmware, the dashboard and the AI service.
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
| Processing / storage | Local Pi (vision, alerts) + AWS DynamoDB (history) + S3 (images) | ⬜ | ⬜ |
| App / dashboard | ⬜ | ⬜ | ⬜ |
| Open / customisable | Yes | ⬜ | ⬜ |

⬜ **TBD:** pick 2–3 real products (smart garden kits or commercial hydroponic controllers) and fill in verified specs and prices.

---

## Slide 8: 15. Video ~5 min [2 points]

- Video: ⬜ **TBD** (link or file)
- Criteria: Content [1], Quality [1]
- Suggested shot list ⬜ (adjust as needed):
  1. The box, the camera arm, the ESP32-S3 sensor node, the Pi with its I2C sensors, and the wiring (show the diagram)
  2. A float switch drops to LOW → the relay clicks → the pump runs → the float returns to HIGH → the pump stops
  3. The I2C sensors on the Pi reacting: cover the BH1750 (lux drops), breathe on the AHT20 (humidity rises). Drip water on the raindrop sensor
  4. `mosquitto_sub -t '#' -v` showing the topics
  5. The camera capturing → annotated image with the stage of each hole
  6. Data arriving in DynamoDB and images in S3 (AWS console)
  7. The dashboard showing real-time and historical data

---

## Slide 9: Part 1: IoT Hardware, Sensor and Actuator Integration *(section divider)*

---

## Slide 10: 1. At least 5 different sensor types [1 point]

| # | Sensor | Board / pin | Short description | Image |
|---|---|---|---|---|
| 1 | **OV2640 camera** (2 MP, 24-pin FFC) | ESP32-CAM | Captures 800×600 JPEGs of the 8 holes from above | ⬜ |
| 2 | **TDS sensor** (analog) | ESP32-S3, AO → IO1 | Measures dissolved nutrients (ppm) and conductivity (µS/cm). Calibrated with `cal <ppm>` | ⬜ |
| 3 | **Raindrop sensor** (AO + DO) | ESP32-S3, AO → IO2, DO → IO6 | Detects water drops on its sensing plate: an analog level (DRY/LIGHT/RAIN/HEAVY) plus a digital wet/dry output. ⬜ Purpose in this project (rain, leaks or splashes?) | ⬜ |
| 4 | **Float switch** ×2 | ESP32-S3, IO4 / IO5 | Water level HIGH/LOW for tank 1 and tank 2 | ⬜ |
| 5 | **AHT20** temperature & humidity | Raspberry Pi 5, I2C (pin 3 SDA / pin 5 SCL) | Air temperature (°C) and relative humidity (%) around the plants | ⬜ |
| 6 | **BMP280** barometric pressure | Raspberry Pi 5, I2C | Air pressure (hPa). Same combo board as the AHT20 | ⬜ |
| 7 | **BH1750** ambient light | Raspberry Pi 5, I2C | Light intensity (lux) reaching the plants | ⬜ |

> **7 types** in total (the two float switches count as one type), so this is above the 5 required. All 7 have code.

---

## Slide 11: 2. At least 1 I2C integration [1 point]

### Data read/write from the sensors over I2C ✅
- **One I2C bus on the Raspberry Pi 5** (bus 1): pin 1 **3V3**, pin 3 **SDA** (GPIO2), pin 5 **SCL** (GPIO3), pin 6 **GND**. Both boards share the same 4 wires.
- One-time setup: `sudo raspi-config nonint do_i2c 0` and `sudo apt install python3-smbus2 i2c-tools`.
- **Devices on the bus** (`i2cdetect -y 1` → `23`, `38`, `77`):
  - **BH1750:** address 0x23, or 0x5C if its ADDR pin is high
  - **AHT20:** address 0x38, on the AHT20+BMP280 combo board
  - **BMP280:** address 0x77 or 0x76, on the same combo board (checked by chip ID 0x58)
- They can share the bus because each has a different address.
- How each one is read (`raspi/terrarium/receiver.py`, plain `smbus2`, no extra libraries):
  - **AHT20:** if not calibrated, send init `0xBE 0x08 0x00`. Write the trigger command `0xAC 0x33 0x00`, wait until the busy bit clears, then read 6 bytes and convert them to °C and %RH.
  - **BMP280:** read the 24-byte factory calibration block from `0x88` once at start-up and set the mode (`0xF4`, `0xF5`). Then read 6 raw bytes from `0xF7` and apply the compensation formula.
  - **BH1750:** power on (`0x01`), set continuous high-resolution mode (`0x10`), then read 2 bytes. lux = raw / 1.2.
- A background thread reads all three every 5 s (`pi_sensors.interval_s`). A sensor that fails is dropped and retried on the next read.
- ⬜ Screenshot of `i2cdetect -y 1` showing the 3 addresses

### Picture of the sensors that use I2C
⬜ **TBD** (photo, or crop the BH1750, AHT20+BMP280 and Pi header part of the wiring diagram)

### Code snapshot: how to read/write over I2C
`raspi/terrarium/receiver.py`: the `BH1750`, `AHT20`, `BMP280` and `PiSensors` classes. ⬜ Pick a short excerpt (e.g. `BH1750.read_lux` and `AHT20.read`)

---

## Slide 12: 3. At least 2 sensors on the Sensor Node platform [1 point]

### Explanation
- Board: **ESP32-S3 WROOM-1 (N16R8)**, powered over USB.
- Sensors (from the wiring diagram, same pins as the code):

  | Sensor | Pin |
  |---|---|
  | TDS | IO1 (ADC1) |
  | Raindrop | AO IO2 (ADC1), DO IO6 |
  | Float switch 1 | IO4 |
  | Float switch 2 | IO5 |

- Actuator: IO21 → C458 transistor → relay → pump (🔧 no code yet).
- Firmware `esp32-controller/Sensor_Node/src/main.cpp` (PlatformIO, Arduino framework; PubSubClient + ArduinoJson):
  - **TDS:** sampled every 40 ms, median of 30 readings, then temperature compensation × `kValue`. `kValue` is saved in flash.
  - **Floats:** internal pull-up, 50 ms debounce.
  - **Raindrop:** average of 10 analog reads, mapped from dry/wet calibration (`RAIN_DRY_MV`, `RAIN_WET_MV`) to 0–100 %, plus the DO pin.
  - Publishes `tank/data` every 5 s, and right away on a float change.
  - Accepts the commands `cal <ppm>`, `temp <C>` and `reset` on `tank/cmd`.
- Example payload (values ⬜ from a real run):
  ```json
  {"tds_ppm": ⬜, "ec_us_cm": ⬜, "tds_v": ⬜, "k_value": ⬜,
   "tank1": {"level": "HIGH", "switch": "CLOSED"},
   "tank2": {"level": "LOW",  "switch": "OPEN"},
   "rain_pct": ⬜, "rain_mv": ⬜, "rain_do": "DRY", "rain": "DRY",
   "reason": "interval", "rssi": ⬜, "uptime_s": ⬜}
  ```

### Screenshot of the Sensor Node platform
⬜ **TBD** (Serial Monitor output and a photo of the wired board)

---

## Slide 13: 4. At least 2 sensors on the Gateway platform [1 point]

### Explanation
- Gateway: **Raspberry Pi 5**. It runs the Mosquitto broker and the Python pipeline, and it has **3 sensors of its own** on I2C bus 1:
  - **BH1750:** light (lux)
  - **AHT20:** air temperature and humidity
  - **BMP280:** air pressure
- Wiring: pin 1 3V3, pin 3 SDA, pin 5 SCL, pin 6 GND (see slide 11).
- The Pi reads them every 5 s and merges the latest reading into each tank row from the ESP32 (`data/tank_log.csv`, `logs/tank.jsonl`). They go to the cloud as `hydro/env`. If the ESP32 sends nothing for a while, the Pi still sends its own readings, so environment data keeps flowing.

### Screenshot of the gateway platform
⬜ **TBD** (photo of the Pi with the sensors, and the `[WEATHER] Light … lux | …` console line)

---

## Slide 14: 5. At least 1 actuator [1 point]

### Explanation
- Actuator: **12 V water pump AD20P-1230B**, which tops up the nutrient tank.
- Driver: **relay module HW-307** (12 V coil, **active LOW**), driven by an **NPN transistor C458**.
- Wiring (from the diagram):
  - ESP32-S3 **IO21 → 0.9 kΩ → C458 base**. Collector → relay **IN**, emitter → GND.
  - IO21 HIGH → the transistor turns on → relay IN is pulled LOW → the relay energises. The 3.3 V pin never sees 12 V.
  - Relay **VCC** ← 12 V PSU +, **GND** ← common GND (shared with the ESP32).
  - Relay **COM** ← 12 V PSU +, and **NO** → pump +. Pump − → PSU −.
  - 12 V PSU is rated 1 A.
  - Because the pump is on **NO**, it stays off while the relay is not energised (e.g. when the ESP32 resets and IO21 floats LOW).
- 🔧 No firmware yet. Suggested control logic (⬜ confirm what is built):
  - float switch reads `LOW` → pump ON
  - float reads `HIGH` again, or a safety time limit runs out → pump OFF
  - manual on/off over MQTT
- ⬜ Where the decision is made: on the ESP32 itself, or on the Pi (Pi reads the floats → sends a pump command)?
- ⬜ Pump command/state topics. `esp32-controller/README.md` proposed `terrarium/actuators/pump/cmd` and `/state`.

### Image and short description of the actuator
⬜ **TBD** (photos of the pump, relay and transistor; flow rate)

---

## Slide 15: Part 2: IoT Application Design *(section divider)*

---

## Slide 16: 6. Camera module to capture data [1 point]

- **ESP32-CAM (AI-Thinker) + OV2640** (2 MP, 24-pin FFC), with its own 5 V supply. It is mounted on an arm looking straight down at the lid.
- Firmware: `Esp32-CAM/src/main.cpp`
  - SVGA 800×600 JPEG at quality 12, with the frame buffer in PSRAM
  - Publishes the raw JPEG bytes to `esp32cam/image` using a streaming publish
  - The flash LED (GPIO4) is off by default because it causes glare on wet leaves
- The Pi saves every frame as `data/raw/img_YYYYMMDD_HHMMSS_mmm.jpg` and uploads it to S3 (at most every 30 s).
- Show data sample: ⬜ **TBD** (a raw image and its annotated version)

---

## Slide 17: 7.1 OpenCV / pretrained-model method [1 point]

### List and explain: image feature extraction with OpenCV (`raspi/terrarium/vision.py`, `stage.py`)
1. **Calibration** (`tools/calibrate.py`): a photo with a ruler gives `px_per_cm` and the 8 hole ROIs (`config/rois.json`). ⬜ Confirm `rois.json` is calibrated on the final camera position.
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
- Provider / model: ⬜ **TBD** (the project already uses AWS and images are already in S3, so an AWS vision service is one option)

---

## Slide 19: 8. Image output affects system behaviour [1 point]

### Explanation (`raspi/terrarium/main.py`, `events.py`)
- **Every cycle:** per-hole measurements and stage go to `logs/growth.jsonl`, are **published** to `terrarium/camera/growth`, and one `hydro/vision` item per frame goes to DynamoDB (`hole<N>_stage`, `hole<N>_area_cm2`, `hole<N>_coverage`, S3 `image_key`).
- **Stage change** (after smoothing): a `stage_change` event goes to `logs/events.jsonl`.
- **Reaches `mature`:** the alert **"Hole #N ready to harvest"** goes to `terrarium/alerts`, `logs/alerts.jsonl`, and the console.
- **No image within 2×interval + timeout:** a "No camera image" warning alert.
- An annotated image is saved for each frame.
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

Local broker (Mosquitto on the Pi):

| Topic | Direction | Data source | Payload | Purpose |
|---|---|---|---|---|
| `esp32cam/image` | Camera → Pi | ESP32-CAM OV2640 | Raw JPEG bytes | The image used for growth-stage analysis |
| `esp32cam/status` | Camera → Pi | ESP32-CAM | `online` / `offline` (retained, LWT) | Detect when the camera drops off; the Pi then pushes its capture interval |
| `esp32cam/cmd` | Pi → Camera | Pi / user | `capture`, `flash_on`, `flash_off`, `interval:<ms>` | Remote control of capture timing and the flash |
| `tank/data` | Sensor node → Pi | ESP32-S3: TDS, 2 float switches, raindrop | JSON (see slide 12) | Nutrient, water-level and rain monitoring, logging, alerts |
| `tank/status` | Sensor node → Pi | ESP32-S3 sensor node | `online` / `offline` (retained, LWT) | "Sensor node offline" alert |
| `tank/cmd` | Pi → Sensor node | Pi / user | `cal <ppm>`, `temp <C>`, `reset` | Remote TDS calibration |
| `terrarium/camera/growth` | Pi → subscribers | Vision pipeline | JSON per hole: `area_cm2`, `coverage`, `yellow_ratio`, `stage` | Growth history |
| `terrarium/alerts` | Pi → subscribers | Vision + tank logic | JSON `{level, hole, message}` | Harvest ready, camera/node offline, water LOW, TDS out of range |
| `terrarium/camera/ai` | Pi → subscribers | 🕒 AI service | — | 🕒 PLANNED |
| ⬜ e.g. `pump/cmd`, `pump/state` | Pi ↔ Sensor node | Relay + 12 V pump | ⬜ `{"on": true, "seconds": 10}` / `{"on": false}` | Pump control and state |

Cloud topics (bridged to AWS IoT Core → DynamoDB; every item is `{topic, ts, device, node, ...fields}`):

| Topic | Data source | Fields | Timing |
|---|---|---|---|
| `hydro/water` | ESP32-S3 tank reading | `tds_ppm`, `ec_us_cm`, `tank1_level`, `tank2_level`, `reason`, `rssi`, `uptime_s` | at most every 60 s + every float change |
| `hydro/env` | Pi I2C sensors + ESP32 raindrop | `air_temp_c`, `humidity`, `light_lux`, `pressure_hpa`, `rain` (0–3), `rain_level`, `rain_pct` | same as `hydro/water` |
| `hydro/vision` | Vision pipeline | `frame_id`, `image_key` (S3), `hole<N>_stage`, `hole<N>_area_cm2`, `hole<N>_coverage` | one per frame |
| `hydro/status` | Both ESP32 boards | `node` (camera/tank), `status` (online/offline) | on every change |

> The Pi's own I2C sensors are read directly over I2C, not over MQTT. Their values reach MQTT in `hydro/env`.

**Do you use AI in your implementation? If so, how?**
- Yes, computer vision runs on the Pi. Images from `esp32cam/image` are segmented with OpenCV HSV to get a growth stage, and the result is published to `terrarium/camera/growth`, `hydro/vision` and `terrarium/alerts`. It is classical image processing, not a neural network.
- The AI service (an LLM-vision health caption) is ❌ not built yet (slide 18).

### Screenshot of the message queue with at least 3 topics
⬜ **TBD** (`mosquitto_sub -t '#' -v` or MQTT Explorer)

---

## Slide 24: 11. On-premise / cloud server [1 point]

### Explanation
- **Where is the message queue deployed?** **On-premise**, on a **Raspberry Pi 5** (5 V 5 A PSU) on the same LAN as both ESP32 boards. The Pi is the gateway, the compute server, and the host of the I2C air sensors.
- **How do you deploy it?**
  1. Install with `sudo apt install mosquitto mosquitto-clients`.
  2. Copy `raspi/deploy/mosquitto.conf` to `/etc/mosquitto/conf.d/terrarium.conf`. It sets `listener 1883 0.0.0.0` and `allow_anonymous true` (a password file is optional), and allows `max_packet_size 1 MB` for JPEGs.
  3. Add a Mosquitto **bridge** to AWS IoT Core (`topic hydro/<x> out 1`, TLS certificates) in `/etc/mosquitto/conf.d`. ⬜ This file is only on the Pi; add a copy (without keys) to `raspi/deploy/` for the slide.
  4. The processing service `python -m terrarium.main` runs as **systemd** `terrarium.service` (`After=mosquitto.service`, `Restart=on-failure`).
  5. It processes the data: it receives images and sensor data, reads the I2C sensors, runs vision, logs, raises alerts, and republishes results.
- **Cloud side (AWS, `ap-southeast-1`):** AWS IoT Core receives `hydro/*`, an IoT Rule writes to DynamoDB, and images go to S3 with `boto3` (credentials from `aws configure`, IAM user with `s3:PutObject` on `vision/*`).

---

## Slide 25: 12. Time-series database [1 point]

- ✅ **Built.** Raspberry Pi → `hydro/*` → Mosquitto bridge → **AWS IoT Core** → IoT Rule `SELECT * FROM 'hydro/+'` → **AWS DynamoDB**.
  - Every item is also logged locally to `logs/cloud.jsonl`.
  - Images are stored in **S3** (`s3://hydro-images-…/vision/<frame_id>.jpg`); the `hydro/vision` item keeps the key.
- ⚠️ **DynamoDB is a key-value/NoSQL database, not a dedicated time-series DB.** The table is designed around time so it works as one:
  - **Partition key** = `topic` (`hydro/water`, `hydro/env`, `hydro/vision`, `hydro/status`)
  - **Sort key** = `ts`, e.g. `"2026-11-26T20:25:50.264"` (Bangkok time). The Pi keeps `(topic, ts)` unique.
  - Historical query = `Query` on `topic` with `ts BETWEEN start AND end`, sorted by time
  - Optional TTL to expire old raw readings
  - ⬜ Check with the instructor that this counts as a "time-series database"
- **What type of data is stored?**
  - `hydro/water`: TDS/EC and tank levels
  - `hydro/env`: air temperature, humidity, pressure, lux and rain
  - `hydro/vision`: per-hole growth stage, area and coverage, plus the S3 image key
  - `hydro/status`: boards going online/offline
  - ⬜ pump on/off (once the pump firmware exists)
- **How do you query historical data for the dashboard?** ⬜ **TBD** (see the query pattern above)
- ⬜ Screenshot of the DynamoDB table items

---

## Slide 26: 13. UI dashboard: real-time and historical data [2 points per rubric PDF]

- ❌ **NOT DONE.** ⬜ Dashboard tool TBD. History would come from DynamoDB, images from S3.
- ⬜ Where real-time data comes from: the latest DynamoDB items, or live MQTT from the Pi?
- **Components of your dashboard:** ⬜ **TBD**
- **What data is displayed?** ⬜ **TBD.** Candidates:
  - **real time:**
    - latest image (`data/latest.jpg` or the newest S3 object)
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
| Gateway / compute | Raspberry Pi 5, 5 V 5 A PSU, MQTT broker, I2C air sensors | Wiring diagram |
| Pi I2C header | Pin 1 3V3, pin 3 SDA (GPIO2), pin 5 SCL (GPIO3), pin 6 GND | Wiring diagram, `receiver.py` |
| Pi I2C sensors | BH1750 (0x23/0x5C), AHT20 (0x38), BMP280 (0x77/0x76); read every 5 s with `smbus2` | Wiring diagram, `receiver.py` |
| Cloud | AWS IoT Core → DynamoDB (`topic` + `ts`), images in S3, region `ap-southeast-1` | `raspi/config/config.yaml` |
| Sensor node | ESP32-S3 WROOM-1 (N16R8), USB power | Wiring diagram |
| Sensor node firmware | TDS + 2 floats + raindrop, matches the diagram pins. 🔧 Relay not yet in firmware | `esp32-controller/Sensor_Node/` |
| Camera node | ESP32-CAM AI-Thinker + OV2640 (2 MP, 24-pin FFC), own 5 V supply; PlatformIO `esp32cam`, `huge_app.csv` | Wiring diagram, `Esp32-CAM/platformio.ini` |
| Analog sensors | TDS → IO1, raindrop AO → IO2 (both ADC1) | Wiring diagram |
| Digital inputs | Raindrop DO → IO6, float 1 → IO4, float 2 → IO5 | Wiring diagram |
| Actuator | IO21 → 0.9 kΩ → C458 NPN → relay HW-307 IN (12 V coil, active LOW) → 12 V pump AD20P-1230B, from a separate 12 V 1 A PSU | Wiring diagram |
| Sensor power | All sensors on 3V3, common GND | Wiring diagram |
| Broker | Mosquitto, port 1883 | `raspi/deploy/mosquitto.conf` |
| Pi software | Python, paho-mqtt ≥2.0, opencv-python-headless ≥4.8, numpy, pyyaml, scikit-learn, matplotlib, boto3. `smbus2` comes from apt (`python3-smbus2`) | `raspi/requirements.txt`, `receiver.py` |
| Capture interval | 60 s set by the Pi (firmware default 5 s) | `raspi/config/config.yaml` |
| Sensor publish interval | 5 s, plus on float change | `Sensor_Node/src/main.cpp` |
| Cloud intervals | Water/env at most every 60 s (+ float changes); images at most every 30 s | `raspi/config/config.yaml` |
| TDS alert band | 400–1000 ppm | `raspi/config/config.yaml` |
| Bill of materials / cost | ⬜ **TBD** | |
