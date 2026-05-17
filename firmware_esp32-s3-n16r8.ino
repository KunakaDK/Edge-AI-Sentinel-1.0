// ============================================================
//  Edge-AI Sentinel — Firmware ESP32-S3-N16R8
//  Rôle : Source nominale — télémétrie saine uniquement
// ============================================================

#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <Adafruit_NeoPixel.h>

// ============================================================
//  CONFIGURATION
// ============================================================
const char* WIFI_SSID     = "Redmi Note 11 Pro";
const char* WIFI_PASSWORD = "************";
const char* PI_URL        = "http://10.70.22.189:8002/telemetry";

// ============================================================
//  LED NEOPIXEL
// ============================================================
#define LED_PIN   48
#define NUM_LEDS   1
Adafruit_NeoPixel led(NUM_LEDS, LED_PIN, NEO_GRB + NEO_KHZ800);

// ============================================================
//  PROTOTYPES
// ============================================================
void  connectWiFi();
void  simulateTelemetry(float* out);
void  sendToPi(float* sample);
void  setLED(uint8_t r, uint8_t g, uint8_t b);

// ============================================================
//  SETUP
// ============================================================
void setup() {
  Serial.begin(115200);
  delay(1000);

  led.begin();
  led.setBrightness(50);
  setLED(0, 0, 255);  // Bleu = boot

  Serial.println("\n=== Edge-AI Sentinel — ESP32-S3 [SOURCE NOMINALE] ===");
  connectWiFi();

  setLED(0, 255, 0);  // Vert = prêt
  Serial.println("[OK] Prêt. Envoi télémétrie nominale...\n");
}

// ============================================================
//  LOOP
// ============================================================
void loop() {
  static int tick = 0;

  // Générer échantillon nominal
  float sample[5];
  simulateTelemetry(sample);

  // Log Serial
  Serial.printf("[T=%05d] V=%.2f T=%.1f Gx=%.3f Gy=%.3f Gz=%.3f\n",
    tick, sample[0], sample[1], sample[2], sample[3], sample[4]);

  // Envoi au Pi
  sendToPi(sample);

  tick++;
  delay(100);  // 10 Hz
}

// ============================================================
//  CONNEXION WIFI
// ============================================================
void connectWiFi() {
  setLED(255, 165, 0);  // Orange = connexion
  Serial.printf("[WiFi] Connexion à %s", WIFI_SSID);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.printf("\n[WiFi] Connecté — IP : %s\n",
                WiFi.localIP().toString().c_str());
}

// ============================================================
//  SIMULATION TÉLÉMÉTRIE NOMINALE
// ============================================================
void simulateTelemetry(float* out) {
  out[0] = 3.8f   + (random(-50,  50)  / 1000.0f);  // Tension   ~3.8V
  out[1] = 25.0f  + (random(-200, 200) / 100.0f);   // Temp      ~25°C
  out[2] = 0.02f  + (random(-20,  20)  / 1000.0f);  // Gyro X
  out[3] = -0.04f + (random(-20,  20)  / 1000.0f);  // Gyro Y
  out[4] = 0.01f  + (random(-10,  10)  / 1000.0f);  // Gyro Z
}

// ============================================================
//  ENVOI HTTP POST → RASPBERRY PI
// ============================================================
void sendToPi(float* sample) {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[HTTP] WiFi déconnecté !");
    setLED(255, 0, 0);
    return;
  }

  StaticJsonDocument<256> doc;
  doc["tension"]     = sample[0];
  doc["temperature"] = sample[1];
  doc["gyro_x"]      = sample[2];
  doc["gyro_y"]      = sample[3];
  doc["gyro_z"]      = sample[4];
  doc["timestamp"]   = millis();

  String payload;
  serializeJson(doc, payload);

  HTTPClient http;
  http.begin(PI_URL);
  http.addHeader("Content-Type", "application/json");
  int code = http.POST(payload);

  if (code > 0) {
    String response = http.getString();
    StaticJsonDocument<512> res;
    DeserializationError err = deserializeJson(res, response);

    if (!err) {
      bool  is_anomaly = res["anomaly"] | false;
      float mae        = res["mae"]     | 0.0f;

      Serial.printf("[PI] MAE=%.5f | %s\n",
                    mae, is_anomaly ? "!! ANOMALIE !!" : "Normal");

      // LED selon résultat Pi
      if (is_anomaly) {
        setLED(255, 0, 0);   // Rouge = anomalie (ne devrait pas arriver)
      } else {
        setLED(0, 255, 0);   // Vert  = normal
      }
    } else {
      Serial.println("[HTTP] Erreur parsing réponse JSON");
    }
  } else {
    Serial.printf("[HTTP] Erreur : %s\n", http.errorToString(code).c_str());
    setLED(255, 165, 0);  // Orange = erreur réseau
  }
  http.end();
}

// ============================================================
//  LED HELPER
// ============================================================
void setLED(uint8_t r, uint8_t g, uint8_t b) {
  led.setPixelColor(0, led.Color(r, g, b));
  led.show();
}