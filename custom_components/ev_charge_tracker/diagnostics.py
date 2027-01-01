"""Privacy-preserving diagnostic summary for ChargeTrack support.

The download is intentionally built from allow-listed enums, booleans and
counts. Never include a full config entry, session record, raw device state,
entity name/ID, user name, timestamp, vehicle location, price or credentials.
"""
from __future__ import annotations

from collections import Counter

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN

NORMALIZED_STATES = frozenset({
    "idle", "disconnected", "connected", "charging", "paused", "stop",
    "pending_finalization", "completed", "unavailable", "needs_attention",
    "not_configured", "error", "unknown",
})
SOC_QUALITY = frozenset({"confirmed", "corroborated", "early_observation",
                         "provisional", "late_observation", "missing"})
MEASUREMENT_QUALITY = frozenset({"complete", "partial", "validated",
                                 "not_measured", "unavailable", "unknown"})
SOURCE_ROLES = (
    "charging_entity", "plugged_entity", "energy_entity", "power_entity",
    "dc_energy_entity", "soc_entity", "soc_target_entity", "odometer_entity",
    "charging_confirm_entity", "parked_entity", "range_entity", "range_cltc_entity",
    "consumption_total_energy", "consumption_six_week_average", "bms_soh_entity",
    "price_entity", "public_charging_entity", "public_power_entity",
    "public_soc_entity", "public_ac_cable_entity", "public_dc_cable_entity",
    "public_energy_entity", "public_voltage_entity", "public_current_entity",
    "public_range_entity", "public_range_cltc_entity",
)


def _enum(value, allowed):
    return value if isinstance(value, str) and value in allowed else "unknown"


def _source_status(hass, entity):
    if not isinstance(entity, str) or not entity:
        return "not_configured"
    state = hass.states.get(entity)
    if state is None:
        return "missing"
    if state.attributes.get("restored"):
        return "restored"
    if state.state in ("unknown", "unavailable"):
        return state.state
    if state.state in ("none", ""):
        return "unknown"
    return "available"


def _quality_summary(history):
    output = {"sessions": 0, "categories": Counter(), "soc_start": Counter(),
              "soc_end": Counter(), "energy_meter": Counter(), "public_measurement": Counter(),
              "cost_status": Counter(), "ticket_sessions": 0}
    for record in history or []:
        if not isinstance(record, dict) or record.get("status") != "completed":
            continue
        output["sessions"] += 1
        location = _enum(record.get("location_type"), {"domestic", "public"})
        kind = _enum(record.get("charging_type"), {"ac", "dc"})
        output["categories"][f"{location}_{kind}"] += 1
        output["soc_start"][_enum(record.get("soc_start_quality"), SOC_QUALITY)] += 1
        output["soc_end"][_enum(record.get("soc_end_quality"), SOC_QUALITY)] += 1
        complete = record.get("energy_meter_complete")
        output["energy_meter"]["complete" if complete is True else "partial" if complete is False else "legacy_or_unknown"] += 1
        output["public_measurement"][_enum(record.get("energy_measurement_status"), MEASUREMENT_QUALITY)] += 1
        output["cost_status"][_enum(record.get("cost_status"), {"complete", "partial", "unknown"})] += 1
        if isinstance(record.get("public_receipt_energy_kwh"), (int, float)) and record["public_receipt_energy_kwh"] > 0:
            output["ticket_sessions"] += 1
    return {key: dict(value) if isinstance(value, Counter) else value for key, value in output.items()}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Return a shareable diagnostic summary without identifiable telemetry."""
    config = {**entry.data, **entry.options}
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    data = getattr(coordinator, "data", {}) or {}
    active = data.get("session")
    active = active if isinstance(active, dict) else {}
    health = data.get("battery_health") or {}
    return {
        "schema": 1,
        "profile_loaded": coordinator is not None,
        "configuration": {
            "source_roles": {role: _source_status(hass, config.get(role)) for role in SOURCE_ROLES},
            "finalization": _enum(config.get("finalization"), {"automatic", "immediate", "manual", "odometer"}),
            "energy_mode": _enum(config.get("energy_mode"), {"session", "cumulative"}),
            "power_source_mode": _enum(config.get("power_source_mode"), {"manual", "sensor", "automatic"}),
            "consumption_energy_basis": _enum(config.get("consumption_energy_basis"), {"vehicle", "charger", "unspecified"}),
            "tariff_period_count": len(config.get("tariff_periods") or []),
            "reference_capacity_configured": bool(config.get("battery_reference_capacity_kwh")),
        },
        "session": {
            "state": _enum(data.get("status"), NORMALIZED_STATES),
            "active": bool(active),
            "location": _enum(active.get("location_type"), {"domestic", "public"}),
            "charging_type": _enum(active.get("charging_type"), {"ac", "dc"}),
            "energy_valid": active.get("energy_valid") is True,
            "curve_samples": len(active.get("curve_samples") or []),
            "source_warning_count": len(data.get("source_diagnostics") or {}),
        },
        "history_quality": _quality_summary(data.get("history")),
        "battery_health": {
            "confidence": _enum(health.get("confidence"), {"insufficient", "low", "medium", "high", "reported"}),
            "samples": health.get("samples") if type(health.get("samples")) is int else 0,
        },
    }
