/*
 * Tank + Weather Monitor - ESP32-S3-N16R8
 *   - 2 float switches (one per water tank)
 *   - 1 analog TDS/EC sensor (DFRobot Gravity style)
 *   - BH1750 light sensor (I2C)
 *   - AHT20+BMP280 combo (I2C): air temperature, humidity, pressure
 *   - Rain sensor (AO + DO)
 *   - Sends all data to a Raspberry Pi MQTT broker (Mosquitto) on the local network
 *   - Prints every payload it sends to the Serial Monitor
 *
 * Wiring (power all sensors from 3V3):
 *   Tank 1 float : wire 1 -> GPIO 4,  wire 2 -> GND
 *   Tank 2 float : wire 1 -> GPIO 5,  wire 2 -> GND
 *   TDS module   : VCC -> 3V3, GND -> GND, A -> GPIO 1
 *   Rain module  : VCC -> 3V3, GND -> GND, AO -> GPIO 2, DO -> GPIO 6
 *   I2C bus      : SDA -> GPIO 8, SCL -> GPIO 9 (BH1750 and AHT20+BMP280 share these)
 *
 * A missing I2C sensor is sent as null; everything else keeps working.
 *
 * MQTT topics:
 *   tank/data    <- JSON with all readings (every PUBLISH_INTERVAL_MS, and right away when a float changes)
 *   tank/status  <- "online" / "offline" (retained, offline is sent automatically if ESP32 drops)
 *   tank/cmd     -> send commands here, same as Serial: "cal 707", "temp 28", "reset"
 *
 * Serial commands: cal <ppm> | temp <C> | reset
 *   The calibration factor (kValue) is saved to flash and survives restarts.
 */

#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <Wire.h>
#include <BH1750.h>
#include <Adafruit_AHTX0.h>
#include <Adafruit_BMP280.h>
#include <stdarg.h>

// ======================= CONFIG - EDIT THIS =======================
const char *WIFI_SSID     = "YOUR_WIFI_NAME";
const char *WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

const char *MQTT_HOST     = "192.168.1.100";   // Raspberry Pi IP address
const uint16_t MQTT_PORT  = 1883;
const char *MQTT_USER     = "";                // leave "" if broker has no login
const char *MQTT_PASS     = "";

const char *TOPIC_DATA    = "tank/data";
const char *TOPIC_STATUS  = "tank/status";
const char *TOPIC_CMD     = "tank/cmd";

const unsigned long PUBLISH_INTERVAL_MS = 5000;  // send data every 5 s
// =================================================================

// ---------- Pins ----------
#define FLOAT1_PIN   4
#define FLOAT2_PIN   5
#define TDS_PIN      1        // ADC1 (works while WiFi is on; ADC2 pins do not)
#define RAIN_AO      2        // ADC1
#define RAIN_DO      6
#define I2C_SDA      8
#define I2C_SCL      9

// ---------- Rain calibration ----------
// Read "rain_mv" with the plate DRY, then WET, and put the numbers here.
int RAIN_DRY_MV = 3200;
int RAIN_WET_MV = 800;

// ---------- Weather sensors ----------
BH1750          lightMeter;
Adafruit_AHTX0  aht;
Adafruit_BMP280 bmp;
bool hasBH1750 = false, hasAHT = false, hasBMP = false;

// ---------- Float settings ----------
#define DEBOUNCE_MS  50
// true  = switch CLOSED means water HIGH. Set per tank to match how each float is mounted.
const bool TANK1_CLOSED_IS_HIGH = true;
const bool TANK2_CLOSED_IS_HIGH = true;

// ---------- TDS settings ----------
#define SAMPLE_COUNT 30
#define TDS_FACTOR   0.5f
float waterTempC = 25.0f;     // used for compensation only, NOT sent over MQTT
float kValue     = 1.0f;      // calibration factor (loaded from flash)
int   samples[SAMPLE_COUNT];
int   sampleIndex = 0;

// ---------- Globals ----------
WiFiClient   wifiClient;
PubSubClient mqtt(wifiClient);
Preferences  prefs;
String       clientId;

// ================= Logging to both USB ports =================
void logf(const char *fmt, ...) {
  char buf[800];
  va_list args;
  va_start(args, fmt);
  vsnprintf(buf, sizeof(buf), fmt, args);
  va_end(args);
  Serial.print(buf);
  Serial0.print(buf);
}

