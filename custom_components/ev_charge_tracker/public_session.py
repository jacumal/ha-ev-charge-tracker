"""Public session lifecycle gates, independent from the domestic V2C workflow."""
from __future__ import annotations

from datetime import datetime, timezone

from .charging_classification import classify_charging_type


def public_start_is_confirmed(
    *,
    v2c_charging: bool | None,
    vehicle_charging: bool | None,
    v2c_cable_connected: bool | None,
    vehicle_cable_connected: bool | None,
) -> bool:
    """Require the complete positive public signature; missing data is not OFF."""
    return (
        v2c_charging is False
        and vehicle_charging is True
        and v2c_cable_connected is False
        and vehicle_cable_connected is True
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
        "public_covered_seconds": 0.0,
        "public_measurement_gaps": [],
        "public_session_started_at": timestamp,
    }
