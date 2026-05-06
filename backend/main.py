from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .database import UPLOAD_DIR, connect, init_db, row_to_dict, rows_to_dicts
from .security import create_token, verify_secret, decode_token
from .services import alert_severity, classify_reading, demo_reading
from src.config import IMAGE_LABELS, IMAGE_METADATA_PATH, IMAGE_MODEL_PATH, SENSOR_METADATA_PATH
from src.hybrid.inference import hybrid_decision, sensor_predict


ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT / "frontend"
LIVE_SENSOR_WINDOW_SECONDS = 6
security = HTTPBearer()
app = FastAPI(title="AquaGuard Edge AI API")
_image_model = None

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def no_cache_assets(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


class LoginRequest(BaseModel):
    email: str
    password: str


class SensorIngest(BaseModel):
    ph: float = Field(ge=0, le=14)
    turbidity_ntu: float = Field(ge=0)
    temperature_c: float
    surface_pressure_hpa: float
    bottom_pressure_hpa: float


class DeviceCreate(BaseModel):
    device_id: str
    name: str
    location_id: int
    api_key: str


class ThresholdUpdate(BaseModel):
    ph_min: float
    ph_max: float
    turbidity_warn: float
    turbidity_danger: float
    temperature_warn: float
    temperature_danger: float
    pressure_diff_warn: float
    pressure_diff_danger: float


def normalize_sensor_result(result: dict) -> dict:
    probabilities = {
        label: float(probability)
        for label, probability in result["probabilities"].items()
    }
    label = result["label"]
    return {
        "label": label,
        "status": "moderate_risk" if label == "moderate" else label,
        "confidence": max(probabilities.values()) if probabilities else 0,
        "probabilities": probabilities,
    }


def classify_image_name(filename: str) -> dict:
    lowered = filename.lower()
    if "algae" in lowered or "green" in lowered:
        status, confidence = "biological_threat", 0.78
    elif "dirty" in lowered or "oil" in lowered or "hazard" in lowered:
        status, confidence = "hazardous_condition", 0.74
    elif "mud" in lowered or "moderate" in lowered:
        status, confidence = "moderate_risk", 0.69
    else:
        status, confidence = "clean_water", 0.62
    return {"status": status, "confidence": confidence}


def load_image_model():
    global _image_model
    if _image_model is None:
        if not IMAGE_MODEL_PATH.exists():
            return None
        import tensorflow as tf

        _image_model = tf.keras.models.load_model(IMAGE_MODEL_PATH)
    return _image_model


def classify_image_file(path: Path) -> dict:
    model = load_image_model()
    if model is None:
        result = classify_image_name(path.name)
        return {**result, "source": "filename_fallback"}

    import numpy as np
    import tensorflow as tf

    image = tf.keras.utils.load_img(path, target_size=(224, 224))
    array = tf.keras.utils.img_to_array(image)
    batch = np.expand_dims(array, axis=0)
    probabilities = model.predict(batch, verbose=0)[0]
    best_index = int(np.argmax(probabilities))
    probability_map = {
        label: float(probability)
        for label, probability in zip(IMAGE_LABELS, probabilities)
    }
    return {
        "status": IMAGE_LABELS[best_index],
        "confidence": float(probabilities[best_index]),
        "probabilities": probability_map,
        "source": "cnn",
    }


def read_json_file(path: Path) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def latest_reading(conn, organization_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM sensor_readings WHERE organization_id = ? ORDER BY id DESC LIMIT 1",
        (organization_id,),
    ).fetchone()
    return row_to_dict(row)


def is_recent_timestamp(value: str | None) -> bool:
    if not value:
        return False
    if isinstance(value, datetime):
        created_at = value
    else:
        created_at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - created_at.astimezone(timezone.utc) <= timedelta(seconds=LIVE_SENSOR_WINDOW_SECONDS)


def is_live_reading(reading: dict | None) -> bool:
    return bool(reading) and is_recent_timestamp(reading.get("created_at"))


@app.on_event("startup")
def startup() -> None:
    init_db()


def current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> dict:
    try:
        payload = decode_token(credentials.credentials)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    with connect() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ? AND is_active = TRUE", (payload["user_id"],)).fetchone()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return row_to_dict(user)


def require_admin(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


def thresholds(conn, organization_id: int) -> dict:
    row = conn.execute("SELECT * FROM threshold_settings WHERE organization_id = ?", (organization_id,)).fetchone()
    return row_to_dict(row)


def persist_reading(conn, device: dict, payload: SensorIngest) -> dict:
    pressure_difference = payload.bottom_pressure_hpa - payload.surface_pressure_hpa
    reading = payload.model_dump()
    reading["pressure_difference_hpa"] = pressure_difference
    threshold_status, reasons = classify_reading(reading, thresholds(conn, device["organization_id"]))
    ml_result = normalize_sensor_result(sensor_predict(reading))
    status = ml_result["status"]
    conn.execute(
        """
        INSERT INTO sensor_readings
        (organization_id, device_id, location_id, ph, turbidity_ntu, temperature_c,
         surface_pressure_hpa, bottom_pressure_hpa, pressure_difference_hpa, sensor_status, final_status,
         ml_sensor_status, ml_sensor_confidence, ml_probabilities, prediction_mode)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            device["organization_id"],
            device["device_id"],
            device["location_id"],
            payload.ph,
            payload.turbidity_ntu,
            payload.temperature_c,
            payload.surface_pressure_hpa,
            payload.bottom_pressure_hpa,
            pressure_difference,
            status,
            status,
            ml_result["status"],
            ml_result["confidence"],
            json.dumps(ml_result["probabilities"]),
            "sensor",
        ),
    )
    conn.execute("UPDATE devices SET last_seen_at = CURRENT_TIMESTAMP WHERE device_id = ?", (device["device_id"],))
    if status != "safe":
        conn.execute(
            "INSERT INTO alerts (organization_id, device_id, severity, message) VALUES (?, ?, ?, ?)",
            (device["organization_id"], device["device_id"], alert_severity(status), "; ".join(reasons)),
        )
    conn.commit()
    return {
        "status": status,
        "threshold_status": threshold_status,
        "ml_sensor_prediction": ml_result,
        "pressure_difference_hpa": round(pressure_difference, 2),
        "reasons": reasons,
    }


@app.post("/api/auth/login")
def login(payload: LoginRequest) -> dict:
    with connect() as conn:
        user = conn.execute("SELECT * FROM users WHERE email = ? AND is_active = TRUE", (payload.email,)).fetchone()
        if not user or not verify_secret(payload.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        org = conn.execute("SELECT * FROM organizations WHERE id = ?", (user["organization_id"],)).fetchone()
    token = create_token({"user_id": user["id"], "organization_id": user["organization_id"], "role": user["role"]})
    return {"token": token, "user": public_user(row_to_dict(user), row_to_dict(org))}


@app.get("/api/auth/me")
def me(user: dict = Depends(current_user)) -> dict:
    with connect() as conn:
        org = conn.execute("SELECT * FROM organizations WHERE id = ?", (user["organization_id"],)).fetchone()
    return public_user(user, row_to_dict(org))


def public_user(user: dict, org: dict) -> dict:
    return {
        "id": user["id"],
        "name": user["name"],
        "email": user["email"],
        "role": user["role"],
        "organization": org,
    }


@app.post("/api/ingest/sensor")
def ingest_sensor(
    payload: SensorIngest,
    x_device_id: str = Header(...),
    x_api_key: str = Header(...),
) -> dict:
    with connect() as conn:
        device = conn.execute("SELECT * FROM devices WHERE device_id = ? AND status = 'active'", (x_device_id,)).fetchone()
        if not device or not verify_secret(x_api_key, device["api_key_hash"]):
            raise HTTPException(status_code=401, detail="Invalid device credentials")
        result = persist_reading(conn, row_to_dict(device), payload)
    return {"message": "Sensor data received", **result}


@app.post("/api/demo/sensor")
def generate_demo_reading(user: dict = Depends(current_user)) -> dict:
    payload = SensorIngest(**demo_reading())
    with connect() as conn:
        device = conn.execute(
            "SELECT * FROM devices WHERE organization_id = ? ORDER BY id LIMIT 1",
            (user["organization_id"],),
        ).fetchone()
        result = persist_reading(conn, row_to_dict(device), payload)
    return {"reading": payload.model_dump(), **result}


@app.get("/api/devices")
def devices(user: dict = Depends(current_user)) -> list[dict]:
    with connect() as conn:
        rows = rows_to_dicts(
            conn.execute(
                """
                SELECT d.*, l.name AS location_name, l.code AS location_code
                FROM devices d JOIN locations l ON l.id = d.location_id
                WHERE d.organization_id = ?
                ORDER BY d.id
                """,
                (user["organization_id"],),
            ).fetchall()
        )
    for device in rows:
        device["registered_status"] = device["status"]
        device["status"] = (
            "active"
            if device["registered_status"] == "active" and is_recent_timestamp(device.get("last_seen_at"))
            else "inactive"
        )
        device["is_live"] = device["status"] == "active"
    return rows


@app.post("/api/devices")
def create_device(payload: DeviceCreate, user: dict = Depends(require_admin)) -> dict:
    from .security import hash_secret

    with connect() as conn:
        conn.execute(
            """
            INSERT INTO devices (organization_id, location_id, device_id, name, api_key_hash, registered_by_user_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user["organization_id"], payload.location_id, payload.device_id, payload.name, hash_secret(payload.api_key), user["id"]),
        )
        conn.commit()
    return {"message": "Device registered"}


@app.get("/api/locations")
def locations(user: dict = Depends(current_user)) -> list[dict]:
    with connect() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM locations WHERE organization_id = ?", (user["organization_id"],)).fetchall())


@app.get("/api/sensor/latest")
def latest_sensor(user: dict = Depends(current_user)) -> dict | None:
    with connect() as conn:
        reading = latest_reading(conn, user["organization_id"])
    if not is_live_reading(reading):
        return None
    if reading and reading.get("ml_probabilities"):
        reading["ml_probabilities"] = json.loads(reading["ml_probabilities"])
    reading["is_live"] = True
    return reading


@app.get("/api/sensor/history")
def sensor_history(limit: int = 50, user: dict = Depends(current_user)) -> list[dict]:
    with connect() as conn:
        return rows_to_dicts(
            conn.execute(
                "SELECT * FROM sensor_readings WHERE organization_id = ? ORDER BY id DESC LIMIT ?",
                (user["organization_id"], limit),
            ).fetchall()
        )


@app.get("/api/alerts")
def alerts(user: dict = Depends(current_user)) -> list[dict]:
    with connect() as conn:
        return rows_to_dicts(
            conn.execute(
                "SELECT * FROM alerts WHERE organization_id = ? ORDER BY id DESC LIMIT 30",
                (user["organization_id"],),
            ).fetchall()
        )


@app.post("/api/image/upload")
def upload_image(file: UploadFile = File(...), user: dict = Depends(current_user)) -> dict:
    safe_name = file.filename.replace("/", "_").replace("\\", "_")
    target = UPLOAD_DIR / safe_name
    with target.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    image_result = classify_image_file(target)
    status = image_result["status"]
    confidence = image_result["confidence"]

    with connect() as conn:
        conn.execute(
            "INSERT INTO image_analyses (organization_id, user_id, image_path, image_status, confidence) VALUES (?, ?, ?, ?, ?)",
            (user["organization_id"], user["id"], str(target), status, confidence),
        )
        conn.commit()
    return {
        "image_status": status,
        "confidence": confidence,
        "probabilities": image_result.get("probabilities", {}),
        "source": image_result["source"],
        "note": "Real CNN model active." if image_result["source"] == "cnn" else "CNN model missing: filename fallback active.",
    }


@app.post("/api/predict")
def predict(
    mode: str = Form("hybrid"),
    ph: float | None = Form(None),
    turbidity_ntu: float | None = Form(None),
    temperature_c: float | None = Form(None),
    surface_pressure_hpa: float | None = Form(None),
    bottom_pressure_hpa: float | None = Form(None),
    turbidity_delta: float = Form(0),
    temperature_delta: float = Form(0),
    file: UploadFile | None = File(None),
    user: dict = Depends(current_user),
) -> dict:
    mode = mode.lower()
    if mode not in {"sensor", "image", "hybrid"}:
        raise HTTPException(status_code=400, detail="Mode must be sensor, image, or hybrid")

    sensor_result = None
    if mode in {"sensor", "hybrid"}:
        missing = [
            name
            for name, value in {
                "ph": ph,
                "turbidity_ntu": turbidity_ntu,
                "temperature_c": temperature_c,
                "surface_pressure_hpa": surface_pressure_hpa,
                "bottom_pressure_hpa": bottom_pressure_hpa,
            }.items()
            if value is None
        ]
        if missing:
            raise HTTPException(status_code=400, detail=f"Manual sensor fields are required: {', '.join(missing)}")
        reading = {
            "ph": ph,
            "turbidity_ntu": turbidity_ntu,
            "temperature_c": temperature_c,
            "surface_pressure_hpa": surface_pressure_hpa,
            "bottom_pressure_hpa": bottom_pressure_hpa,
            "turbidity_delta": turbidity_delta,
            "temperature_delta": temperature_delta,
        }
        ml_result = normalize_sensor_result(sensor_predict(reading))
        sensor_result = {**ml_result, "reading": reading}

    image_result = None
    if mode in {"image", "hybrid"}:
        if file is None:
            raise HTTPException(status_code=400, detail="Upload an image for image or hybrid prediction")
        safe_name = file.filename.replace("/", "_").replace("\\", "_")
        target = UPLOAD_DIR / safe_name
        with target.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        classified = classify_image_file(target)
        image_result = {
            "status": classified["status"],
            "confidence": classified["confidence"],
            "probabilities": classified.get("probabilities", {}),
            "image_path": str(target),
            "source": classified["source"],
            "note": "Real CNN model active." if classified["source"] == "cnn" else "CNN model missing: filename fallback active.",
        }
        with connect() as conn:
            conn.execute(
                "INSERT INTO image_analyses (organization_id, user_id, image_path, image_status, confidence) VALUES (?, ?, ?, ?, ?)",
                (user["organization_id"], user["id"], str(target), image_result["status"], image_result["confidence"]),
            )
            conn.commit()

    if mode == "sensor":
        final_status = sensor_result["status"]
    elif mode == "image":
        final_status = image_result["status"]
    else:
        sensor_label = "moderate" if sensor_result["status"] == "moderate_risk" else sensor_result["status"]
        final_status = hybrid_decision(sensor_label, image_result["status"])

    return {
        "mode": mode,
        "final_status": final_status,
        "sensor_prediction": sensor_result,
        "image_prediction": image_result,
    }


@app.get("/api/image/history")
def image_history(user: dict = Depends(current_user)) -> list[dict]:
    with connect() as conn:
        return rows_to_dicts(
            conn.execute(
                "SELECT * FROM image_analyses WHERE organization_id = ? ORDER BY id DESC LIMIT 20",
                (user["organization_id"],),
            ).fetchall()
        )


@app.get("/api/settings/thresholds")
def get_thresholds(user: dict = Depends(current_user)) -> dict:
    with connect() as conn:
        return thresholds(conn, user["organization_id"])


@app.patch("/api/settings/thresholds")
def update_thresholds(payload: ThresholdUpdate, user: dict = Depends(require_admin)) -> dict:
    values = payload.model_dump()
    with connect() as conn:
        conn.execute(
            """
            UPDATE threshold_settings SET
            ph_min = ?, ph_max = ?, turbidity_warn = ?, turbidity_danger = ?,
            temperature_warn = ?, temperature_danger = ?, pressure_diff_warn = ?, pressure_diff_danger = ?
            WHERE organization_id = ?
            """,
            (
                values["ph_min"],
                values["ph_max"],
                values["turbidity_warn"],
                values["turbidity_danger"],
                values["temperature_warn"],
                values["temperature_danger"],
                values["pressure_diff_warn"],
                values["pressure_diff_danger"],
                user["organization_id"],
            ),
        )
        conn.commit()
    return {"message": "Thresholds updated"}


@app.get("/api/reports/summary")
def report_summary(user: dict = Depends(current_user)) -> dict:
    with connect() as conn:
        summary = row_to_dict(
            conn.execute(
                """
                SELECT COUNT(*) AS readings, AVG(ph) AS avg_ph, MAX(turbidity_ntu) AS max_turbidity,
                       AVG(temperature_c) AS avg_temperature,
                       SUM(CASE WHEN final_status != 'safe' THEN 1 ELSE 0 END) AS risk_events
                FROM sensor_readings WHERE organization_id = ?
                """,
                (user["organization_id"],),
            ).fetchone()
        )
        alert_count = conn.execute("SELECT COUNT(*) AS count FROM alerts WHERE organization_id = ?", (user["organization_id"],)).fetchone()["count"]
        device_count = conn.execute("SELECT COUNT(*) AS count FROM devices WHERE organization_id = ?", (user["organization_id"],)).fetchone()["count"]
    return {
        **summary,
        "alerts": alert_count,
        "devices": device_count,
        "models": {
            "sensor": read_json_file(SENSOR_METADATA_PATH),
            "image": read_json_file(IMAGE_METADATA_PATH),
        },
    }


app.mount("/assets", StaticFiles(directory=FRONTEND_DIR), name="assets")


@app.get("/{path:path}")
def frontend(path: str):
    file_path = FRONTEND_DIR / path
    if path and file_path.exists() and file_path.is_file():
        return FileResponse(file_path)
    return FileResponse(FRONTEND_DIR / "index.html")
