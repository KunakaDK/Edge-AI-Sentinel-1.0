"""Edge-AI Sentinel inference service (runs on the Raspberry Pi 5).

Receives telemetry samples from the ESP32 nodes over HTTP, keeps a rolling
window of the last ``WINDOW_SIZE`` normalised samples, scores each full window
with the INT8 LSTM autoencoder, flags windows whose reconstruction error (MAE)
exceeds the calibrated threshold, and stores scored samples in SQLite.

Configuration comes from environment variables (see ``.env.example``):

    SENTINEL_API_KEY     required key for the read endpoints (/data, /stats)
    SENTINEL_MODEL_PATH  path to the .tflite model  (default: models/edge_ai_sentinel.tflite)
    SENTINEL_DB_PATH     SQLite file               (default: sentinel.db)
    SENTINEL_HOST/PORT   bind address              (default: 0.0.0.0:8002)
"""

from __future__ import annotations

import os
import sqlite3
from collections import deque
from contextlib import closing
from datetime import datetime
from typing import Any

import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Query, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel

# ------------------------------------------------------------------
# Configuration
# ------------------------------------------------------------------
WINDOW_SIZE = 50
NUM_FEATURES = 5
# 95th percentile of reconstruction MAE on nominal training windows
# (see notebooks/training.ipynb).
THRESHOLD = 0.05553

# Min-max scaler fitted on the training data (notebooks/training.ipynb).
FEAT_MIN = np.array(
    [3.63793663, 19.11639962, -0.06877896, -0.24281877, -0.05310173], dtype=np.float32
)
FEAT_MAX = np.array([5.40711352, 83.738276, 8.20534701, 0.17395421, 0.092227], dtype=np.float32)

MODEL_PATH = os.getenv("SENTINEL_MODEL_PATH", "models/edge_ai_sentinel.tflite")
DB_PATH = os.getenv("SENTINEL_DB_PATH", "sentinel.db")
API_KEY = os.getenv("SENTINEL_API_KEY", "")

COLUMNS = [
    "id",
    "timestamp",
    "datetime",
    "tension",
    "temperature",
    "gyro_x",
    "gyro_y",
    "gyro_z",
    "mae",
    "threshold",
    "anomaly",
]


# ------------------------------------------------------------------
# Numerics (pure functions, unit-tested)
# ------------------------------------------------------------------
def normalize(sample: np.ndarray) -> np.ndarray:
    """Min-max scale one raw sample into [0, 1] with the training-time scaler."""
    norm = (sample - FEAT_MIN) / (FEAT_MAX - FEAT_MIN)
    return np.clip(norm, 0.0, 1.0)


def quantize(x: np.ndarray, scale: float, zero_point: int) -> np.ndarray:
    """Affine float32 -> int8 quantisation with rounding and saturation."""
    if scale == 0:
        return np.clip(np.round(x), -128, 127).astype(np.int8)
    return np.clip(np.round(x / scale + zero_point), -128, 127).astype(np.int8)


def dequantize(q: np.ndarray, scale: float, zero_point: int) -> np.ndarray:
    """Affine int8 -> float32 dequantisation."""
    if scale == 0:
        return q.astype(np.float32)
    return (q.astype(np.float32) - zero_point) * scale


# ------------------------------------------------------------------
# Model
# ------------------------------------------------------------------
class TFLiteScorer:
    """Wraps an INT8 TFLite autoencoder and returns window reconstruction MAE."""

    def __init__(self, model_path: str) -> None:
        try:  # prefer the lightweight runtime on the Pi
            from ai_edge_litert.interpreter import Interpreter
        except ImportError:
            from tensorflow.lite import Interpreter  # type: ignore[no-redef]

        self.interpreter = Interpreter(model_path=model_path)
        self.interpreter.allocate_tensors()
        self.input_details = self.interpreter.get_input_details()[0]
        self.output_details = self.interpreter.get_output_details()[0]

    def score(self, window: np.ndarray) -> float:
        x = window.reshape(1, WINDOW_SIZE, NUM_FEATURES).astype(np.float32)
        in_scale, in_zp = self.input_details["quantization"]
        out_scale, out_zp = self.output_details["quantization"]

        x_q = quantize(x, in_scale, in_zp)
        self.interpreter.set_tensor(self.input_details["index"], x_q)
        self.interpreter.invoke()
        y_q = self.interpreter.get_tensor(self.output_details["index"])

        # Compare against the quantised input so both sides share the same grid.
        x_hat = dequantize(x_q, in_scale, in_zp)
        y_hat = dequantize(y_q, out_scale, out_zp)
        return float(np.mean(np.abs(y_hat - x_hat)))


