/*
 * Tank Monitor - ESP32-S3-N16R8
 *   - 2 float switches (one per water tank)
 *   - 1 analog TDS/EC sensor (DFRobot Gravity style)
 *   - Rain sensor (AO + DO)
 *   - Sends all data to a Raspberry Pi MQTT broker (Mosquitto) on the local network
 *   - Prints every payload it sends to the Serial Monitor
 *   (BH1750 and AHT20+BMP280 are connected to the Raspberry Pi, not this board.)
 *
 * Wiring (power all sensors from 3V3):
 *   Tank 1 float : wire 1 -> GPIO 4,  wire 2 -> GND
 *   Tank 2 float : wire 1 -> GPIO 5,  wire 2 -> GND
 *   TDS module   : VCC -> 3V3, GND -> GND, A -> GPIO 1
 *   Rain module  : VCC -> 3V3, GND -> GND, AO -> GPIO 2, DO -> GPIO 6
 *   Pump relay   : IN -> GPIO 7, VCC/GND per relay board (see README); pump moves Tank 2 -> Tank 1
 *
 * Refill pump (see pump_ctrl.h): starts when Tank 1 is LOW for 5 s and Tank 2 has water,
 * stops when Tank 1 is HIGH or Tank 2 runs LOW. Runs over 2 min or >6 starts/hour LOCK it
 * until "pump reset". Works without WiFi; the lock survives a reboot.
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
#include <stdarg.h>
#include "pump_ctrl.h"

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

// ---------- Rain calibration ----------
// Read "rain_mv" with the plate DRY, then WET, and put the numbers here.
int RAIN_DRY_MV = 3200;
int RAIN_WET_MV = 800;

// ---------- Float settings ----------
#define DEBOUNCE_MS  50
// true  = switch CLOSED means water HIGH. Set per tank to match how each float is mounted.
const bool TANK1_CLOSED_IS_HIGH = true;
const bool TANK2_CLOSED_IS_HIGH = true;

// ---------- Refill pump: Tank 2 (reserve) -> Tank 1 (main), through a relay ----------
#define PUMP_RELAY_PIN    21
const bool RELAY_ACTIVE_LOW = true;   // most relay boards: IN = LOW -> relay ON. Set false if yours is HIGH-trigger.
PumpConfig pumpCfg = []{
  PumpConfig c;
  c.maxRunMs       = 120000;          // 2 min: stop + LOCK if Tank 1 is still not full
  c.minOffMs       = 60000;           // 1 min pause between runs
  c.lowConfirmMs   = 5000;            // Tank 1 must read LOW for 5 s (ripples)
  c.maxRunsPerHour = 6;               // more starts than this in 1 h -> LOCK (leak / stuck float)
  return c;
}();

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

// ======================= Refill pump =======================
PumpController pump(pumpCfg);

void setRelay(bool on) {
  digitalWrite(PUMP_RELAY_PIN, (on != RELAY_ACTIVE_LOW) ? HIGH : LOW);
}

void initRelayOff() {           // write the OFF level BEFORE making the pin an output
  digitalWrite(PUMP_RELAY_PIN, RELAY_ACTIVE_LOW ? HIGH : LOW);
  pinMode(PUMP_RELAY_PIN, OUTPUT);
  setRelay(false);
}

void savePumpState() {          // lock + mode survive a reboot (e.g. brown-out from the pump)
  prefs.putBool("pLock", pump.isLocked());
  prefs.putUChar("pMode", (uint8_t)pump.getMode());
  prefs.putString("pWhy", pump.getReason());
}

bool tank1Low() { return !tank1.isWaterHigh(); }
bool tank2Low() { return !tank2.isWaterHigh(); }

void logPump(const char *prefix) {
  logf("%s pump %s | mode %s%s | reason %s | runs/1h %u\r\n", prefix,
       pump.isOn() ? (pump.isManual() ? "ON (manual)" : "ON") : "OFF",
       pump.getMode() == PumpController::AUTO ? "AUTO" : "OFF",
       pump.isLocked() ? " | LOCKED" : "", pump.getReason(), pump.runsLastHour(millis()));
}

void handlePumpCommand(String args) {   // args after "pump"
  args.trim();
  const char *err = nullptr;
  if (args.startsWith("on")) {
    uint32_t s = args.substring(2).toInt();        // "pump on" = up to max run time
    uint32_t maxS = pumpCfg.maxRunMs / 1000;
    if (pump.cmdOn(millis(), s, tank1Low(), tank2Low(), &err))
      logf(">> Pump ON (manual, max %lu s)\r\n", (unsigned long)((s == 0 || s > maxS) ? maxS : s));
    else
      logf(">> Pump not started: %s\r\n", err);
  }
  else if (args == "off")   { pump.cmdOff(millis()); logf(">> Pump OFF, auto disabled (send 'pump auto' to re-enable)\r\n"); }
  else if (args == "auto")  { pump.cmdAuto();        logf(">> Pump AUTO\r\n"); }
  else if (args == "reset") { pump.cmdReset();       logf(">> Pump lock cleared\r\n"); }
  else if (args.length() == 0 || args == "status") { logPump(">>"); }
  else logf(">> Pump commands: pump on [seconds] | pump off | pump auto | pump reset | pump\r\n");
}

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

  if (cmd.startsWith("pump")) {
    handlePumpCommand(cmd.substring(4));
  }
  else if (cmd.startsWith("cal")) {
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
    logf(">> Commands: cal <ppm> | temp <C> | reset | pump on [s] | pump off | pump auto | pump reset | pump\r\n");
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

  // --- Rain ---
  long sum = 0;
  for (int i = 0; i < 10; i++) { sum += analogReadMilliVolts(RAIN_AO); delay(2); }
  int rainMv  = sum / 10;
  int rainPct = constrain(map(rainMv, RAIN_DRY_MV, RAIN_WET_MV, 0, 100), 0, 100);
  doc["rain_pct"] = rainPct;
  doc["rain_mv"]  = rainMv;
  doc["rain_do"]  = digitalRead(RAIN_DO) == LOW ? "WET" : "DRY";
  doc["rain"]     = rainPct < 10 ? "DRY" : rainPct < 40 ? "LIGHT" : rainPct < 70 ? "RAIN" : "HEAVY";

  // --- Refill pump ---
  JsonObject pj = doc["pump"].to<JsonObject>();
  pj["state"]   = pump.isOn() ? "ON" : "OFF";
  pj["mode"]    = pump.getMode() == PumpController::AUTO ? "AUTO" : "OFF";
  pj["locked"]  = pump.isLocked();
  pj["manual"]  = pump.isManual();
  pj["reason"]  = pump.getReason();      // auto_low | manual | full | source_empty | timeout | too_many_runs | ...
  pj["run_s"]   = pump.isOn() ? pump.runSeconds(millis()) : pump.lastRunSeconds();
  pj["runs_1h"] = pump.runsLastHour(millis());

  doc["reason"]   = reason;               // interval | tank1_change | tank2_change | pump_on | pump_off
  doc["rssi"]     = WiFi.RSSI();
  doc["uptime_s"] = millis() / 1000;

  char payload[800];
  size_t n = serializeJson(doc, payload, sizeof(payload));

  bool sent = mqtt.connected() && mqtt.publish(TOPIC_DATA, (const uint8_t *)payload, n, false);

  logf("%s %s %s\r\n", sent ? "[MQTT SENT]" : "[NOT SENT - offline]", TOPIC_DATA, payload);
}

// ======================= Setup / Loop =======================
void setup() {
  initRelayOff();               // first thing: pump must be OFF while booting
  Serial.begin(115200);
  Serial0.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) delay(10);

  logf("\r\n=== Tank Monitor - ESP32-S3-N16R8 ===\r\n");

  prefs.begin("tankmon", false);
  kValue = prefs.getFloat("kValue", 1.0f);
  pump.restore(prefs.getBool("pLock", false),
               (PumpController::Mode)prefs.getUChar("pMode", PumpController::AUTO),
               prefs.getString("pWhy", "boot").c_str());
  logPump("Loaded:");
  if (pump.isLocked()) logf("!! Pump is LOCKED (%s). Fix the cause, then send 'pump reset'.\r\n", pump.getReason());
  logf("Loaded kValue = %.3f\r\n", kValue);

  tank1.begin();
  tank2.begin();

  analogReadResolution(12);
  analogSetPinAttenuation(TDS_PIN, ADC_11db);
  for (int i = 0; i < SAMPLE_COUNT; i++) { samples[i] = analogReadMilliVolts(TDS_PIN); delay(10); }

  // --- Rain sensor ---
  analogSetPinAttenuation(RAIN_AO, ADC_11db);
  pinMode(RAIN_DO, INPUT);

  clientId = "esp32-tank-" + String((uint32_t)ESP.getEfuseMac(), HEX);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(mqttCallback);
  mqtt.setBufferSize(1024);
  mqtt.setSocketTimeout(3);
  mqtt.setKeepAlive(15);

  connectWiFi();
  maintainMqtt();

  logf("Commands: cal <ppm> | temp <C> | reset | pump on [s] | pump off | pump auto | pump reset | pump\r\n");
  logf("          (Serial or MQTT topic '%s')\r\n\r\n", TOPIC_CMD);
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

  // --- Refill pump (runs locally, works without WiFi/Pi) ---
  pump.update(millis(), tank1Low(), tank2Low());
  setRelay(pump.isOn());
  if (pump.takeChanged()) {
    savePumpState();
    logPump("[PUMP]");
    publishData(pump.isOn() ? "pump_on" : "pump_off");
  }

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