// ======================= Float switch =======================
struct FloatSwitch {
  const char *name;
  uint8_t pin;
  bool closedIsHigh;
  int lastRaw;
  int stable;
  unsigned long lastChange;
  unsigned long changes;

  void begin() {
    pinMode(pin, INPUT_PULLUP);
    stable = lastRaw = digitalRead(pin);
    lastChange = millis();
    changes = 0;
  }
  // returns true when the debounced state changed
  bool update() {
    int raw = digitalRead(pin);
    if (raw != lastRaw) { lastRaw = raw; lastChange = millis(); }
    if (millis() - lastChange > DEBOUNCE_MS && raw != stable) {
      stable = raw;
      changes++;
      return true;
    }
    return false;
  }
  bool isClosed()    const { return stable == LOW; }
  bool isWaterHigh() const { return closedIsHigh ? isClosed() : !isClosed(); }
};

FloatSwitch tank1 = {"tank1", FLOAT1_PIN, TANK1_CLOSED_IS_HIGH};
FloatSwitch tank2 = {"tank2", FLOAT2_PIN, TANK2_CLOSED_IS_HIGH};

// ======================= TDS =======================
int medianOf(const int *arr, int n) {
  int tmp[SAMPLE_COUNT];
  memcpy(tmp, arr, n * sizeof(int));
  for (int i = 0; i < n - 1; i++)
    for (int j = 0; j < n - 1 - i; j++)
      if (tmp[j] > tmp[j + 1]) { int t = tmp[j]; tmp[j] = tmp[j + 1]; tmp[j + 1] = t; }
  return (n & 1) ? tmp[n / 2] : (tmp[n / 2] + tmp[n / 2 - 1]) / 2;
}

float readTdsVoltage() { return medianOf(samples, SAMPLE_COUNT) / 1000.0f; }

float voltageToTds(float v) {
  float coef = 1.0f + 0.02f * (waterTempC - 25.0f);
  float vc = v / coef;
  float ec = (133.42f * vc * vc * vc - 255.86f * vc * vc + 857.39f * vc) * kValue;
  return ec * TDS_FACTOR;
}

// ======================= Commands (Serial + MQTT) =======================
void handleCommand(String cmd) {
  cmd.trim();
  cmd.toLowerCase();

  if (cmd.startsWith("cal")) {
    float target = cmd.substring(3).toFloat();
    if (target <= 0) { logf(">> Usage: cal 707\r\n"); return; }
    float oldK = kValue;
    kValue = 1.0f;
    float raw = voltageToTds(readTdsVoltage());
    if (raw < 1.0f) { kValue = oldK; logf(">> Probe reads ~0. Is it in the solution?\r\n"); return; }
    kValue = target / raw;
    prefs.putFloat("kValue", kValue);
    logf(">> Calibrated: kValue = %.3f (target %.0f ppm) - saved\r\n", kValue, target);
  }
  else if (cmd.startsWith("temp")) {
    float t = cmd.substring(4).toFloat();
    if (t > 0 && t < 60) { waterTempC = t; logf(">> Water temp = %.1f C\r\n", waterTempC); }
    else logf(">> Usage: temp 28.5\r\n");
  }
  else if (cmd == "reset") {
    kValue = 1.0f;
    prefs.putFloat("kValue", kValue);
    logf(">> Calibration reset, kValue = 1.0 - saved\r\n");
  }
  else if (cmd.length()) {
    logf(">> Commands: cal <ppm> | temp <C> | reset\r\n");
  }
}

String cmdBuf;
void pollSerial(Stream &s) {
  while (s.available()) {
    char c = s.read();
    if (c == '\n' || c == '\r') { if (cmdBuf.length()) handleCommand(cmdBuf); cmdBuf = ""; }
    else if (cmdBuf.length() < 64) cmdBuf += c;
  }
}

void mqttCallback(char *topic, byte *payload, unsigned int len) {
  String msg;
  for (unsigned int i = 0; i < len; i++) msg += (char)payload[i];
  logf("[MQTT RX] %s: %s\r\n", topic, msg.c_str());
  handleCommand(msg);
}

