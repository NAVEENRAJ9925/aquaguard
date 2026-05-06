from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
MODEL_DIR = ROOT_DIR / "models"

SENSOR_DATA_DIR = DATA_DIR / "sensor"
IMAGE_DATA_DIR = DATA_DIR / "images"

SENSOR_MODEL_PATH = MODEL_DIR / "sensor_water_quality_model.joblib"
SENSOR_METADATA_PATH = MODEL_DIR / "sensor_water_quality_metadata.json"
IMAGE_MODEL_PATH = MODEL_DIR / "image_water_quality_model.keras"
IMAGE_METADATA_PATH = MODEL_DIR / "image_water_quality_metadata.json"

SENSOR_FEATURES = [
    "ph",
    "turbidity_ntu",
    "temperature_c",
    "surface_pressure_hpa",
    "bottom_pressure_hpa",
    "pressure_difference_hpa",
    "turbidity_delta",
    "temperature_delta",
]

SENSOR_LABELS = ["safe", "moderate", "hazardous"]
IMAGE_LABELS = [
    "clean_water",
    "moderate_risk",
    "hazardous_condition",
    "biological_threat",
]

