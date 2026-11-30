"""Tests for the Edge-AI Sentinel inference service."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "edge"))

import sentinel_service as svc  # noqa: E402

API_KEY = "test-key"
NOMINAL = {"tension": 3.8, "temperature": 25.0, "gyro_x": 0.1, "gyro_y": -0.05, "gyro_z": 0.02}


class FixedScorer:
    """Stand-in for the TFLite model: returns a fixed reconstruction error."""

    def __init__(self, mae: float) -> None:
        self.mae = mae
        self.calls = 0

    def score(self, window: np.ndarray) -> float:
        assert window.shape == (svc.WINDOW_SIZE, svc.NUM_FEATURES)
        self.calls += 1
        return self.mae


def make_client(tmp_path: Path, mae: float = 0.01) -> tuple[TestClient, FixedScorer]:
    scorer = FixedScorer(mae)
    app = svc.create_app(scorer, db_path=str(tmp_path / "t.db"), api_key=API_KEY)
    return TestClient(app), scorer


def post_samples(client: TestClient, n: int) -> list[dict]:
    return [client.post("/telemetry", json={**NOMINAL, "timestamp": i}).json() for i in range(n)]


# --- numerics -------------------------------------------------------
def test_normalize_maps_scaler_bounds_to_unit_interval():
    assert np.allclose(svc.normalize(svc.FEAT_MIN), 0.0)
    assert np.allclose(svc.normalize(svc.FEAT_MAX), 1.0)


def test_normalize_clips_out_of_range_values():
    out = svc.normalize(svc.FEAT_MAX * 10)
    assert out.max() <= 1.0 and out.min() >= 0.0


def test_quantize_rounds_and_saturates():
    q = svc.quantize(np.array([0.0, 0.5, 1.0, 5.0, -5.0]), scale=1 / 255, zero_point=-128)
    assert q.dtype == np.int8
    assert q.tolist() == [-128, 0, 127, 127, -128]


def test_quantize_dequantize_round_trip_error_is_within_half_a_step():
    scale, zp = 1 / 255, -128
    x = np.linspace(0, 1, 101, dtype=np.float32)
    err = np.abs(svc.dequantize(svc.quantize(x, scale, zp), scale, zp) - x)
    assert err.max() <= scale / 2 + 1e-7


# --- API ------------------------------------------------------------
def test_create_app_requires_api_key(tmp_path):
    with pytest.raises(RuntimeError):
        svc.create_app(FixedScorer(0.0), db_path=str(tmp_path / "t.db"), api_key="")


def test_no_scoring_until_window_is_full(tmp_path):
    client, scorer = make_client(tmp_path)
    results = post_samples(client, svc.WINDOW_SIZE - 1)
    assert scorer.calls == 0
    assert all(r["anomaly"] is False and r["mae"] == 0.0 for r in results)
    assert client.get("/status").json()["buffer"] == f"{svc.WINDOW_SIZE - 1}/{svc.WINDOW_SIZE}"


def test_window_above_threshold_is_flagged_and_stored(tmp_path):
    client, scorer = make_client(tmp_path, mae=svc.THRESHOLD * 2)
    last = post_samples(client, svc.WINDOW_SIZE)[-1]
    assert scorer.calls == 1
    assert last["anomaly"] is True

    stats = client.get("/stats", headers={"X-API-Key": API_KEY}).json()
    assert stats["total_inferences"] == 1 and stats["total_anomalies"] == 1


def test_window_below_threshold_is_not_flagged(tmp_path):
    client, _ = make_client(tmp_path, mae=svc.THRESHOLD / 2)
    assert post_samples(client, svc.WINDOW_SIZE)[-1]["anomaly"] is False


def test_read_endpoints_reject_missing_or_wrong_key(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.get("/data").status_code == 403
    assert client.get("/stats", headers={"X-API-Key": "wrong"}).status_code == 403


def test_data_endpoint_filters_anomalies(tmp_path):
    client, scorer = make_client(tmp_path, mae=svc.THRESHOLD / 2)
    post_samples(client, svc.WINDOW_SIZE + 2)  # 3 normal windows scored
    scorer.mae = svc.THRESHOLD * 2
    post_samples(client, 1)  # 1 anomalous window
    headers = {"X-API-Key": API_KEY}
    assert client.get("/data", headers=headers).json()["count"] == 4
    anomalies = client.get("/data?anomaly_only=true", headers=headers).json()
    assert anomalies["count"] == 1 and anomalies["data"][0]["anomaly"] == 1


# --- real model -----------------------------------------------------
def test_int8_model_separates_nominal_from_drift():
    """The shipped INT8 model scores a nominal window below the threshold and a
    gradual-voltage-drift window (the held-out anomaly class) above it."""
    pytest.importorskip("ai_edge_litert")
    pd = pytest.importorskip("pandas")
    scorer = svc.TFLiteScorer(str(ROOT / "models" / "edge_ai_sentinel.tflite"))
    df = pd.read_csv(ROOT / "data" / "dataset_sentinel.csv")
    x = np.array([svc.normalize(r) for r in df.iloc[:, :5].to_numpy(np.float32)])
    nominal = x[3000 : 3000 + svc.WINDOW_SIZE]
    drift = x[3550 : 3550 + svc.WINDOW_SIZE]  # inside the injected drift segment
    assert scorer.score(nominal) < svc.THRESHOLD < scorer.score(drift)