// ======================= WiFi / MQTT =======================
void connectWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  logf("[WiFi] Connecting to %s", WIFI_SSID);
  unsigned long t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) { delay(500); logf("."); }
  if (WiFi.status() == WL_CONNECTED)
    logf("\r\n[WiFi] Connected, IP: %s, RSSI: %d dBm\r\n", WiFi.localIP().toString().c_str(), WiFi.RSSI());
  else
    logf("\r\n[WiFi] Not connected yet, will keep retrying in background\r\n");
}

void maintainMqtt() {
  static unsigned long lastTry = 0;
  if (WiFi.status() != WL_CONNECTED || mqtt.connected()) return;
  if (millis() - lastTry < 5000) return;       // retry every 5 s, don't block sensors
  lastTry = millis();

  logf("[MQTT] Connecting to %s:%u ... ", MQTT_HOST, MQTT_PORT);
  bool ok = (strlen(MQTT_USER) > 0)
    ? mqtt.connect(clientId.c_str(), MQTT_USER, MQTT_PASS, TOPIC_STATUS, 1, true, "offline")
    : mqtt.connect(clientId.c_str(), nullptr, nullptr, TOPIC_STATUS, 1, true, "offline");

  if (ok) {
    logf("OK (client id: %s)\r\n", clientId.c_str());
    mqtt.publish(TOPIC_STATUS, "online", true);
    mqtt.subscribe(TOPIC_CMD);
  } else {
    logf("FAILED, state=%d\r\n", mqtt.state());
  }
}

// ======================= Publish =======================
void publishData(const char *reason) {
  float v   = readTdsVoltage();
  float tds = voltageToTds(v);
  float ec  = tds / TDS_FACTOR;

  JsonDocument doc;
  doc["tds_ppm"]  = round(tds * 10) / 10.0;
  doc["ec_us_cm"] = round(ec * 10) / 10.0;
  doc["tds_v"]    = round(v * 1000) / 1000.0;
  doc["k_value"]  = round(kValue * 1000) / 1000.0;

  JsonObject t1 = doc["tank1"].to<JsonObject>();
  t1["level"]  = tank1.isWaterHigh() ? "HIGH" : "LOW";
  t1["switch"] = tank1.isClosed() ? "CLOSED" : "OPEN";

  JsonObject t2 = doc["tank2"].to<JsonObject>();
  t2["level"]  = tank2.isWaterHigh() ? "HIGH" : "LOW";
  t2["switch"] = tank2.isClosed() ? "CLOSED" : "OPEN";

  // --- Light ---
  if (hasBH1750) {
    float lux = lightMeter.readLightLevel();
    if (lux >= 0) doc["light_lux"] = round(lux * 10) / 10.0;
    else          doc["light_lux"] = nullptr;
  } else doc["light_lux"] = nullptr;

  // --- Air temperature / humidity (AHT20) ---
  sensors_event_t hum, temp;
  if (hasAHT && aht.getEvent(&hum, &temp)) {
    doc["air_temp_c"]   = round(temp.temperature * 10) / 10.0;
    doc["humidity_pct"] = round(hum.relative_humidity * 10) / 10.0;
  } else {
    doc["air_temp_c"]   = nullptr;
    doc["humidity_pct"] = nullptr;
  }

  // --- Pressure (BMP280) ---
  if (hasBMP) doc["pressure_hpa"] = round(bmp.readPressure() / 10.0) / 10.0;  // Pa -> hPa, 1 decimal
  else        doc["pressure_hpa"] = nullptr;

  // --- Rain ---
  long sum = 0;
  for (int i = 0; i < 10; i++) { sum += analogReadMilliVolts(RAIN_AO); delay(2); }
  int rainMv  = sum / 10;
  int rainPct = constrain(map(rainMv, RAIN_DRY_MV, RAIN_WET_MV, 0, 100), 0, 100);
  doc["rain_pct"] = rainPct;
  doc["rain_mv"]  = rainMv;
  doc["rain_do"]  = digitalRead(RAIN_DO) == LOW ? "WET" : "DRY";
  doc["rain"]     = rainPct < 10 ? "DRY" : rainPct < 40 ? "LIGHT" : rainPct < 70 ? "RAIN" : "HEAVY";

  doc["reason"]   = reason;               // "interval" or "tank1_change" / "tank2_change"
  doc["rssi"]     = WiFi.RSSI();
  doc["uptime_s"] = millis() / 1000;

  char payload[640];
  size_t n = serializeJson(doc, payload, sizeof(payload));

  bool sent = mqtt.connected() && mqtt.publish(TOPIC_DATA, (const uint8_t *)payload, n, false);

  logf("%s %s %s\r\n", sent ? "[MQTT SENT]" : "[NOT SENT - offline]", TOPIC_DATA, payload);
}

