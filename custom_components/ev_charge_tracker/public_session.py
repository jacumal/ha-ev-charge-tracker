"""Public session lifecycle gates, independent from the domestic domestic charger workflow."""
from __future__ import annotations

from datetime import datetime, timezone

from .charging_classification import classify_charging_type


def public_start_is_confirmed(
    *,
    vehicle_charging: bool | None,
    vehicle_cable_connected: bool | None,
    domestic_cable_connected: bool | None,
) -> bool:
    """Confirm vehicle charging with its cable connected and the domestic cable absent.

    Only the domestic charger cable-presence signal is used to distinguish public from
    domestic charging; domestic charger charging, power and energy signals are irrelevant.
    """
    return (
        vehicle_charging is True
        and vehicle_cable_connected is True
        and domestic_cable_connected is False
    )


def public_stop_is_confirmed(
    *,
    vehicle_charging: bool | None,
    ac_cable_connected: bool | None,
    dc_cable_connected: bool | None,
) -> bool:
    """Stop only when charging and both connector types are explicitly absent."""
    return (
        vehicle_charging is False
        and ac_cable_connected is False
        and dc_cable_connected is False
    )


def public_session_metadata(
    *,
    ac_cable_connected: bool | None,
    dc_cable_connected: bool | None,
    started_at: str | None = None,
) -> dict:
    """Build immutable-at-start public classification metadata."""
    timestamp = started_at or datetime.now(timezone.utc).isoformat()
    return {
        "location_type": "public",
        "charging_type": classify_charging_type(
            ac_cable_connected=ac_cable_connected,
            dc_cable_connected=dc_cable_connected,
        ),
        "classification_source": "automatic",
        "location_manually_corrected": False,
        "public_cost_eur": None,
        "public_energy_kwh": 0.0,
        # vehicle OTA power is vehicle-side telemetry, not a charger-output meter.
        # Keep it for session analytics, but never treat it as public AC input energy.
        "energy_measurement_point": None,
        "energy_measurement_point_verified": False,
        "energy_input_kwh": None,
        "energy_input_valid": False,
        "public_energy_valid": False,
        "energy_input_method": "vehicle_side_power_telemetry",
        "public_covered_seconds": 0.0,
        "public_measurement_gaps": [],
        "public_session_started_at": timestamp,
    }



def public_stop_is_stable(
    candidate_at: str | datetime | None,
    *,
    now: datetime,
    confirmation_seconds: int = 30,
) -> bool:
    """Return whether a stop candidate has remained pending for the full window."""
    if not isinstance(confirmation_seconds, int) or confirmation_seconds <= 0:
        raise ValueError("confirmation_seconds must be a positive integer")
    if isinstance(candidate_at, str):
        try:
            candidate_at = datetime.fromisoformat(candidate_at)
        except (TypeError, ValueError):
            return False
    if not isinstance(candidate_at, datetime):
        return False
    if candidate_at.tzinfo is None:
        candidate_at = candidate_at.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return (now.astimezone(timezone.utc) - candidate_at.astimezone(timezone.utc)).total_seconds() >= confirmation_seconds
