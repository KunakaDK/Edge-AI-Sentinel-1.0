import numpy as np
import httpx
import sqlite3
from fastapi import FastAPI, Query, HTTPException, Security, Depends
from fastapi.security import APIKeyHeader
from pydantic import BaseModel
from collections import deque
import tensorflow as tf
import uvicorn
from datetime import datetime

# ============================================================
#  CONFIGURATION
# ============================================================
MODEL_PATH   = "edge_ai_sentinel.tflite"
DB_PATH      = "sentinel.db"
WINDOW_SIZE  = 50
NUM_FEATURES = 5
THRESHOLD    = 0.05553

# Scaler — valeurs issues de l'entraînement
FEAT_MIN = np.array([3.63793663, 19.11639962, -0.06877896,
                     -0.24281877, -0.05310173], dtype=np.float32)
FEAT_MAX = np.array([5.40711352, 83.738276,    8.20534701,
                      0.17395421,  0.092227  ], dtype=np.float32)

# ============================================================
#  SÉCURITÉ
# ============================================================
API_KEY        = "sentinel-2026-xK9mP3qR"
API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)

async def verify_api_key(api_key: str = Security(API_KEY_HEADER)):
    if api_key != API_KEY:
        raise HTTPException(status_code=403, detail="Clé API invalide")
    return api_key

