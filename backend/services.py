from __future__ import annotations

import random
from datetime import datetime


def classify_reading(reading: dict, thresholds: dict) -> tuple[str, list[str]]:
    reasons: list[str] = []
    danger = 0
    warning = 0

    ph = reading["ph"]
    turbidity = reading["turbidity_ntu"]
    temperature = reading["temperature_c"]
    pressure_diff = reading["pressure_difference_hpa"]

    if ph < thresholds["ph_min"] - 1 or ph > thresholds["ph_max"] + 1:
        danger += 1
        reasons.append("Extreme pH imbalance detected")
    elif ph < thresholds["ph_min"] or ph > thresholds["ph_max"]:
        warning += 1
        reasons.append("pH outside safe range")

    if turbidity >= thresholds["turbidity_danger"]:
        danger += 1
        reasons.append("High turbidity indicates suspended pollutants")
    elif turbidity >= thresholds["turbidity_warn"]:
        warning += 1
        reasons.append("Turbidity is rising above normal")

    if temperature >= thresholds["temperature_danger"]:
        danger += 1
        reasons.append("Thermal discharge risk detected")
    elif temperature >= thresholds["temperature_warn"]:
        warning += 1
        reasons.append("Temperature is above ideal range")

    if pressure_diff >= thresholds["pressure_diff_danger"]:
        danger += 1
        reasons.append("Critical pressure difference detected")
    elif pressure_diff >= thresholds["pressure_diff_warn"]:
        warning += 1
        reasons.append("Pressure variation requires attention")

    if danger or warning >= 3:
        return "hazardous", reasons
    if warning:
        return "moderate_risk", reasons
    return "safe", ["All sensor values are within configured limits"]


def alert_severity(status: str) -> str:
    if status == "hazardous":
        return "critical"
    if status == "moderate_risk":
        return "medium"
    return "info"


def demo_reading() -> dict:
    profile = random.choices(["safe", "moderate", "hazardous"], weights=[5, 3, 2], k=1)[0]
    if profile == "safe":
        ph, turbidity, temp, diff = random.uniform(6.8, 7.8), random.uniform(8, 24), random.uniform(25, 31), random.uniform(4, 10)
    elif profile == "moderate":
        ph, turbidity, temp, diff = random.uniform(6.0, 8.9), random.uniform(30, 58), random.uniform(31, 36), random.uniform(12, 22)
    else:
        ph, turbidity, temp, diff = random.choice([random.uniform(4.7, 5.7), random.uniform(9.2, 10.3)]), random.uniform(68, 105), random.uniform(37, 43), random.uniform(25, 36)
    surface = random.uniform(1010, 1014)
    return {
        "ph": round(ph, 2),
        "turbidity_ntu": round(turbidity, 2),
        "temperature_c": round(temp, 2),
        "surface_pressure_hpa": round(surface, 2),
        "bottom_pressure_hpa": round(surface + diff, 2),
        "generated_at": datetime.utcnow().isoformat(),
    }

