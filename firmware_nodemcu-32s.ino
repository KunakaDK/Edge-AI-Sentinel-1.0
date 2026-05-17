// ============================================================
//  Edge-AI Sentinel — Anomalous Node (NodeMCU-32S)
// ============================================================

#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>

const char* WIFI_SSID     = "Redmi Note 11 Pro";
const char* WIFI_PASSWORD = "*********";
const char* PI_URL        = "http://10.70.22.189:8002/telemetry";

#define STATUS_LED 2
float drift_accumulator = 0.0f;

void connectWiFi();
void generateCompromisedData(float* out, int mode);
void sendToPi(float* sample);

void setup() {
  Serial.begin(115200);
  pinMode(STATUS_LED, OUTPUT);
  Serial.println("\n=== [SAT_32S_ROGUE] Démarrage Node Malveillant ===");
  connectWiFi();
}

void loop() {
  static unsigned long last_mode_change = 0;
  static int attack_mode = 0;

  if (millis() - last_mode_change > 15000) {
    attack_mode = (attack_mode + 1) % 4;
    last_mode_change = millis();
    drift_accumulator = 0.0f;
    Serial.printf("\n>>> CHANGEMENT DE MODE : %d <<<\n", attack_mode);
  }

  float telemetry[5];
  generateCompromisedData(telemetry, attack_mode);
  sendToPi(telemetry);

  delay(100);  // 10 Hz
}

void generateCompromisedData(float* out, int mode) {
  // Base nominale
  out[0] = 3.8f;
  out[1] = 25.0f;
  out[2] = 0.02f;
  out[3] = -0.01f;
  out[4] = 0.01f;

  switch(mode) {
    case 0: // NOMINAL avec bruit sur toutes les features
      out[0] += (random(-50,  50)  / 1000.0f);
      out[1] += (random(-200, 200) / 100.0f);
      out[2] += (random(-20,  20)  / 1000.0f);
      out[3] += (random(-20,  20)  / 1000.0f);
      out[4] += (random(-10,  10)  / 1000.0f);
      break;

    case 1: // POINT ANOMALY — spike tension aléatoire
      out[0] += (random(-50, 50) / 1000.0f);
      out[1] += (random(-200, 200) / 100.0f);
      if (random(0, 10) > 7) {
        out[0] += 2.0f;
        Serial.println("[!] ATTACK: Spike Voltage");
      }
      break;

    case 2: // DRIFT ANOMALY — dérive thermique progressive
      drift_accumulator += 0.2f;
      if (drift_accumulator > 60.0f) drift_accumulator = 60.0f;
      out[0] += (random(-50, 50) / 1000.0f);
      out[1] += drift_accumulator;
      Serial.printf("[!] ATTACK: Drift Temp %.1f C\n", out[1]);
      break;

    case 3: // CONTEXTUAL — gyro erratique, tension/temp normales
      out[0] += (random(-50, 50) / 1000.0f);
      out[1] += (random(-200, 200) / 100.0f);
      out[2] = 8.0f  + (random(-100, 100) / 100.0f);
      out[3] = -5.0f + (random(-100, 100) / 100.0f);
      out[4] = 3.0f  + (random(-50,  50)  / 100.0f);
      Serial.println("[!] ATTACK: Contextual Chaos");
      break;
  }
}

void sendToPi(float* sample) {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[HTTP] WiFi déconnecté !");
    return;
  }

  StaticJsonDocument<256> doc;
  doc["tension"]     = sample[0];
  doc["temperature"] = sample[1];
  doc["gyro_x"]      = sample[2];
  doc["gyro_y"]      = sample[3];
  doc["gyro_z"]      = sample[4];
  doc["timestamp"]   = (long)millis();

  String payload;
  serializeJson(doc, payload);

  HTTPClient http;
  http.begin(PI_URL);
  http.addHeader("Content-Type", "application/json");
  int code = http.POST(payload);

  if (code > 0) {
    if (code == 422) {
      Serial.println("[HTTP] Erreur 422 :");
      Serial.println(http.getString());
    } else {
      Serial.printf("[HTTP] Code: %d\n", code);
    }
  } else {
    Serial.printf("[HTTP] Erreur: %s\n", http.errorToString(code).c_str());
  }

  digitalWrite(STATUS_LED, !digitalRead(STATUS_LED));
  http.end();
}

void connectWiFi() {
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\n[WiFi] Rogue Node Connected.");
}