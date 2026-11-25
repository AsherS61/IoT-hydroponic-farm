# IoT-hydroponic-farm

Smart hydroponic lettuce box (2110575 IoT Systems and Digital Solutions, 2026/1).
An ESP32-CAM photographs the 8 planting holes from above, the Raspberry Pi classifies each
plant's growth stage, and an ESP32 controller handles the sensors and the water pump.

## Repo layout
| Folder | Device | Role |
|---|---|---|
| [`raspi/`](raspi/) | Raspberry Pi | Mosquitto broker, vision model (OpenCV), training/evaluation tools, results → MQTT |
| [`esp32-cam/`](esp32-cam/) | ESP32-CAM (OV2640) | PlatformIO firmware: captures a JPEG on command and publishes it over MQTT |
| [`esp32-controller/`](esp32-controller/) | ESP32 | Sensors + pump (not started) |
| `CONTEXT/` | — | Design notes / plan |

## Architecture
```
ESP32-CAM ──image/meta/status──►┐
          ◄──────── cmd ────────┤   Mosquitto        ┌─ vision: HSV mask → cm² per hole → stage
                                ├─ (on the Pi) ─────►│─ logs/*.jsonl
ESP32 controller ──sensors────►┤                    └─ publish growth / alerts
                 ◄──pump cmd────┘                       (later: InfluxDB → Grafana)
```

## MQTT topics
| Topic | From → To | Purpose |
|---|---|---|
| `terrarium/camera/cmd` | Pi → cam | Request a capture (`capture` / `burst`) |
| `terrarium/camera/image` | cam → Pi | Raw JPEG bytes |
| `terrarium/camera/meta` | cam → Pi | Frame id, size, capture time, RSSI |
| `terrarium/camera/status` | cam → Pi | online/offline (LWT) |
| `terrarium/camera/growth` | Pi → dashboard | Per-hole area, coverage, stage |
| `terrarium/camera/ai` | Pi → dashboard | AI service result (planned) |
| `terrarium/alerts` | Pi → dashboard | Harvest ready, camera offline |
| `terrarium/sensors/*`, `terrarium/actuators/pump/*` | controller ↔ Pi | Planned, see `esp32-controller/` |

Start with [`raspi/README.md`](raspi/README.md) for setup and the training workflow.
