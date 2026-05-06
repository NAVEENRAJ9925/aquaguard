import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[1]))
from config import SENSOR_DATA_DIR


RANDOM_SEED = 42
OUTPUT_PATH = SENSOR_DATA_DIR / "starter_sensor_data.csv"
LABEL_NOISE_RATE = 0.08


def sample_class(label: str, count: int, rng: np.random.Generator) -> pd.DataFrame:
    if label == "safe":
        ph = rng.normal(7.25, 0.55, count)
        turbidity = rng.normal(86, 18, count)
        temp = rng.normal(28, 3.0, count)
        pressure_diff = rng.normal(196, 14.0, count)
    elif label == "moderate":
        acidic = rng.normal(6.35, 0.5, count)
        alkaline = rng.normal(8.55, 0.5, count)
        ph = np.where(rng.random(count) < 0.5, acidic, alkaline)
        turbidity = rng.normal(132, 26, count)
        temp = rng.normal(32, 3.8, count)
        pressure_diff = rng.normal(196, 16.0, count)
    else:
        acidic = rng.normal(5.25, 0.65, count)
        alkaline = rng.normal(9.25, 0.65, count)
        ph = np.where(rng.random(count) < 0.5, acidic, alkaline)
        turbidity = rng.normal(182, 32, count)
        temp = rng.normal(36, 4.5, count)
        pressure_diff = rng.normal(196, 18.0, count)

    surface_pressure = rng.normal(1012, 1.5, count)
    bottom_pressure = surface_pressure + pressure_diff

    frame = pd.DataFrame(
        {
            "ph": np.clip(ph, 0, 14),
            "turbidity_ntu": np.clip(turbidity, 0, 260),
            "temperature_c": np.clip(temp, 5, 60),
            "surface_pressure_hpa": surface_pressure,
            "bottom_pressure_hpa": bottom_pressure,
            "label": label,
        }
    )
    return frame


def add_label_noise(frame: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    labels = np.array(["safe", "moderate", "hazardous"])
    noisy = frame.copy()
    mask = rng.random(len(noisy)) < LABEL_NOISE_RATE
    for index in noisy.index[mask]:
        current = noisy.at[index, "label"]
        alternatives = labels[labels != current]
        noisy.at[index, "label"] = rng.choice(alternatives)
    return noisy


def add_derived_features(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.sample(frac=1, random_state=RANDOM_SEED).reset_index(drop=True)
    frame["pressure_difference_hpa"] = frame["bottom_pressure_hpa"] - frame["surface_pressure_hpa"]
    frame["turbidity_delta"] = frame["turbidity_ntu"].diff().fillna(0).clip(-50, 50)
    frame["temperature_delta"] = frame["temperature_c"].diff().fillna(0).clip(-15, 15)
    return frame


def main() -> None:
    rng = np.random.default_rng(RANDOM_SEED)
    SENSOR_DATA_DIR.mkdir(parents=True, exist_ok=True)

    data = pd.concat(
        [
            sample_class("safe", 600, rng),
            sample_class("moderate", 600, rng),
            sample_class("hazardous", 600, rng),
        ],
        ignore_index=True,
    )
    data = add_label_noise(data, rng)
    data = add_derived_features(data)
    data.to_csv(OUTPUT_PATH, index=False)
    print(f"Created starter dataset: {OUTPUT_PATH}")
    print(data["label"].value_counts().to_string())


if __name__ == "__main__":
    main()
