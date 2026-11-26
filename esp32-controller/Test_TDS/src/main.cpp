/*
 * Analog TDS / EC sensor test (DFRobot Gravity TDS style module)
 * Board: ESP32-S3-N16R8
 *
 * Wiring (sensor board):
 *   VCC (+) -> 3V3
 *   GND (-) -> GND
 *   A  (signal) -> GPIO 1   (ADC1_CH0, safe to use with WiFi)
 *
 * Power the module from 3V3 so its output can never exceed what the ESP32 ADC can take.
 *
 * Output (both USB ports), every 1 s:
 *   ADC raw, voltage, TDS (ppm), EC (uS/cm)
 *
 * Serial commands (type in Serial Monitor, then Enter):
 *   cal 707      -> calibrate using a known TDS solution (707 ppm, 342 ppm, etc.)
 *   temp 28.5    -> set water temperature in °C (default 25)
 *   reset        -> clear calibration (kValue = 1.0)
 */

#include <Arduino.h>
#include <stdarg.h>

#define TDS_PIN        1      // ADC1 pin
#define SAMPLE_COUNT   30     // samples for median filter
#define TDS_FACTOR     0.5f   // EC -> TDS conversion (0.5 = NaCl/general, 0.7 = 442 scale)

float waterTempC = 25.0f;
float kValue     = 1.0f;      // calibration factor

int samples[SAMPLE_COUNT];
int sampleIndex = 0;

// ---------- print to both ports ----------
void logf(const char *fmt, ...) {
  char buf[256];
  va_list args;
  va_start(args, fmt);
  vsnprintf(buf, sizeof(buf), fmt, args);
  va_end(args);
  Serial.print(buf);
  Serial0.print(buf);
}

// ---------- median filter ----------
int medianOf(int *arr, int n) {
  int tmp[SAMPLE_COUNT];
  memcpy(tmp, arr, n * sizeof(int));
  for (int i = 0; i < n - 1; i++)
    for (int j = 0; j < n - 1 - i; j++)
      if (tmp[j] > tmp[j + 1]) { int t = tmp[j]; tmp[j] = tmp[j + 1]; tmp[j + 1] = t; }
  return (n & 1) ? tmp[n / 2] : (tmp[n / 2] + tmp[n / 2 - 1]) / 2;
}

// ---------- voltage -> TDS ----------
// DFRobot Gravity TDS polynomial, with temperature compensation
float voltageToTds(float v) {
  float coef = 1.0f + 0.02f * (waterTempC - 25.0f);
  float vc = v / coef;
  float ec = (133.42f * vc * vc * vc - 255.86f * vc * vc + 857.39f * vc) * kValue; // uS/cm
  return ec * TDS_FACTOR;                                                         // ppm
}

float readVoltage() {
  return medianOf(samples, SAMPLE_COUNT) / 1000.0f;   // samples are in mV
}

// ---------- serial commands ----------
String cmdBuf;

void handleCommand(String cmd) {
  cmd.trim();
  cmd.toLowerCase();

  if (cmd.startsWith("cal")) {
    float target = cmd.substring(3).toFloat();
    if (target <= 0) { logf(">> Usage: cal 707\r\n"); return; }
    float oldK = kValue;
    kValue = 1.0f;
    float raw = voltageToTds(readVoltage());
    if (raw < 1.0f) { kValue = oldK; logf(">> Probe reads ~0. Is it in the solution?\r\n"); return; }
    kValue = target / raw;
    logf(">> Calibrated: kValue = %.3f (target %.0f ppm)\r\n", kValue, target);
  }
  else if (cmd.startsWith("temp")) {
    float t = cmd.substring(4).toFloat();
    if (t > 0 && t < 60) { waterTempC = t; logf(">> Water temp = %.1f C\r\n", waterTempC); }
    else logf(">> Usage: temp 28.5\r\n");
  }
  else if (cmd == "reset") {
    kValue = 1.0f;
    logf(">> Calibration reset, kValue = 1.0\r\n");
  }
  else if (cmd.length()) {
    logf(">> Commands: cal <ppm> | temp <C> | reset\r\n");
  }
}

void pollSerial(Stream &s) {
  while (s.available()) {
    char c = s.read();
    if (c == '\n' || c == '\r') { if (cmdBuf.length()) handleCommand(cmdBuf); cmdBuf = ""; }
    else cmdBuf += c;
  }
}

// ---------- setup / loop ----------
void setup() {
  Serial.begin(115200);
  Serial0.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) delay(10);

  analogReadResolution(12);
  analogSetPinAttenuation(TDS_PIN, ADC_11db);   // 0 ~ 3.1 V range

  // Pre-fill the filter
  for (int i = 0; i < SAMPLE_COUNT; i++) { samples[i] = analogReadMilliVolts(TDS_PIN); delay(10); }

  logf("\r\n=== Analog TDS/EC Sensor Test - ESP32-S3 ===\r\n");
  logf("Signal pin: GPIO %d | Temp: %.1f C | TDS factor: %.2f\r\n", TDS_PIN, waterTempC, TDS_FACTOR);
  logf("Commands: cal <ppm> | temp <C> | reset\r\n\r\n");
}

void loop() {
  // Sample every 40 ms
  static unsigned long lastSample = 0;
  if (millis() - lastSample >= 40) {
    lastSample = millis();
    samples[sampleIndex] = analogReadMilliVolts(TDS_PIN);
    sampleIndex = (sampleIndex + 1) % SAMPLE_COUNT;
  }

  // Print every 1 s
  static unsigned long lastPrint = 0;
  if (millis() - lastPrint >= 1000) {
    lastPrint = millis();
    float v   = readVoltage();
    float tds = voltageToTds(v);
    float ec  = tds / TDS_FACTOR;
    int   raw = analogRead(TDS_PIN);

    logf("ADC: %4d | V: %.3f V | TDS: %7.1f ppm | EC: %7.1f uS/cm (%.2f mS/cm) | T: %.1f C | k: %.3f\r\n",
         raw, v, tds, ec, ec / 1000.0f, waterTempC, kValue);
  }

  pollSerial(Serial);
  pollSerial(Serial0);
}