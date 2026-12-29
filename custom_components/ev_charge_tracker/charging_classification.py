"""Charging environment and connector classification helpers."""

from __future__ import annotations

from typing import Literal
import unicodedata

Environment = Literal["domestic", "public", "unknown"]
ChargingType = Literal["ac", "dc", "unknown"]


def normalize_connection_state(value: str | bool | None) -> bool | None:
    """Normalize a known cable sensor state without guessing unknown values."""
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    normalized = unicodedata.normalize("NFKD", str(value).strip().lower())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    if normalized in {"on", "true", "1", "yes", "si", "connected", "conectado", "conectada", "plugged", "enchufado", "enchufada"}:
        return True
    if normalized in {"off", "false", "0", "no", "disconnected", "desconectado", "desconectada", "unplugged", "desenchufado", "desenchufada"}:
        return False
    return None


def classify_environment(
    *,
    v2c_charging: bool | None,
    vehicle_charging: bool | None,
    v2c_cable_connected: bool | None,
    vehicle_cable_connected: bool | None,
) -> Environment:
    """Classify a session using the agreed V2C/vehicle signal rules.

    The exact public signature is evaluated first because it is a subset of
    the broad domestic OR rule: vehicle charging + vehicle cable connected,
    while both V2C signals are explicitly false.
    Unknown values are never silently treated as false.
    """
    public_signature = (
        vehicle_charging is True
        and v2c_charging is False
        and vehicle_cable_connected is True
        and v2c_cable_connected is False
    )
    if public_signature:
        return "public"

    # If the vehicle alone reports both charging and cable connection while
    # either V2C signal is unavailable, the environment cannot be resolved:
    # treating the broad OR rule as domestic would misclassify a public charge.
    if (
        vehicle_charging is True
        and vehicle_cable_connected is True
        and (v2c_charging is None or v2c_cable_connected is None)
        and v2c_charging is not True
        and v2c_cable_connected is not True
    ):
        return "unknown"

    any_charging = v2c_charging is True or vehicle_charging is True
    any_cable = v2c_cable_connected is True or vehicle_cable_connected is True
    if any_charging and any_cable:
        return "domestic"

    return "unknown"


def classify_charging_type(
    *, ac_cable_connected: bool | None, dc_cable_connected: bool | None
) -> ChargingType:
    """Classify from specific DC evidence or general/AC connection plus DC OFF.

    Some vehicles expose a general plugged-in signal which remains ON for DC
    charging as well. A positive dedicated DC signal therefore takes precedence.
    An unavailable DC signal must not be interpreted as AC.
    """
    if dc_cable_connected is True:
        return "dc"
    if ac_cable_connected is True and dc_cable_connected is False:
        return "ac"
    return "unknown"
