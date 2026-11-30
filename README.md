# Edge-AI Sentinel

[![CI](https://github.com/KunakaDK/Edge-AI-Sentinel-1.0/actions/workflows/ci.yml/badge.svg)](https://github.com/KunakaDK/Edge-AI-Sentinel-1.0/actions/workflows/ci.yml)

Embedded-to-edge anomaly detection for multivariate sensor telemetry. Two ESP32 boards stream satellite-style telemetry (supply voltage, temperature, 3-axis gyroscope) to a Raspberry Pi 5, which scores rolling windows with an **INT8-quantised LSTM autoencoder** and flags windows whose reconstruction error exceeds a calibrated threshold.

**Research question:** can reconstruction-based sequence learning detect anomalous patterns in multivariate telemetry within the memory and compute limits of an embedded-to-edge architecture?

```
ESP32-S3 (nominal source) ──┐  10 Hz JSON/HTTP
                            ├──────────────────▶  Raspberry Pi 5
NodeMCU-32S (fault source) ─┘                     FastAPI service
                                                  ├─ rolling 50×5 window
                                                  ├─ INT8 TFLite autoencoder → MAE
                                                  ├─ MAE > threshold → anomaly
                                                  └─ SQLite ──▶ Streamlit dashboard
```

## Results

| | Value |
|---|---|
| Model | LSTM autoencoder, 16,549 parameters, 50 × 5 input windows |
| Training | normal windows only, from the first 70% of the series |
| Threshold | 95th percentile of training reconstruction MAE (0.05553) |
| Size on device | 1.16 MB (full INT8, `TFLITE_BUILTINS_INT8`) |
| F1, float Keras model | 0.690 on 1,485 chronological test windows |
| F1, deployed INT8 model | 0.696 on the same windows (quantisation did not reduce accuracy) |

**Limitations.** The data is synthetic: 5,000 samples with 180 injected anomalies (3.6%) in three classes: an abrupt over-voltage with overheating, a gyroscope spike, and a gradual voltage drift. Because the split is chronological, the held-out test set contains **only the gradual-drift class**; the other two fall in the training portion, where windows labelled anomalous are left out of training. The F1 score therefore measures drift detection only. No baseline (e.g. isolation forest, PCA reconstruction) has been compared yet.

## Repository layout

```
firmware/
  esp32s3_nominal/       ESP32-S3-N16R8: nominal telemetry, NeoPixel status LED
  nodemcu32s_faults/     NodeMCU-32S: cycles nominal / voltage spike / thermal drift / gyro modes
edge/sentinel_service.py Raspberry Pi inference service (FastAPI + TFLite + SQLite)
dashboard/               Streamlit monitoring dashboard
training/generate_dataset.py  reproducible synthetic dataset (seed 42)
notebooks/training.ipynb      training, threshold calibration, INT8 conversion
data/dataset_sentinel.csv     labelled dataset (5 channels + anomaly label)
models/edge_ai_sentinel.tflite  deployed INT8 model
tests/                   unit and API tests, plus a check against the real model
```

## Running it

### 1. Edge service (Raspberry Pi 5 or any machine)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # then set SENTINEL_API_KEY
set -a && source .env && set +a
python edge/sentinel_service.py   # listens on :8002
```

| Endpoint | Auth | Purpose |
|---|---|---|
| `POST /telemetry` | none | receive one sample, return the window score |
| `GET /data` | `X-API-Key` | recent scored samples (`limit`, `anomaly_only`, `since_id`) |
| `GET /stats` | `X-API-Key` | totals, anomaly rate, MAE statistics |
| `GET /status` | none | buffer fill and threshold |

### 2. Firmware (Arduino IDE or arduino-cli)

In each sketch folder, copy `config.example.h` to `config.h` and set your Wi-Fi credentials and the Pi's address. `config.h` is git-ignored. Libraries: `ArduinoJson`, `Adafruit NeoPixel` (ESP32-S3 sketch).

### 3. Dashboard

```bash
pip install -r requirements-dashboard.txt
SENTINEL_URL=http://<pi-address>:8002 SENTINEL_API_KEY=<key> streamlit run dashboard/sentinel_dashboard.py
```

### Reproducing the model

```bash
python training/generate_dataset.py        # writes data/dataset_sentinel.csv
jupyter notebook notebooks/training.ipynb  # trains, calibrates, exports models/*.tflite and models/*.h
```

The notebook also writes `models/edge_ai_sentinel.h`, a C array of the model for on-microcontroller inference. It is generated, so it is not committed.

## Development

```bash
pip install -r requirements-dev.txt
pytest         # 11 tests: scaling, INT8 quantisation, windowing, auth, storage, real-model check
ruff check . && ruff format --check .
```

The same checks run on every push via GitHub Actions.

## Author

Daniel Kunaka, ENSA Tétouan ([GitHub](https://github.com/KunakaDK))