// ======================= Setup / Loop =======================
void setup() {
  Serial.begin(115200);
  Serial0.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) delay(10);

  logf("\r\n=== Tank Monitor - ESP32-S3-N16R8 ===\r\n");

  prefs.begin("tankmon", false);
  kValue = prefs.getFloat("kValue", 1.0f);
  logf("Loaded kValue = %.3f\r\n", kValue);

  tank1.begin();
  tank2.begin();

  analogReadResolution(12);
  analogSetPinAttenuation(TDS_PIN, ADC_11db);
  for (int i = 0; i < SAMPLE_COUNT; i++) { samples[i] = analogReadMilliVolts(TDS_PIN); delay(10); }

  // --- Rain sensor ---
  analogSetPinAttenuation(RAIN_AO, ADC_11db);
  pinMode(RAIN_DO, INPUT);

  // --- I2C sensors ---
  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.setClock(100000);
  hasBH1750 = lightMeter.begin(BH1750::CONTINUOUS_HIGH_RES_MODE, 0x23, &Wire) ||
              lightMeter.begin(BH1750::CONTINUOUS_HIGH_RES_MODE, 0x5C, &Wire);
  hasAHT = aht.begin(&Wire);
  hasBMP = bmp.begin(0x77) || bmp.begin(0x76);
  if (hasBMP) {
    bmp.setSampling(Adafruit_BMP280::MODE_NORMAL,
                    Adafruit_BMP280::SAMPLING_X2,
                    Adafruit_BMP280::SAMPLING_X16,
                    Adafruit_BMP280::FILTER_X16,
                    Adafruit_BMP280::STANDBY_MS_500);
  }
  logf("BH1750: %s | AHT20: %s | BMP280: %s\r\n",
       hasBH1750 ? "OK" : "NOT FOUND", hasAHT ? "OK" : "NOT FOUND", hasBMP ? "OK" : "NOT FOUND");

  clientId = "esp32-tank-" + String((uint32_t)ESP.getEfuseMac(), HEX);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(mqttCallback);
  mqtt.setBufferSize(1024);
  mqtt.setSocketTimeout(3);
  mqtt.setKeepAlive(15);

  connectWiFi();
  maintainMqtt();

  logf("Commands: cal <ppm> | temp <C> | reset  (Serial or MQTT topic '%s')\r\n\r\n", TOPIC_CMD);
}

void loop() {
  // --- TDS sampling every 40 ms ---
  static unsigned long lastSample = 0;
  if (millis() - lastSample >= 40) {
    lastSample = millis();
    samples[sampleIndex] = analogReadMilliVolts(TDS_PIN);
    sampleIndex = (sampleIndex + 1) % SAMPLE_COUNT;
  }

  // --- Floats: publish immediately on change ---
  if (tank1.update()) publishData("tank1_change");
  if (tank2.update()) publishData("tank2_change");

  // --- Periodic publish ---
  static unsigned long lastPub = 0;
  if (millis() - lastPub >= PUBLISH_INTERVAL_MS) {
    lastPub = millis();
    publishData("interval");
  }

  // --- WiFi status message on change ---
  static bool wasConnected = WiFi.status() == WL_CONNECTED;
  bool isConnected = WiFi.status() == WL_CONNECTED;
  if (isConnected != wasConnected) {
    wasConnected = isConnected;
    if (isConnected) logf("[WiFi] Reconnected, IP: %s\r\n", WiFi.localIP().toString().c_str());
    else             logf("[WiFi] Lost connection, retrying...\r\n");
  }

  maintainMqtt();
  mqtt.loop();

  pollSerial(Serial);
  pollSerial(Serial0);

  delay(2);
}