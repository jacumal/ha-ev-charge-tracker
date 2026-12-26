"""Charger-side energy meter handling for public charging sessions."""
from __future__ import annotations

from datetime import datetime, timezone
import math

from .units import convert_unit


def capture_public_meter_reading(
    session: dict,
    value: float | str | None,
    unit: str | None,
    observed_at: str | datetime | None,
    *,
    mode: str = "session",
    max_age_seconds: int = 600,
    now: datetime | None = None,
    allow_initial_baseline: bool = True,
) -> bool:
    """Capture a charger-output meter reading and derive session input energy.

    Both session and cumulative counters use a baseline captured at session
    start. A reset, stale observation, unsupported unit, or out-of-order report
    invalidates the measurement rather than manufacturing a delta.
    """
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    if not math.isfinite(number) or number < 0:
        return False
    if mode not in ("session", "cumulative"):
        return False
    try:
        timestamp = (
            datetime.fromisoformat(observed_at)
            if isinstance(observed_at, str)
            else observed_at
        )
        if not isinstance(timestamp, datetime):
            return False
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        timestamp = timestamp.astimezone(timezone.utc)
        current_time = now or datetime.now(timezone.utc)
        if current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=timezone.utc)
        age = (current_time.astimezone(timezone.utc) - timestamp).total_seconds()
        if age < 0 or age > max_age_seconds:
            return False
        energy_kwh = convert_unit(number, "energy", (unit or "").strip(), "kWh")
    except (TypeError, ValueError, OverflowError):
        return False
    if not math.isfinite(energy_kwh) or energy_kwh < 0:
        return False

    # A detected counter reset makes the session total irrecoverable. Do
    # not let a later reading that climbs above the pre-reset value silently
    # restore validity or publish an in-progress efficiency.
    if session.get("public_meter_reset_detected"):
        session["energy_input_valid"] = False
        session["public_energy_valid"] = False
        session["measurement_quality"] = "partial"
        return False

    previous_at = session.get("public_meter_last_at")
    if previous_at:
        try:
            previous_time = datetime.fromisoformat(previous_at)
            if previous_time.tzinfo is None:
                previous_time = previous_time.replace(tzinfo=timezone.utc)
            previous_time = previous_time.astimezone(timezone.utc)
            # HA may emit both a state-change and a state-report event for the
            # same observation, or restore the exact same reading at startup.
            # Treat an identical timestamp/value pair as an idempotent no-op.
            if timestamp == previous_time:
                previous_value = session.get("public_meter_last_kwh")
                return previous_value is not None and math.isclose(
                    energy_kwh, float(previous_value), rel_tol=0.0, abs_tol=1e-9
                )
            if timestamp < previous_time:
                return False
        except (TypeError, ValueError):
            session["energy_input_valid"] = False
            return False

    baseline = session.get("public_meter_baseline_kwh")
    if baseline is None:
        # If the start-of-session observation was missing or invalid, a later
        # reading cannot safely reconstruct energy already delivered. Never
        # silently move the baseline forward and validate a partial session.
        if session.get("public_meter_baseline_missing") or not allow_initial_baseline:
            session["energy_input_valid"] = False
            session["public_energy_valid"] = False
            session["measurement_quality"] = "partial"
            return False
        # The first valid observation is accepted only when captured at the
        # confirmed session start. It is a baseline, not delivered energy.
        session["public_meter_baseline_kwh"] = energy_kwh
        session["public_meter_baseline_missing"] = False
        session["public_meter_last_kwh"] = energy_kwh
        session["public_meter_last_at"] = timestamp.isoformat()
        session["energy_input_kwh"] = 0.0
        session["energy_input_valid"] = False
        session["energy_input_method"] = f"public_charger_{mode}_counter"
        return True

    previous = session.get("public_meter_last_kwh")
    if previous is None or energy_kwh < float(previous):
        session["energy_input_valid"] = False
        session["public_meter_reset_detected"] = True
        session["measurement_quality"] = "partial"
        return False

    delta = energy_kwh - float(baseline)
    if delta < 0 or not math.isfinite(delta):
        session["energy_input_valid"] = False
        return False
    session["public_meter_last_kwh"] = energy_kwh
    session["public_meter_last_at"] = timestamp.isoformat()
    session["energy_input_kwh"] = round(delta, 6)
    session["energy_input_valid"] = delta > 0
    session["energy_input_method"] = f"public_charger_{mode}_counter"
    session["energy_measurement_point"] = (
        "public_ac_output" if session.get("charging_type") == "ac"
        else "public_dc_output" if session.get("charging_type") == "dc"
        else None
    )
    session["energy_measurement_point_verified"] = session["energy_measurement_point"] is not None
    session["public_energy_valid"] = session["energy_input_valid"]
    session["measurement_quality"] = "validated"
    return True


def finalize_public_meter_measurement(session: dict, *, now: datetime | None = None) -> None:
    """Invalidate missing/stale/zero charger-meter totals at session end."""
    timestamp = session.get("public_meter_last_at")
    try:
        observed = datetime.fromisoformat(timestamp) if timestamp else None
        if observed is not None and observed.tzinfo is None:
            observed = observed.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        fresh = observed is not None and 0 <= (
            current.astimezone(timezone.utc) - observed.astimezone(timezone.utc)
        ).total_seconds() <= 600
    except (TypeError, ValueError):
        fresh = False
    valid = bool(
        fresh
        and not session.get("public_meter_reset_detected")
        and not session.get("public_meter_source_changed")
        and session.get("energy_input_valid")
        and isinstance(session.get("energy_input_kwh"), (int, float))
        and session["energy_input_kwh"] > 0
        and session.get("energy_measurement_point_verified")
    )
    session["energy_input_valid"] = valid
    session["public_energy_valid"] = valid
    session["measurement_quality"] = "validated" if valid else "partial"
