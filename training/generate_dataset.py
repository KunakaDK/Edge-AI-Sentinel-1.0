"""Generate the synthetic telemetry dataset used to train Edge-AI Sentinel.

Five channels (supply voltage, temperature, 3-axis gyroscope) are drawn from
Gaussian nominal distributions, then three labelled anomaly segments are
injected. The fixed seed makes the output byte-for-byte reproducible.

Usage:
    python training/generate_dataset.py [--output data/dataset_sentinel.csv]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

N_SAMPLES = 5000
SEED = 42


def generate(n_samples: int = N_SAMPLES, seed: int = SEED) -> pd.DataFrame:
    """Return the labelled telemetry dataset as a DataFrame."""
    np.random.seed(seed)  # global seed kept so the draw order matches the original notebook
    tension = np.random.normal(3.8, 0.05, n_samples)
    temperature = np.random.normal(25.0, 1.5, n_samples)
    gyro_x = np.random.normal(0.1, 0.05, n_samples)
    gyro_y = np.random.normal(-0.05, 0.05, n_samples)
    gyro_z = np.random.normal(0.02, 0.02, n_samples)
    labels = np.zeros(n_samples, dtype=int)

    # Anomaly 1: over-voltage with overheating (abrupt)
    tension[1000:1050] += 1.5
    temperature[1000:1050] += 55.0
    labels[1000:1050] = 1

    # Anomaly 2: gyroscope spike
    gyro_x[2500:2530] += 8.0
    labels[2500:2530] = 1

    # Anomaly 3: gradual voltage drift
    tension[3500:3600] += np.linspace(0, 1.2, 100)
    labels[3500:3600] = 1

    return pd.DataFrame(
        {
            "tension": tension,
            "temperature": temperature,
            "gyro_x": gyro_x,
            "gyro_y": gyro_y,
            "gyro_z": gyro_z,
            "anomaly": labels,
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=Path("data/dataset_sentinel.csv"))
    args = parser.parse_args()
    df = generate()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.output, index=False)
    print(f"Wrote {len(df)} rows ({int(df.anomaly.sum())} anomalies) to {args.output}")


if __name__ == "__main__":
    main()
