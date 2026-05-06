from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from .security import hash_secret


BASE_DIR = Path(__file__).resolve().parents[1]
UPLOAD_DIR = BASE_DIR / "backend" / "uploads"
DEFAULT_DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/aquaguard"


def database_url() -> str:
    return os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


def _load_psycopg():
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL support requires psycopg. Install dependencies with "
            "`pip install -r requirements.txt`."
        ) from exc
    return psycopg, dict_row


def _to_postgres_placeholders(sql: str) -> str:
    return re.sub(r"\?", "%s", sql)


class PostgresConnection:
    def __init__(self, raw_conn: Any):
        self.raw_conn = raw_conn

    def __enter__(self) -> "PostgresConnection":
        self.raw_conn.__enter__()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.raw_conn.__exit__(exc_type, exc, traceback)

    def execute(self, sql: str, params: tuple | list | None = None):
        return self.raw_conn.execute(_to_postgres_placeholders(sql), params)

    def commit(self) -> None:
        self.raw_conn.commit()

    def rollback(self) -> None:
        self.raw_conn.rollback()


def connect() -> PostgresConnection:
    psycopg, dict_row = _load_psycopg()
    return PostgresConnection(psycopg.connect(database_url(), row_factory=dict_row))


def row_to_dict(row):
    return dict(row) if row else None


def rows_to_dicts(rows):
    return [dict(row) for row in rows]


def init_db() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        create_schema(conn)
        ensure_columns(conn)
        seed(conn)


def create_schema(conn: PostgresConnection) -> None:
    statements = [
        """
        CREATE TABLE IF NOT EXISTS organizations (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            plan TEXT NOT NULL DEFAULT 'Standard'
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            organization_id INTEGER NOT NULL REFERENCES organizations(id),
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS locations (
            id SERIAL PRIMARY KEY,
            organization_id INTEGER NOT NULL REFERENCES organizations(id),
            code TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS devices (
            id SERIAL PRIMARY KEY,
            organization_id INTEGER NOT NULL REFERENCES organizations(id),
            location_id INTEGER NOT NULL REFERENCES locations(id),
            device_id TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            api_key_hash TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            last_seen_at TIMESTAMPTZ,
            registered_by_user_id INTEGER REFERENCES users(id),
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS sensor_readings (
            id SERIAL PRIMARY KEY,
            organization_id INTEGER NOT NULL REFERENCES organizations(id),
            device_id TEXT NOT NULL,
            location_id INTEGER NOT NULL REFERENCES locations(id),
            ph DOUBLE PRECISION NOT NULL,
            turbidity_ntu DOUBLE PRECISION NOT NULL,
            temperature_c DOUBLE PRECISION NOT NULL,
            surface_pressure_hpa DOUBLE PRECISION NOT NULL,
            bottom_pressure_hpa DOUBLE PRECISION NOT NULL,
            pressure_difference_hpa DOUBLE PRECISION NOT NULL,
            sensor_status TEXT NOT NULL,
            final_status TEXT NOT NULL,
            ml_sensor_status TEXT,
            ml_sensor_confidence DOUBLE PRECISION,
            ml_probabilities TEXT,
            prediction_mode TEXT NOT NULL DEFAULT 'sensor',
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS alerts (
            id SERIAL PRIMARY KEY,
            organization_id INTEGER NOT NULL REFERENCES organizations(id),
            device_id TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS image_analyses (
            id SERIAL PRIMARY KEY,
            organization_id INTEGER NOT NULL REFERENCES organizations(id),
            user_id INTEGER NOT NULL REFERENCES users(id),
            device_id TEXT,
            image_path TEXT NOT NULL,
            image_status TEXT NOT NULL,
            confidence DOUBLE PRECISION NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS threshold_settings (
            organization_id INTEGER PRIMARY KEY REFERENCES organizations(id),
            ph_min DOUBLE PRECISION NOT NULL,
            ph_max DOUBLE PRECISION NOT NULL,
            turbidity_warn DOUBLE PRECISION NOT NULL,
            turbidity_danger DOUBLE PRECISION NOT NULL,
            temperature_warn DOUBLE PRECISION NOT NULL,
            temperature_danger DOUBLE PRECISION NOT NULL,
            pressure_diff_warn DOUBLE PRECISION NOT NULL,
            pressure_diff_danger DOUBLE PRECISION NOT NULL
        )
        """,
    ]
    for statement in statements:
        conn.execute(statement)
    conn.commit()


def ensure_columns(conn: PostgresConnection) -> None:
    rows = conn.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_name = 'sensor_readings'
        """
    ).fetchall()
    existing = {row["column_name"] for row in rows}
    columns = {
        "ml_sensor_status": "TEXT",
        "ml_sensor_confidence": "DOUBLE PRECISION",
        "ml_probabilities": "TEXT",
        "prediction_mode": "TEXT NOT NULL DEFAULT 'sensor'",
    }
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE sensor_readings ADD COLUMN {name} {definition}")
    conn.commit()


def seed(conn: PostgresConnection) -> None:
    org = conn.execute("SELECT id FROM organizations LIMIT 1").fetchone()
    if org:
        return

    org_id = conn.execute(
        "INSERT INTO organizations (name, plan) VALUES (?, ?) RETURNING id",
        ("Aqua Research Lab", "Standard"),
    ).fetchone()["id"]

    user_id = conn.execute(
        """
        INSERT INTO users (organization_id, name, email, password_hash, role)
        VALUES (?, ?, ?, ?, ?)
        RETURNING id
        """,
        (org_id, "Project Admin", "admin@aquaguard.local", hash_secret("admin123"), "admin"),
    ).fetchone()["id"]

    location_id = conn.execute(
        """
        INSERT INTO locations (organization_id, code, name, description)
        VALUES (?, ?, ?, ?)
        RETURNING id
        """,
        (org_id, "LAB-TANK-01", "Lab Test Tank", "Controlled tank used for prototype experiments."),
    ).fetchone()["id"]

    conn.execute(
        """
        INSERT INTO devices (organization_id, location_id, device_id, name, api_key_hash, registered_by_user_id)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (org_id, location_id, "ESP32-TANK-001", "Prototype ESP32 Sensor Node", hash_secret("dev-secret-001"), user_id),
    )

    conn.execute(
        """
        INSERT INTO threshold_settings
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (org_id, 6.5, 8.5, 30, 65, 32, 38, 12, 24),
    )
    conn.commit()
