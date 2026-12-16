"""Lightweight, conservative battery-health estimation helpers.

Only completed sessions with plausible SOC and AC-energy deltas are considered.
The V2C energy meter measures energy drawn from the grid, so an explicit
charging-efficiency factor is required before deriving stored battery capacity.
"""

from __future__ import annotations

from statistics import median

DEFAULT_CHARGING_EFFICIENCY = 0.90
MIN_SOC_DELTA = 15.0
MIN_ENERGY_KWH = 5.0
MAX_ENERGY_KWH = 120.0
MAX_SESSION_HOURS = 36.0
MAX_SAMPLES = 30


def _finite_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def session_capacity_sample(record: dict, efficiency: float = DEFAULT_CHARGING_EFFICIENCY):
    """Return a conservative stored-capacity estimate (kWh), or None.

    Efficiency is an explicit modelling assumption, not a measured vehicle
    property. The caller must expose it as an assumption in diagnostics.
    """
    if not isinstance(record, dict) or record.get("status") != "completed":
        return None
    energy = _finite_number(record.get("energy_kwh"))
    soc_start = _finite_number(record.get("soc_start"))
    soc_end = _finite_number(record.get("soc_end"))
    if not record.get("energy_valid") or None in (energy, soc_start, soc_end):
        return None
    if not (MIN_ENERGY_KWH <= energy <= MAX_ENERGY_KWH):
        return None
    if not (0 <= soc_start <= 100 and 0 <= soc_end <= 100):
        return None
    delta_soc = soc_end - soc_start
    if not (MIN_SOC_DELTA <= delta_soc <= 90):
        return None
    efficiency_value = _finite_number(efficiency)
    if efficiency_value is None or not (0 < efficiency_value <= 1):
        return None
    try:
        from datetime import datetime
        started = datetime.fromisoformat(record.get("started_at") or "")
        ended = datetime.fromisoformat(record.get("ended_at") or "")
        elapsed = (ended - started).total_seconds() / 3600
    except (TypeError, ValueError):
        return None
    if not (0 < elapsed <= MAX_SESSION_HOURS):
        return None
    # Convert grid energy to estimated energy stored in the traction battery.
    return round(energy * efficiency_value / (delta_soc / 100), 3)


def estimate_battery_health(records, reference_capacity_kwh: float, efficiency: float = DEFAULT_CHARGING_EFFICIENCY):
    """Summarize recent valid samples using a median and bounded history."""
    reference = _finite_number(reference_capacity_kwh)
    efficiency_value = _finite_number(efficiency)
    samples = [
        value for record in (records or [])
        if (value := session_capacity_sample(record, efficiency)) is not None
    ][:MAX_SAMPLES]
    if len(samples) < 3:
        return {"soh": None, "capacity_kwh": None, "degradation_kwh": None, "samples": len(samples), "confidence": "insufficient"}
    # Median rejects isolated outliers without a costly statistical dependency.
    capacity = median(samples)
    confidence = "low" if len(samples) < 6 else "medium" if len(samples) < 12 else "good"
    # Capacity can be estimated without a nominal reference, but SOH cannot.
    if reference is None or reference <= 0:
        return {
            "soh": None, "capacity_kwh": round(capacity, 2),
            "degradation_kwh": None, "samples": len(samples),
            "confidence": confidence, "efficiency_assumption": efficiency_value,
        }
    soh = max(0.0, min(100.0, capacity / reference * 100))
    return {
        "soh": round(soh, 1),
        "capacity_kwh": round(capacity, 2),
        "degradation_kwh": round(max(0.0, reference - capacity), 2),
        "reference_capacity_kwh": reference,
        "samples": len(samples),
        "confidence": confidence,
        "efficiency_assumption": efficiency_value,
    }
