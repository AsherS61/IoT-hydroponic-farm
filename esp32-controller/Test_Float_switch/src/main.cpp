/*
 * Float switch test (P52 type, 2-wire reed float switch)
 * Board: ESP32-S3-N16R8
 *
 * Wiring:
 *   Float wire 1  -> GPIO 4
 *   Float wire 2  -> GND
 *   (Internal pull-up is used, no resistor needed)
 *
 * Reading:
 *   LOW  = switch closed
 *   HIGH = switch open
 *   Whether "closed" means water HIGH or LOW depends on how the float is mounted
 *   (flip the float upside down on its stem to reverse it). Change
 *   CLOSED_MEANS_WATER_HIGH below to match your mounting.
 */

#include <Arduino.h>
#include <stdarg.h>

#define FLOAT_PIN      36     // GPIO connected to float switch
#define RGB_LED_PIN    97    // Onboard RGB LED (use 38 on some v1.1 boards)
#define DEBOUNCE_MS    50    // Debounce time (water ripples can cause bouncing)

const bool CLOSED_MEANS_WATER_HIGH = true;

int lastRawState = HIGH;
int stableState  = HIGH;
unsigned long lastChangeTime = 0;
unsigned long changeCount = 0;

// Print to native USB (Serial) and UART0 (Serial0) at the same time
void logf(const char *fmt, ...) {
  char buf[256];
  va_list args;
  va_start(args, fmt);
  vsnprintf(buf, sizeof(buf), fmt, args);
  va_end(args);
  Serial.print(buf);
  Serial0.print(buf);
}

void showState(int state) {
  bool closed = (state == LOW);
  bool waterHigh = CLOSED_MEANS_WATER_HIGH ? closed : !closed;

  logf("[%lu ms] Switch: %s | Water level: %s | Changes: %lu\r\n",
       millis(),
       closed ? "CLOSED" : "OPEN",
       waterHigh ? "HIGH" : "LOW",
       changeCount);

  if (waterHigh) neopixelWrite(RGB_LED_PIN, 0, 0, 40);  // blue
  else           neopixelWrite(RGB_LED_PIN, 40, 0, 0);  // red
}

void setup() {
  Serial.begin(115200);    // native USB CDC
  Serial0.begin(115200);   // UART0 (COM port)

  // Blink green 3 times = code is running (also gives you time to open the monitor)
  for (int i = 0; i < 3; i++) {
    neopixelWrite(RGB_LED_PIN, 0, 40, 0);
    delay(300);
    neopixelWrite(RGB_LED_PIN, 0, 0, 0);
    delay(300);
  }

  // Wait up to 3 s for USB serial to connect
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) delay(10);

  pinMode(FLOAT_PIN, INPUT_PULLUP);

  logf("\r\n=== Float Switch P52 Test - ESP32-S3-N16R8 ===\r\n");
  logf("Float pin: GPIO %d (INPUT_PULLUP)\r\n", FLOAT_PIN);
  logf("PSRAM: %s (%u bytes)\r\n", psramFound() ? "OK" : "NOT FOUND", ESP.getPsramSize());
  logf("Flash: %u bytes\r\n", ESP.getFlashChipSize());
  logf("Move the float up and down to test...\r\n\r\n");

  stableState = lastRawState = digitalRead(FLOAT_PIN);
  showState(stableState);
}

void loop() {
  int raw = digitalRead(FLOAT_PIN);

  if (raw != lastRawState) {
    lastChangeTime = millis();
    lastRawState = raw;
  }

  if ((millis() - lastChangeTime) > DEBOUNCE_MS && raw != stableState) {
    stableState = raw;
    changeCount++;
    showState(stableState);
  }

  // Heartbeat every 2 seconds
  static unsigned long lastBeat = 0;
  if (millis() - lastBeat > 2000) {
    lastBeat = millis();
    logf("  ...alive, raw = %s\r\n", raw == LOW ? "LOW (closed)" : "HIGH (open)");
  }

  delay(5);
}