# ============================================================
#  BASE DE DONNÉES
# ============================================================
def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS telemetry (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp   INTEGER,
            datetime    TEXT,
            tension     REAL,
            temperature REAL,
            gyro_x      REAL,
            gyro_y      REAL,
            gyro_z      REAL,
            mae         REAL,
            threshold   REAL,
            anomaly     INTEGER
        )
    """)
    conn.commit()
    conn.close()

def save_to_db(data: dict):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        INSERT INTO telemetry
        (timestamp, datetime, tension, temperature,
         gyro_x, gyro_y, gyro_z, mae, threshold, anomaly)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data["timestamp"], datetime.now().isoformat(),
        data["tension"],   data["temperature"],
        data["gyro_x"],    data["gyro_y"], data["gyro_z"],
        data["mae"],       data["threshold"], int(data["anomaly"])
    ))
    conn.commit()
    conn.close()

# ============================================================
#  CHARGEMENT MODÈLE TFLITE
# ============================================================
print("[TFLite] Chargement du modèle...")
interpreter = tf.lite.Interpreter(model_path=MODEL_PATH)
interpreter.allocate_tensors()
input_details  = interpreter.get_input_details()
output_details = interpreter.get_output_details()
print(f"[TFLite] Input  : {input_details[0]['shape']}")
print(f"[TFLite] Type   : {input_details[0]['dtype']}")
print("[TFLite] Prêt !")

# ============================================================
#  BUFFER
# ============================================================
window_buffer = deque(maxlen=WINDOW_SIZE)
app = FastAPI(title="Edge-AI Sentinel", version="1.0")
init_db()

# ============================================================
#  MODÈLES PYDANTIC
# ============================================================
class TelemetryData(BaseModel):
    tension:     float
    temperature: float
    gyro_x:      float
    gyro_y:      float
    gyro_z:      float
    timestamp:   int

class InferenceResult(BaseModel):
    timestamp:   int
    datetime:    str
    tension:     float
    temperature: float
    gyro_x:      float
    gyro_y:      float
    gyro_z:      float
    mae:         float
    threshold:   float
    anomaly:     bool

# ============================================================
#  NORMALISATION
# ============================================================
def normalize(sample: np.ndarray) -> np.ndarray:
    norm = (sample - FEAT_MIN) / (FEAT_MAX - FEAT_MIN)
    return np.clip(norm, 0.0, 1.0)

# ============================================================
#  INFÉRENCE INT8
# ============================================================
def run_inference(window: np.ndarray) -> float:
    input_data = window.reshape(1, WINDOW_SIZE, NUM_FEATURES).astype(np.float32)

    # Quantifier float32 → int8
    scale      = input_details[0]['quantization'][0]
    zero_point = input_details[0]['quantization'][1]

    if scale != 0:
        input_int8 = (input_data / scale + zero_point).astype(np.int8)
    else:
        input_int8 = input_data.astype(np.int8)

    interpreter.set_tensor(input_details[0]['index'], input_int8)
    interpreter.invoke()
    output_int8 = interpreter.get_tensor(output_details[0]['index'])

    # Déquantifier int8 → float32
    out_scale      = output_details[0]['quantization'][0]
    out_zero_point = output_details[0]['quantization'][1]

    if out_scale != 0:
        output_float = (output_int8.astype(np.float32) - out_zero_point) * out_scale
    else:
        output_float = output_int8.astype(np.float32)

    # Reconstruire l'entrée float pour comparer
    if scale != 0:
        input_float = (input_int8.astype(np.float32) - zero_point) * scale
    else:
        input_float = input_int8.astype(np.float32)

    mae = float(np.mean(np.abs(output_float - input_float)))
    return mae

# ============================================================
#  POST /telemetry
# ============================================================
@app.post("/telemetry", response_model=InferenceResult)
async def receive_telemetry(data: TelemetryData):
    sample = np.array([
        data.tension, data.temperature,
        data.gyro_x,  data.gyro_y, data.gyro_z
    ], dtype=np.float32)

    window_buffer.append(normalize(sample))

    mae        = 0.0
    is_anomaly = False

    if len(window_buffer) == WINDOW_SIZE:
        window     = np.array(window_buffer, dtype=np.float32)
        mae        = run_inference(window)
        is_anomaly = mae > THRESHOLD
        print(f"[INF] MAE={mae:.5f} | {'!! ANOMALIE !!' if is_anomaly else 'Normal'}")
    else:
        print(f"[BUF] {len(window_buffer)}/{WINDOW_SIZE}")

    result = {
        "timestamp"  : data.timestamp,
        "datetime"   : datetime.now().isoformat(),
        "tension"    : data.tension,
        "temperature": data.temperature,
        "gyro_x"     : data.gyro_x,
        "gyro_y"     : data.gyro_y,
        "gyro_z"     : data.gyro_z,
        "mae"        : mae,
        "threshold"  : THRESHOLD,
        "anomaly"    : is_anomaly
    }

    if len(window_buffer) == WINDOW_SIZE:
        save_to_db(result)

    return InferenceResult(**result)

# ============================================================
#  GET /data
# ============================================================
@app.get("/data", dependencies=[Depends(verify_api_key)])
def get_data(
    limit:        int  = Query(50,    description="Nombre d'entrées"),
    anomaly_only: bool = Query(False, description="Anomalies uniquement"),
    since_id:     int  = Query(0,     description="Après cet ID")
):
    conn   = sqlite3.connect(DB_PATH)
    query  = "SELECT * FROM telemetry WHERE id > ?"
    params = [since_id]
    if anomaly_only:
        query += " AND anomaly = 1"
    query += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(query, params).fetchall()
    conn.close()
    columns = ["id", "timestamp", "datetime", "tension", "temperature",
               "gyro_x", "gyro_y", "gyro_z", "mae", "threshold", "anomaly"]
    return {"count": len(rows), "data": [dict(zip(columns, row)) for row in rows]}

# ============================================================
#  GET /stats
# ============================================================
@app.get("/stats", dependencies=[Depends(verify_api_key)])
def get_stats():
    conn      = sqlite3.connect(DB_PATH)
    total     = conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]
    anomalies = conn.execute("SELECT COUNT(*) FROM telemetry WHERE anomaly=1").fetchone()[0]
    mae_avg   = conn.execute("SELECT AVG(mae) FROM telemetry").fetchone()[0]
    mae_max   = conn.execute("SELECT MAX(mae) FROM telemetry").fetchone()[0]
    conn.close()
    return {
        "total_inferences": total,
        "total_anomalies" : anomalies,
        "anomaly_rate"    : round(anomalies / total * 100, 2) if total > 0 else 0,
        "mae_average"     : round(mae_avg or 0, 5),
        "mae_max"         : round(mae_max or 0, 5),
        "threshold"       : THRESHOLD
    }

# ============================================================
#  GET /status
# ============================================================
@app.get("/status")
def status():
    return {
        "status"      : "running",
        "buffer"      : f"{len(window_buffer)}/{WINDOW_SIZE}",
        "model_ready" : True,
        "threshold"   : THRESHOLD
    }

# ============================================================
#  LANCEMENT
# ============================================================
if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8002)