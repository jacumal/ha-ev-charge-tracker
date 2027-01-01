"""Non-circular range estimates with explicit measurement basis."""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite

from .units import convert_unit

MAX_SOURCE_SKEW_SECONDS = 900


def source_time(state):
    value = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    return None


def source_number(state, dimension=None, unit=None):
    if state is None or getattr(state, "attributes", {}).get("restored"):
        return None
    try:
        value = float(state.state)
        if not isfinite(value):
            return None
        actual_unit = str(state.attributes.get("unit_of_measurement") or "")
        if dimension:
            value = convert_unit(value, dimension, actual_unit, unit)
        elif actual_unit.strip() != unit:
            return None
        return value if isfinite(value) else None
    except (TypeError, ValueError, OverflowError):
        return None


def range_projection(soc_state, range_state, now, previous=None):
    """Project the onboard estimate at 100%; don't join asynchronous stale inputs.

    A retained coherent pair is still useful if one source subsequently moves
    ahead of the other; expose its original observation time and age.
    """
    soc = source_number(soc_state, unit="%")
    remaining = source_number(range_state, "distance", "km")
    result = {"projection_basis": "onboard_range_extrapolation", "projection_status": "unavailable",
              "projection_km": None, "source_skew_seconds": None, "source_age_seconds": None,
              "projection_observed_at": None}
    if soc is None or remaining is None or not 0 < soc <= 100 or remaining <= 0:
        return result
    if soc < 5:
        return {**result, "projection_status": "low_soc"}
    soc_at, range_at = source_time(soc_state), source_time(range_state)
    if soc_at and range_at:
        skew = abs((soc_at-range_at).total_seconds())
        age = (now-min(soc_at,range_at)).total_seconds()
        result["source_skew_seconds"] = round(skew, 1)
        if skew > MAX_SOURCE_SKEW_SECONDS or min((now-soc_at).total_seconds(), (now-range_at).total_seconds()) < -60:
            if previous and previous.get("projection_observed_at") and previous.get("projection_km") is not None:
                observed = datetime.fromisoformat(previous["projection_observed_at"])
                return {**previous, "projection_status": "retained", "source_skew_seconds": round(skew, 1),
                        "source_age_seconds": round(max(0,(now-observed).total_seconds()), 1)}
            return {**result, "projection_status": "asynchronous"}
        result.update(projection_status="last_reading" if age>600 else "available",
                      projection_observed_at=min(soc_at,range_at).isoformat(),
                      source_age_seconds=round(max(0,age),1))
    else:
        # Legacy states that did not expose timestamps remain explicitly unverified.
        result["projection_status"] = "unverified_timestamp"
    result["projection_km"] = round(remaining*100/soc, 0)
    return result


def consumption_energy_basis(config):
    """The source is user-declared, except known charger mappings cannot be driving energy."""
    entity = config.get("consumption_total_energy")
    if entity and entity in (config.get("energy_entity"), config.get("dc_energy_entity"), config.get("public_energy_entity")):
        return "charger"
    basis = config.get("consumption_energy_basis", "unspecified")
    return basis if basis in ("vehicle", "charger") else "unspecified"


def consumption_range(config, get_state, now):
    """Independent, indicative range from vehicle consumption and nominal usable capacity.

    A charger counter measures charging input/losses, not driving consumption.
    Use the explicitly vehicle-side six-week mean, or an explicitly classified
    lifetime vehicle counter and odometer. No SoH/efficiency feedback loop.
    """
    answer = {"consumption_range_km": None, "consumption_range_basis": None,
              "consumption_kwh_per_100km": None, "consumption_observed_at": None,
              "consumption_age_seconds": None, "consumption_capacity_kwh": None}
    try:
        capacity = float(config.get("battery_reference_capacity_kwh", 0))
    except (TypeError, ValueError):
        return answer
    if not isfinite(capacity) or not 0 < capacity <= 500:
        return answer
    average_id = config.get("consumption_six_week_average")
    average_state = get_state(average_id) if average_id else None
    average = source_number(average_state,"consumption","kWh/100km")
    basis = "vehicle_average"
    at = source_time(average_state)
    if average is None or not 2 <= average <= 200:
        if consumption_energy_basis(config) != "vehicle":
            return answer
        energy_id, odo_id = config.get("consumption_total_energy"), config.get("odometer_entity")
        energy_state = get_state(energy_id) if energy_id else None
        odo_state = get_state(odo_id) if odo_id else None
        energy = source_number(energy_state,"energy","kWh")
        distance = source_number(odo_state,"distance","km")
        energy_at, distance_at = source_time(energy_state), source_time(odo_state)
        if (energy is None or distance is None or energy<=0 or distance<100 or not energy_at or not distance_at
                or abs((energy_at-distance_at).total_seconds()) > MAX_SOURCE_SKEW_SECONDS):
            return answer
        average = energy/distance*100
        at = min(energy_at,distance_at)
        basis = "vehicle_lifetime"
    if not 2 <= average <= 200 or at is None or (now-at).total_seconds() < -60:
        return answer
    return {**answer, "consumption_range_km": round(capacity/average*100),
            "consumption_range_basis": basis, "consumption_kwh_per_100km": round(average,2),
            "consumption_observed_at": at.isoformat(), "consumption_age_seconds": round(max(0,(now-at).total_seconds()),1),
            "consumption_capacity_kwh": capacity}
