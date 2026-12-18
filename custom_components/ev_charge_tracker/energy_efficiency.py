"""AC/DC charging-efficiency estimates based on measured charger energy and SOC."""

from __future__ import annotations

import math


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def calculate_session_efficiency(record: dict | None, reference_capacity_kwh: float | None) -> dict:
    """Calculate AC-to-DC efficiency without assuming a fixed charging loss.

    AC energy is the configured charger-side session meter. DC energy is
    estimated from the configured battery reference capacity and observed SOC
    delta. This is explicitly an estimate, not a BMS energy measurement.
    """
    result = {
        "status": "collecting",
        "ac_energy_kwh": None,
        "dc_energy_kwh": None,
        "losses_kwh": None,
        "efficiency_pct": None,
        "soc_delta_pct": None,
        "method": "soc_capacity_estimate",
        "estimated": True,
        "capacity_reference_kwh": None,
    }
    if not isinstance(record, dict):
        result["status"] = "no_session"
        return result

    ac = _finite(record.get("energy_kwh")) if record.get("energy_valid") else None
    if ac is None or ac <= 0:
        result["status"] = "missing_ac_energy"
        return result
    result["ac_energy_kwh"] = round(ac, 4)

    capacity = _finite(reference_capacity_kwh)
    if capacity is None or capacity <= 0 or capacity > 500:
        result["status"] = "capacity_not_configured"
        return result
    result["capacity_reference_kwh"] = round(capacity, 3)

    start = _finite(record.get("soc_start"))
    completed = record.get("status") == "completed"
    end = _finite(record.get("soc_end")) if completed else (
        _finite(record.get("soc_last")) or _finite(record.get("soc_max"))
    )
    if start is None or end is None or not (0 <= start <= 100 and 0 <= end <= 100):
        result["status"] = "missing_soc"
        return result
    delta = end - start
    result["soc_delta_pct"] = round(delta, 2)
    if delta < 0.5:
        result["status"] = "below_resolution"
        return result

    dc = capacity * delta / 100
    if not math.isfinite(dc) or dc <= 0:
        result["status"] = "invalid_dc_estimate"
        return result
    efficiency = dc / ac * 100
    # A battery-side estimate greater than the measured charger-side energy
    # is physically inconsistent. Do not clamp it to 100% or hide the mismatch.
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
