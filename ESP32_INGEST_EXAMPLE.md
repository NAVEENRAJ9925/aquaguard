# ESP32 Sensor Ingestion

Backend endpoint:

```text
POST http://<laptop-ip>:8000/api/ingest/sensor
```

Demo device credentials:

```text
X-Device-Id: ESP32-TANK-001
X-API-Key: dev-secret-001
```

Example JSON body:

```json
{
  "ph": 7.1,
  "turbidity_ntu": 12.5,
  "temperature_c": 28.4,
  "surface_pressure_hpa": 1012.3,
  "bottom_pressure_hpa": 1018.6
}
```

The backend matches `X-Device-Id` to the `devices` table, validates the API key, finds the linked organization, and stores the reading under that organization. When a user logs in, they only see data belonging to their organization.

