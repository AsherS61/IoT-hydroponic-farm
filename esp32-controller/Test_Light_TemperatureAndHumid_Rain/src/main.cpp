/*
 * Sensor test - ESP32-S3-N16R8
 *   - BH1750       light sensor (I2C)
 *   - AHT20+BMP280 combo module (I2C): temperature, humidity, pressure
 *   - Rain sensor  (YL-83 / FC-37 / MH-RD style module with AO + DO)
 *
 * Wiring (power everything from 3V3):
 *   I2C bus (BH1750 and AHT20+BMP280 share the same 2 wires):
 *     VCC -> 3V3, GND -> GND, SDA -> GPIO 8, SCL -> GPIO 9
 *     BH1750 ADDR pin: leave unconnected/GND = 0x23, to 3V3 = 0x5C
 *   Rain sensor module:
 *     VCC -> 3V3, GND -> GND, AO -> GPIO 2 (ADC1), DO -> GPIO 6
 *     Turn the blue potentiometer to set the DO wet/dry threshold.
 *
 * At startup an I2C scan lists every device found, so you can check wiring.
 * A sensor that is missing is reported as "NOT FOUND" and the others keep working.
 */

#include <Arduino.h>
#include <Wire.h>
#include <BH1750.h>
#include <Adafruit_AHTX0.h>
#include <Adafruit_BMP280.h>
#include <stdarg.h>

// ---------- Pins ----------
#define I2C_SDA   8
#define I2C_SCL   9
#define RAIN_AO   2      // ADC1 pin
#define RAIN_DO   6

// ---------- Rain calibration ----------
// Read the "Rain raw" value with the sensor plate DRY, then WET (drip water on it),
// and put those numbers here so the % is accurate.
int RAIN_DRY_MV = 3200;   // mV when dry  (higher voltage = drier)
int RAIN_WET_MV = 800;    // mV when fully wet

#define SEA_LEVEL_HPA 1013.25f   // for altitude estimate
#define PRINT_INTERVAL_MS 2000

BH1750          lightMeter;
Adafruit_AHTX0  aht;
Adafruit_BMP280 bmp;

bool hasBH1750 = false, hasAHT = false, hasBMP = false;

// Print to both USB ports
void logf(const char *fmt, ...) {
  char buf[256];
  va_list args;
  va_start(args, fmt);
  vsnprintf(buf, sizeof(buf), fmt, args);
  va_end(args);
  Serial.print(buf);
  Serial0.print(buf);
}

const char *i2cName(uint8_t addr) {
  switch (addr) {
    case 0x23: case 0x5C: return "BH1750";
    case 0x38:            return "AHT20";
    case 0x76: case 0x77: return "BMP280";
    default:              return "unknown";
  }
}

void scanI2C() {
  logf("I2C scan (SDA=%d, SCL=%d):\r\n", I2C_SDA, I2C_SCL);
  int found = 0;
  for (uint8_t a = 1; a < 127; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      logf("  0x%02X  %s\r\n", a, i2cName(a));
      found++;
    }
  }
  if (!found) logf("  No I2C devices found! Check SDA/SCL wiring and power.\r\n");
  logf("\r\n");
}

void setup() {
  Serial.begin(115200);
  Serial0.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) delay(10);

  logf("\r\n=== BH1750 + Rain + AHT20/BMP280 Test - ESP32-S3 ===\r\n\r\n");

  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.setClock(100000);
  scanI2C();

  // BH1750 (try 0x23, then 0x5C)
  hasBH1750 = lightMeter.begin(BH1750::CONTINUOUS_HIGH_RES_MODE, 0x23, &Wire) ||
              lightMeter.begin(BH1750::CONTINUOUS_HIGH_RES_MODE, 0x5C, &Wire);
  logf("BH1750 : %s\r\n", hasBH1750 ? "OK" : "NOT FOUND");

  // AHT20
  hasAHT = aht.begin(&Wire);
  logf("AHT20  : %s\r\n", hasAHT ? "OK" : "NOT FOUND");

  // BMP280 (combo modules are usually 0x77, some are 0x76)
  hasBMP = bmp.begin(0x77) || bmp.begin(0x76);
  if (hasBMP) {
    bmp.setSampling(Adafruit_BMP280::MODE_NORMAL,
                    Adafruit_BMP280::SAMPLING_X2,    // temperature
                    Adafruit_BMP280::SAMPLING_X16,   // pressure
                    Adafruit_BMP280::FILTER_X16,
                    Adafruit_BMP280::STANDBY_MS_500);
  }
  logf("BMP280 : %s\r\n", hasBMP ? "OK" : "NOT FOUND (if scan shows 0x58/0x60 it's a BMP180/BME280)");

  // Rain sensor
  analogReadResolution(12);
  analogSetPinAttenuation(RAIN_AO, ADC_11db);
  pinMode(RAIN_DO, INPUT);
  logf("Rain   : AO=GPIO %d, DO=GPIO %d\r\n\r\n", RAIN_AO, RAIN_DO);

  delay(500);   // let sensors take their first reading
}

void loop() {
  static unsigned long lastPrint = 0;
  if (millis() - lastPrint < PRINT_INTERVAL_MS) return;
  lastPrint = millis();

  logf("---------------- %lu s ----------------\r\n", millis() / 1000);

  // --- BH1750 ---
  if (hasBH1750) {
    float lux = lightMeter.readLightLevel();
    if (lux < 0) logf("Light     : read error\r\n");
    else         logf("Light     : %.1f lux\r\n", lux);
  } else logf("Light     : (BH1750 not found)\r\n");

  // --- AHT20 ---
  if (hasAHT) {
    sensors_event_t hum, temp;
    if (aht.getEvent(&hum, &temp))
      logf("AHT20     : %.2f C | %.1f %%RH\r\n", temp.temperature, hum.relative_humidity);
    else
      logf("AHT20     : read error\r\n");
  } else logf("AHT20     : (not found)\r\n");

  // --- BMP280 ---
  if (hasBMP) {
    float t = bmp.readTemperature();
    float p = bmp.readPressure() / 100.0f;           // Pa -> hPa
    float alt = bmp.readAltitude(SEA_LEVEL_HPA);
    logf("BMP280    : %.2f C | %.2f hPa | ~%.0f m altitude\r\n", t, p, alt);
  } else logf("BMP280    : (not found)\r\n");

  // --- Rain sensor (average 10 readings) ---
  long sum = 0;
  for (int i = 0; i < 10; i++) { sum += analogReadMilliVolts(RAIN_AO); delay(2); }
  int mv = sum / 10;
  int wetPct = constrain(map(mv, RAIN_DRY_MV, RAIN_WET_MV, 0, 100), 0, 100);
  bool doWet = digitalRead(RAIN_DO) == LOW;          // module DO goes LOW when wet

  const char *level = wetPct < 10 ? "DRY" : wetPct < 40 ? "LIGHT RAIN" : wetPct < 70 ? "RAIN" : "HEAVY RAIN";
  logf("Rain      : raw %d mV | wet %d %% | %s | DO: %s\r\n",
       mv, wetPct, level, doWet ? "WET (LOW)" : "DRY (HIGH)");
}