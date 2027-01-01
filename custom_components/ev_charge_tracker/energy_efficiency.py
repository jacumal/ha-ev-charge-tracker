"""AC/DC charging-efficiency calculations from measured or estimated battery energy."""

from __future__ import annotations

import math


def _finite(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _direct_battery_energy(record: dict, *, allow_legacy_dc=False):
    """Select only independent battery-side data, never a derived SOC estimate."""
    raw_method = record.get("battery_energy_method", "direct_battery_measurement")
    direct = _finite(record.get("battery_energy_kwh")) if (
        record.get("battery_energy_valid") is True
        and record.get("battery_energy_complete") is not False
        and raw_method in ("direct_battery_measurement", "direct_dc_sensor")
    ) else None
    if direct is not None and direct > 0:
        return direct, raw_method
    if ((allow_legacy_dc or record.get("location_type") == "domestic")
            and record.get("dc_energy_valid") is True
            and (record.get("dc_energy_complete") is True or (allow_legacy_dc and "dc_energy_complete" not in record))
            and (allow_legacy_dc or record.get("dc_energy_source_entity"))
            and (not record.get("dc_energy_source_entity") or record.get("dc_energy_source_entity") != (record.get("energy_input_source_entity") or record.get("energy_source_entity")))):
        direct = _finite(record.get("dc_energy_kwh"))
        if direct is not None and direct > 0:
            return direct, "direct_dc_sensor"
    return None, None


def _soc_sensitivity(capacity, delta, input_energy):
    """Sensitivity to +/- one SOC percentage point only; not a confidence interval."""
    return [round(max(0, delta-1)*capacity/input_energy, 2),
            round((delta+1)*capacity/input_energy, 2)]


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
    if record.get("energy_meter_complete") is False:
        result["status"] = "incomplete_measurement"
        return result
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

    direct_dc, direct_method = _direct_battery_energy(record, allow_legacy_dc=True)
    if direct_dc is not None:
        dc = direct_dc
        result.update({
            "method": direct_method,
            "estimated": False,
            "efficiency_basis": "measured",
            "dc_energy_source_entity": record.get("dc_energy_source_entity"),
        })
    else:
        if record.get("soc_start_quality") == "provisional" or (completed and record.get("soc_end_quality") == "provisional"):
            result["status"] = "provisional_soc"
            return result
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
            "efficiency_basis": "estimated",
            "soc_sensitivity_efficiency_pct": _soc_sensitivity(capacity, delta, ac),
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


# Category-aware model. The legacy calculator above remains available to old
# sessions and integrations until the coordinator migration is complete.
_EFFICIENCY_CATEGORY = {
    ("domestic", "ac"): ("domestic_ac", "domestic_ac_meter"),
    ("domestic", "dc"): ("domestic_dc", "domestic_dc_output"),
    ("public", "ac"): ("public_ac", "public_ac_output"),
    ("public", "dc"): ("public_dc", "public_dc_output"),
}



def public_receipt_energy_kwh(record: dict) -> float | None:
    """Optional user-entered charger delivery total, only for closed public sessions."""
    if record.get("location_type") != "public" or record.get("status") != "completed" or not record.get("ended_at"):
        return None
    raw = record.get("public_receipt_energy_kwh")
    if isinstance(raw, bool):
        return None
    value = _finite(raw)
    return value if value is not None and value > 0 else None


def public_charger_input(record: dict) -> tuple[float | None, str | None]:
    """Validated charger measurement first, then the completed session ticket."""
    if record.get("location_type") != "public":
        return None, None
    raw = record.get("energy_input_kwh")
    value = _finite(raw) if not isinstance(raw, bool) else None
    if (value is not None and value > 0 and record.get("energy_input_valid") is True
            and record.get("energy_measurement_point_verified") is True
            and record.get("measurement_quality") == "validated"):
        return value, "charger_meter"
    receipt = public_receipt_energy_kwh(record)
    return (receipt, "charger_receipt") if receipt is not None else (None, None)


def public_charger_input_kwh(record: dict) -> float | None:
    """Valid charger counter first; otherwise independently entered receipt total."""
    return public_charger_input(record)[0]


def session_reported_energy(record: dict) -> tuple[float | None, str | None]:
    """Choose one reported session total without mutating raw telemetry.

    Without charger input, retain the vehicle's observed energy as a separate
    source (potentially partial), never as charger-side energy for efficiency
    or €/kWh. SOC estimates are not reported energy.
    """
    delivered, source = public_charger_input(record)
    if delivered is not None:
        return delivered, source
    raw = record.get("energy_kwh")
    value = _finite(raw) if not isinstance(raw, bool) else None
    if record.get("energy_valid") is False or value is None or value < 0:
        return None, None
    if record.get("location_type") == "public":
        return value, "vehicle_telemetry"
    return value, "session_meter"


def calculate_categorized_session_efficiency(
    record: dict | None,
    reference_capacity_kwh: float | None,
) -> dict:
    """Calculate efficiency only when category and meter boundary are explicit.

    Input energy is always measured at the declared charger-side boundary.
    Battery energy may be measured directly or estimated from SOC delta and
    reference capacity. Unknown boundaries and incomplete public telemetry
    are deliberately withheld instead of being assigned a plausible value.
    """
    result = {
        "status": "no_session" if not isinstance(record, dict) else "collecting",
        "category": None,
        "input_energy_kwh": None,
        "battery_energy_kwh": None,
        "losses_kwh": None,
        "efficiency_pct": None,
        "input_energy_method": None,
        "battery_energy_method": None,
        "measurement_point": None,
        "measurement_quality": None,
        "estimated": None,
        "capacity_reference_kwh": None,
        "soc_delta_pct": None,
    }
    if not isinstance(record, dict):
        return result

    location = record.get("location_type")
    charging_type = record.get("charging_type")
    classification = _EFFICIENCY_CATEGORY.get((location, charging_type))
    if classification is None:
        result["status"] = "unknown_category"
        return result

    category, expected_point = classification
    result["category"] = category
    point = record.get("energy_measurement_point")
    receipt = public_receipt_energy_kwh(record)
    auto_value = _finite(record.get("energy_input_kwh"))
    auto_valid = (
        point == expected_point and record.get("energy_measurement_point_verified") is True
        and record.get("energy_input_valid") is True and auto_value is not None and auto_value > 0
        and record.get("measurement_quality") == "validated"
    )
    manual_receipt = receipt is not None and not auto_valid
    # A receipt is user-reported, not an automatically validated meter.
    # It identifies the charger output by the already established AC/DC category;
    # never write it into the original meter fields.
    result["measurement_point"] = expected_point if manual_receipt else point
    if not manual_receipt:
        if point != expected_point:
            result["status"] = "unknown_measurement_point"
            return result
        if record.get("energy_measurement_point_verified") is not True:
            result["status"] = "unverified_measurement_point"
            return result

    if manual_receipt:
        input_energy, input_valid, input_method = receipt, True, "manual_public_charger_receipt"
    elif category == "domestic_ac":
        input_energy = _finite(record.get("energy_input_kwh"))
        if input_energy is None:
            input_energy = _finite(record.get("energy_kwh"))
        input_valid = record.get("energy_input_valid", record.get("energy_valid", False))
        input_method = record.get("energy_input_method", "domestic_charger_energy_counter")
    else:
        # Public OTA power integration is vehicle-side telemetry, not energy
        # delivered by the charger. Public efficiency requires an explicit,
        # validated charger-side counter pair; never fall back to
        # public_energy_kwh or public_energy_valid.
        input_energy = _finite(record.get("energy_input_kwh"))
        input_valid = record.get("energy_input_valid") is True
        input_method = record.get("energy_input_method")

    if category == "domestic_ac" and record.get("energy_meter_complete") is False:
        result["status"] = "incomplete_measurement"
        return result
    if not input_valid or input_energy is None or input_energy <= 0:
        result["status"] = "missing_input_energy"
        return result
    result["input_energy_kwh"] = round(input_energy, 4)
    result["input_energy_method"] = input_method

    quality = "user_reported" if manual_receipt else record.get("measurement_quality")
    result["measurement_quality"] = quality
    if category != "domestic_ac" and quality != "validated" and not manual_receipt:
        result["status"] = "incomplete_measurement"
        return result

    battery_energy, battery_method = _direct_battery_energy(record)
    if battery_energy is not None:
        estimated = False
    else:
        if record.get("soc_start_quality") == "provisional" or (record.get("status") == "completed" and record.get("soc_end_quality") == "provisional"):
            result["status"] = "provisional_soc"
            return result
        start = _finite(record.get("soc_start"))
        completed = record.get("status") == "completed"
        end = _finite(record.get("soc_end")) if completed else _finite(record.get("soc_last"))
        if not completed and end is None:
            end = _finite(record.get("soc_max"))
        if start is None or end is None or not (0 <= start <= 100 and 0 <= end <= 100):
            result["status"] = "missing_soc"
            return result
        delta = end - start
        result["soc_delta_pct"] = round(delta, 2)
        if delta < 0.5:
            result["status"] = "below_resolution" if delta >= 0 else "invalid_soc_delta"
            return result
        capacity = _finite(record.get("public_estimate_capacity_kwh", reference_capacity_kwh) if location == "public" else reference_capacity_kwh)
        if capacity is None or capacity <= 0 or capacity > 500:
            result["status"] = "capacity_not_configured"
            return result
        battery_energy = capacity * delta / 100
        result["capacity_reference_kwh"] = round(capacity, 3)
        result["soc_sensitivity_efficiency_pct"] = _soc_sensitivity(capacity, delta, input_energy)
        battery_method = "soc_capacity_estimate"
        estimated = True

    if not math.isfinite(battery_energy) or battery_energy <= 0:
        result["status"] = "invalid_battery_energy"
        return result

    efficiency = battery_energy / input_energy * 100
    if not math.isfinite(efficiency) or efficiency > 100:
        result.update({
            "status": "inconsistent_energy",
            "battery_energy_kwh": round(battery_energy, 4),
            "battery_energy_method": battery_method,
            "estimated": estimated,
        })
        return result

    completed = record.get("status") == "completed"
    result.update({
        "status": "available" if completed else "in_progress",
        "battery_energy_kwh": round(battery_energy, 4),
        "battery_energy_method": battery_method,
        "efficiency_basis": "estimated" if estimated else "measured",
        "losses_kwh": round(input_energy - battery_energy, 4),
        "efficiency_pct": round(efficiency, 2),
        "estimated": estimated,
    })
    return result
