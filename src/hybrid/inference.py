import argparse
import json
import sys
from pathlib import Path

import joblib
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[1]))
from config import SENSOR_FEATURES, SENSOR_MODEL_PATH


RISK_SCORE = {
    "safe": 0,
    "clean_water": 0,
    "moderate": 1,
    "moderate_risk": 1,
    "hazardous": 2,
    "hazardous_condition": 2,
    "biological_threat": 3,
}


def sensor_predict(reading: dict) -> dict:
    pressure_difference = reading["bottom_pressure_hpa"] - reading["surface_pressure_hpa"]
    row = {
        "ph": reading["ph"],
        "turbidity_ntu": reading["turbidity_ntu"],
        "temperature_c": reading["temperature_c"],
        "surface_pressure_hpa": reading["surface_pressure_hpa"],
        "bottom_pressure_hpa": reading["bottom_pressure_hpa"],
        "pressure_difference_hpa": pressure_difference,
        "turbidity_delta": reading.get("turbidity_delta", 0),
        "temperature_delta": reading.get("temperature_delta", 0),
    }

    model = joblib.load(SENSOR_MODEL_PATH)
    frame = pd.DataFrame([row], columns=SENSOR_FEATURES)
    label = model.predict(frame)[0]
    probabilities = dict(zip(model.classes_, model.predict_proba(frame)[0]))
    return {"label": label, "probabilities": probabilities}


def hybrid_decision(sensor_label: str, image_label: str | None = None) -> str:
    if image_label == "biological_threat":
        return "critical_biological_threat"

    sensor_score = RISK_SCORE.get(sensor_label, 0)
    image_score = RISK_SCORE.get(image_label, sensor_score) if image_label else sensor_score
    final_score = max(sensor_score, image_score)

    if final_score >= 2:
        return "hazardous"
    if final_score == 1:
        return "moderate_risk"
    return "safe"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run sensor and hybrid inference.")
    parser.add_argument("--json", required=True, help="Sensor reading JSON string.")
    parser.add_argument("--image-label", default=None, help="Optional CNN output label.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    reading = json.loads(args.json)
    sensor_result = sensor_predict(reading)
    final_label = hybrid_decision(sensor_result["label"], args.image_label)
    print(
        json.dumps(
            {
                "sensor_prediction": sensor_result,
                "image_prediction": args.image_label,
                "final_prediction": final_label,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

