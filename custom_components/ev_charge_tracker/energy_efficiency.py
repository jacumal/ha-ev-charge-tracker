"""AC/DC charging-efficiency calculations from measured or estimated battery energy."""

from __future__ import annotations

import math


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def calculate_session_efficiency(record: dict | None, reference_capacity_kwh: float | None) -> dict:
    """Compare measured charger-side energy with battery-side energy.

    A valid direct DC session counter takes priority. If it is unavailable,
    DC energy is estimated from reference capacity × observed SOC delta.
    No fixed charging-efficiency factor is applied.
    """
    result = {
        "status": "collecting",
        "ac_energy_kwh": None,
        "dc_energy_kwh": None,
        "losses_kwh": None,
        "efficiency_pct": None,
        "soc_delta_pct": None,
        "method": None,
        "estimated": None,
        "capacity_reference_kwh": None,
    }
    if not isinstance(record, dict):
        result["status"] = "no_session"
        return result

    ac = _finite(record.get("energy_kwh")) if record.get("energy_valid") and record.get("energy_efficiency_ac_valid", True) else None
    if ac is None or ac <= 0:
        result["status"] = "missing_ac_energy"
        return result
    result["ac_energy_kwh"] = round(ac, 4)

    start = _finite(record.get("soc_start"))
    completed = record.get("status") == "completed"
    end = _finite(record.get("soc_end")) if completed else (
        _finite(record.get("soc_last")) or _finite(record.get("soc_max"))
    )
    if start is not None and end is not None and 0 <= start <= 100 and 0 <= end <= 100:
        result["soc_delta_pct"] = round(end - start, 2)

    direct_dc = _finite(record.get("dc_energy_kwh")) if record.get("dc_energy_valid") else None
    if direct_dc is not None and direct_dc > 0:
        dc = direct_dc
        result.update({
            "method": "direct_dc_sensor",
            "estimated": False,
            "dc_energy_source_entity": record.get("dc_energy_source_entity"),
        })
    else:
        capacity = _finite(reference_capacity_kwh)
        if capacity is None or capacity <= 0 or capacity > 500:
            result["status"] = "capacity_not_configured"
            return result
        result["capacity_reference_kwh"] = round(capacity, 3)
        delta = result["soc_delta_pct"]
        if delta is None:
            result["status"] = "missing_soc"
            return result
        if delta < 0.5:
            result["status"] = "below_resolution"
            return result
        dc = capacity * delta / 100
        if not math.isfinite(dc) or dc <= 0:
            result["status"] = "invalid_dc_estimate"
            return result
        result.update({
            "method": "soc_capacity_estimate",
            "estimated": True,
        })

    efficiency = dc / ac * 100
    # A battery-side value above the charger-side meter is physically
    # inconsistent. Do not clamp it to 100% or hide the mismatch.
    if not math.isfinite(efficiency) or efficiency > 100:
        result.update({
            "status": "inconsistent_energy",
            "dc_energy_kwh": round(dc, 4),
        })
        return result

    result.update({
        "status": "available" if completed else "in_progress",
        "dc_energy_kwh": round(dc, 4),
        "losses_kwh": round(ac - dc, 4),
        "efficiency_pct": round(efficiency, 2),
    })
    return result
