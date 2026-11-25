/*
  ESP32-CAM (AI-Thinker) + OV2640 -> MQTT -> Raspberry Pi 5

  Publishes:
    esp32cam/image    raw JPEG bytes (every CAPTURE_INTERVAL_MS, or on command)
    esp32cam/status   "online" / "offline" (retained, offline = last will)

  Listens on:
    esp32cam/cmd      "capture"   -> take & send a photo now
                      "flash_on"  -> flash LED on
                      "flash_off" -> flash LED off
                      "interval:<ms>" -> change auto-capture interval (0 = off)
*/

#include <Arduino.h>
#include "esp_camera.h"
#include <WiFi.h>
#include <PubSubClient.h>

// ---------- Change these ----------
const char* WIFI_SSID   = "YOUR_WIFI_NAME";
const char* WIFI_PASS   = "YOUR_WIFI_PASSWORD";
const char* MQTT_HOST   = "192.168.1.50";   // Raspberry Pi 5 IP address
const uint16_t MQTT_PORT = 1883;
const char* MQTT_USER   = "";               // leave "" if no login
const char* MQTT_PASS   = "";
const char* MQTT_CLIENT_ID = "esp32cam-01";

const char* TOPIC_IMAGE  = "esp32cam/image";
const char* TOPIC_STATUS = "esp32cam/status";
const char* TOPIC_CMD    = "esp32cam/cmd";

unsigned long captureIntervalMs = 5000;     // auto-capture every 5 s (0 = off)

// ---------- AI-Thinker ESP32-CAM pin map ----------
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22
#define FLASH_LED_PIN      4

WiFiClient espClient;
PubSubClient mqtt(espClient);

unsigned long lastCapture = 0;
bool captureRequested = false;

// ---------------------------------------------------------------
bool initCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer   = LEDC_TIMER_0;
  config.pin_d0       = Y2_GPIO_NUM;
  config.pin_d1       = Y3_GPIO_NUM;
  config.pin_d2       = Y4_GPIO_NUM;
  config.pin_d3       = Y5_GPIO_NUM;
  config.pin_d4       = Y6_GPIO_NUM;
  config.pin_d5       = Y7_GPIO_NUM;
  config.pin_d6       = Y8_GPIO_NUM;
  config.pin_d7       = Y9_GPIO_NUM;
  config.pin_xclk     = XCLK_GPIO_NUM;
  config.pin_pclk     = PCLK_GPIO_NUM;
  config.pin_vsync    = VSYNC_GPIO_NUM;
  config.pin_href     = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn     = PWDN_GPIO_NUM;
  config.pin_reset    = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;

  if (psramFound()) {
    config.frame_size   = FRAMESIZE_SVGA;   // 800x600
    config.jpeg_quality = 12;               // 0-63, lower = better/larger
    config.fb_count     = 2;
    config.fb_location  = CAMERA_FB_IN_PSRAM;
    config.grab_mode    = CAMERA_GRAB_LATEST;
  } else {
    Serial.println("[WARN] No PSRAM - using QVGA");
    config.frame_size   = FRAMESIZE_QVGA;   // 320x240
    config.jpeg_quality = 12;
    config.fb_count     = 1;
    config.fb_location  = CAMERA_FB_IN_DRAM;
    config.grab_mode    = CAMERA_GRAB_WHEN_EMPTY;
  }

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("[FAIL] Camera init error 0x%x\n", err);
    return false;
  }
  sensor_t* s = esp_camera_sensor_get();
  Serial.printf("[OK] Camera ready, sensor PID 0x%02X%s\n", s->id.PID,
                s->id.PID == OV2640_PID ? " (OV2640)" : "");
  return true;
}

// ---------------------------------------------------------------
void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.printf("[WIFI] Connecting to %s", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 20000) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("[WIFI] IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("[WIFI] Failed, will retry");
  }
}

void onMqttMessage(char* topic, byte* payload, unsigned int len) {
  String msg;
  for (unsigned int i = 0; i < len; i++) msg += (char)payload[i];
  msg.trim();
  Serial.printf("[MQTT] cmd: %s\n", msg.c_str());

  if (msg == "capture") {
    captureRequested = true;
  } else if (msg == "flash_on") {
    digitalWrite(FLASH_LED_PIN, HIGH);
  } else if (msg == "flash_off") {
    digitalWrite(FLASH_LED_PIN, LOW);
  } else if (msg.startsWith("interval:")) {
    captureIntervalMs = msg.substring(9).toInt();
    Serial.printf("[MQTT] interval set to %lu ms\n", captureIntervalMs);
  }
}

bool connectMqtt() {
  if (mqtt.connected()) return true;
  Serial.printf("[MQTT] Connecting to %s:%u ... ", MQTT_HOST, MQTT_PORT);

  bool ok;
  if (strlen(MQTT_USER) > 0) {
    ok = mqtt.connect(MQTT_CLIENT_ID, MQTT_USER, MQTT_PASS,
                      TOPIC_STATUS, 1, true, "offline");
  } else {
    ok = mqtt.connect(MQTT_CLIENT_ID, NULL, NULL,
                      TOPIC_STATUS, 1, true, "offline");
  }

  if (ok) {
    Serial.println("OK");
    mqtt.publish(TOPIC_STATUS, "online", true);
    mqtt.subscribe(TOPIC_CMD);
  } else {
    Serial.printf("failed, state=%d\n", mqtt.state());
  }
  return ok;
}

// Streams the JPEG straight from the frame buffer, so no big MQTT buffer is needed
bool publishImage() {
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    Serial.println("[CAM] Capture failed");
    return false;
  }

  bool ok = mqtt.beginPublish(TOPIC_IMAGE, fb->len, false);
  if (ok) {
    const size_t CHUNK = 1024;
    size_t sent = 0;
    while (sent < fb->len) {
      size_t n = min(CHUNK, fb->len - sent);
      size_t w = mqtt.write(fb->buf + sent, n);
      if (w != n) { ok = false; break; }
      sent += w;
    }
    ok = mqtt.endPublish() && ok;
  }

  Serial.printf("[CAM] %ux%u, %u bytes -> %s\n",
                fb->width, fb->height, fb->len, ok ? "sent" : "FAILED");
  esp_camera_fb_return(fb);
  return ok;
}

// ---------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n=== ESP32-CAM MQTT ===");

  pinMode(FLASH_LED_PIN, OUTPUT);
  digitalWrite(FLASH_LED_PIN, LOW);

  if (!initCamera()) {
    Serial.println("Stopping. Check camera cable/power and reset.");
    while (true) delay(1000);
  }

  connectWiFi();
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMqttMessage);
  mqtt.setKeepAlive(30);
  mqtt.setSocketTimeout(10);
  mqtt.setBufferSize(512);   // for commands; images are streamed
}

void loop() {
  static unsigned long lastRetry = 0;

  if (WiFi.status() != WL_CONNECTED) {
    connectWiFi();
    return;
  }

  if (!mqtt.connected()) {
    if (millis() - lastRetry > 3000) {
      lastRetry = millis();
      connectMqtt();
    }
    return;
  }

  mqtt.loop();

  bool timeUp = captureIntervalMs > 0 && millis() - lastCapture >= captureIntervalMs;
  if (captureRequested || timeUp) {
    captureRequested = false;
    lastCapture = millis();
    publishImage();
  }
}