# ------------------------------------------------------------------
# Storage
# ------------------------------------------------------------------
def init_db(db_path: str) -> None:
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            """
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
            """
        )


def save_to_db(db_path: str, row: dict[str, Any]) -> None:
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            """
            INSERT INTO telemetry
            (timestamp, datetime, tension, temperature,
             gyro_x, gyro_y, gyro_z, mae, threshold, anomaly)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["timestamp"],
                row["datetime"],
                row["tension"],
                row["temperature"],
                row["gyro_x"],
                row["gyro_y"],
                row["gyro_z"],
                row["mae"],
                row["threshold"],
                int(row["anomaly"]),
            ),
        )


# ------------------------------------------------------------------
# API
# ------------------------------------------------------------------
class TelemetryData(BaseModel):
    tension: float
    temperature: float
    gyro_x: float
    gyro_y: float
    gyro_z: float
    timestamp: int


class InferenceResult(TelemetryData):
    datetime: str
    mae: float
    threshold: float
    anomaly: bool


def create_app(scorer: Any, db_path: str = DB_PATH, api_key: str = API_KEY) -> FastAPI:
    """Build the FastAPI app. ``scorer`` needs a ``score(window) -> float`` method."""
    if not api_key:
        raise RuntimeError("Set SENTINEL_API_KEY before starting the service.")

    app = FastAPI(title="Edge-AI Sentinel", version="1.1")
    window_buffer: deque[np.ndarray] = deque(maxlen=WINDOW_SIZE)
    key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
    init_db(db_path)

    async def verify_api_key(key: str | None = Security(key_header)) -> str:
        if key != api_key:
            raise HTTPException(status_code=403, detail="Invalid API key")
        return key

    @app.post("/telemetry", response_model=InferenceResult)
    async def receive_telemetry(data: TelemetryData) -> InferenceResult:
        sample = np.array(
            [data.tension, data.temperature, data.gyro_x, data.gyro_y, data.gyro_z],
            dtype=np.float32,
        )
        window_buffer.append(normalize(sample))

        window_full = len(window_buffer) == WINDOW_SIZE
        mae = scorer.score(np.array(window_buffer, dtype=np.float32)) if window_full else 0.0
        result = {
            **data.model_dump(),
            "datetime": datetime.now().isoformat(),
            "mae": mae,
            "threshold": THRESHOLD,
            "anomaly": window_full and mae > THRESHOLD,
        }
        if window_full:
            save_to_db(db_path, result)
        return InferenceResult(**result)

    @app.get("/data", dependencies=[Depends(verify_api_key)])
    def get_data(
        limit: int = Query(50, ge=1, le=1000, description="Number of rows"),
        anomaly_only: bool = Query(False, description="Anomalies only"),
        since_id: int = Query(0, ge=0, description="Return rows after this id"),
    ) -> dict[str, Any]:
        query = "SELECT * FROM telemetry WHERE id > ?"
        params: list[Any] = [since_id]
        if anomaly_only:
            query += " AND anomaly = 1"
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with closing(sqlite3.connect(db_path)) as conn:
            rows = conn.execute(query, params).fetchall()
        return {"count": len(rows), "data": [dict(zip(COLUMNS, row, strict=True)) for row in rows]}

    @app.get("/stats", dependencies=[Depends(verify_api_key)])
    def get_stats() -> dict[str, Any]:
        with closing(sqlite3.connect(db_path)) as conn:
            total, anomalies, mae_avg, mae_max = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(anomaly), 0), AVG(mae), MAX(mae) FROM telemetry"
            ).fetchone()
        return {
            "total_inferences": total,
            "total_anomalies": anomalies,
            "anomaly_rate": round(anomalies / total * 100, 2) if total else 0,
            "mae_average": round(mae_avg or 0, 5),
            "mae_max": round(mae_max or 0, 5),
            "threshold": THRESHOLD,
        }

    @app.get("/status")
    def status() -> dict[str, Any]:
        return {
            "status": "running",
            "buffer": f"{len(window_buffer)}/{WINDOW_SIZE}",
            "model_ready": True,
            "threshold": THRESHOLD,
        }

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        create_app(TFLiteScorer(MODEL_PATH)),
        host=os.getenv("SENTINEL_HOST", "0.0.0.0"),
        port=int(os.getenv("SENTINEL_PORT", "8002")),
    )
