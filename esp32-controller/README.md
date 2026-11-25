# esp32-controller — sensor & actuator node

> Not started yet. This node covers rubric items 1–5 (sensors, I2C, actuator).

Planned responsibilities:
- Read the sensors (water level, water temperature, air temp/humidity, light, pH/EC/TDS …; at least one over **I2C**).
- Drive the **pump** that tops up the nutrient water when the level drops.
- Publish readings to the Mosquitto broker on the Raspberry Pi and listen for actuator commands.

Proposed topics (keep the `terrarium/` prefix so the Pi can subscribe to `terrarium/#`):

| Topic | Dir | Payload |
|---|---|---|
| `terrarium/sensors/<name>` | controller → Pi | `{"value": ..., "unit": "..."}` |
| `terrarium/actuators/pump/cmd` | Pi → controller | `{"on": true, "seconds": 10}` |
| `terrarium/actuators/pump/state` | controller → Pi | `{"on": false}` |
| `terrarium/controller/status` | controller → Pi | `online` / `offline` (retained, LWT) |

Use the same PlatformIO layout as `../esp32-cam` (`platformio.ini`, `src/main.cpp`,
`include/config.h` for WiFi/MQTT credentials, git-ignored).
