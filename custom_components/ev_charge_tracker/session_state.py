"""Shared normalized charging-session state transitions."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math

POWER_ACTIVE_KW = 0.05
PAUSE_CONFIRMATION_SECONDS = 30
STOP_AFTER_PAUSE_SECONDS = 600


def _as_utc(value: str | datetime | None) -> datetime | None:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def normalize_session_state(
    *,
    now: datetime,
    previous_state: str | None,
    power_kw: float | None,
    charging: bool | None,
    cable_connected: bool | None,
    pause_started_at: str | datetime | None = None,
    power_available: bool = True,
    power_active_kw: float = POWER_ACTIVE_KW,
    pause_confirmation_seconds: int = PAUSE_CONFIRMATION_SECONDS,
    stop_after_pause_seconds: int = STOP_AFTER_PAUSE_SECONDS,
) -> tuple[str, str | None]:
    """Return (normalized state, pause timestamp) without treating missing telemetry as zero.

    Positive measured power is the strongest evidence of active transfer. A zero
    reading or explicit charging OFF with a connected cable starts a pause.
    STOP is a presentation/operational state only; it never closes the session.
    """
    now_utc = _as_utc(now) or datetime.now(timezone.utc)
    pause_at = _as_utc(pause_started_at)

    # Fresh positive power is the strongest evidence that energy transfer is
    # still active, even if connector/charging flags briefly disagree.
    if power_available and power_kw is not None and power_kw > power_active_kw:
        return "charging", None

    if cable_connected is False and charging is False:
        return "pending_finalization", None

    pause_signal = (
        (power_available and power_kw is not None and power_kw <= power_active_kw)
        or charging is False
    )
    if not pause_signal:
        # Unknown/unavailable power and charging telemetry must not create a
        # false pause or resume. Preserve the last known normalized state.
        return previous_state or "unavailable", pause_at.isoformat() if pause_at else None

    if cable_connected is False:
        # Disconnect alone is not enough when the vehicle still claims charging.
        return previous_state or "pending_finalization", pause_at.isoformat() if pause_at else None

    if pause_at is None:
        pause_at = now_utc

    elapsed = max(0.0, (now_utc - pause_at).total_seconds())
    if elapsed < pause_confirmation_seconds:
        return previous_state or "paused", pause_at.isoformat()
    if elapsed >= stop_after_pause_seconds:
        return "stop", pause_at.isoformat()
    return "paused", pause_at.isoformat()


def _nonnegative_seconds(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def session_duration_summary(record: dict | None, *, now: datetime | None = None) -> dict:
    """Expose the persisted charging clock separately from the session timeline.

    Legacy records without accounting retain their elapsed duration, clearly
    identified as such. A bounded catch-up after an outage is not proof of
    uninterrupted energy transfer; incomplete accounting is labelled partial.
    Public consolidation delay is not active charging or connected time.
    """
    empty = {
        "duration_seconds": None, "duration_basis": "unavailable",
        "effective_duration_seconds": None, "session_elapsed_seconds": None,
        "paused_duration_seconds": None, "stop_duration_seconds": None,
    }
    if not isinstance(record, dict):
        return empty
    def parse(value):
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                return None
        return None

    raw_start, raw_end = parse(record.get("started_at")), parse(record.get("ended_at"))
    if raw_start is None or (record.get("ended_at") is not None and raw_end is None):
        return empty
    if raw_end is None and record.get("status") == "completed":
        # Missing historical end cannot turn into a live clock.
        legacy = _nonnegative_seconds(record.get("duration_seconds"))
        return {**empty, "duration_seconds": legacy,
                "duration_basis": "session_elapsed" if legacy is not None else "unavailable"}
    if raw_end is None:
        raw_end = now or datetime.now(raw_start.tzinfo)
    if raw_start.tzinfo is None and raw_end.tzinfo is not None:
        raw_start = raw_start.replace(tzinfo=raw_end.tzinfo)
    elif raw_end.tzinfo is None and raw_start.tzinfo is not None:
        raw_end = raw_end.replace(tzinfo=raw_start.tzinfo)
    start, end = _as_utc(raw_start), _as_utc(raw_end)
    if end is None or end < start:
        return empty
    elapsed = (end - start).total_seconds()
    # Public sessions retain the vehicle's observed cessation as ended_at;
    # when available, use the actual observed disconnect for session time.
    disconnect = _as_utc(record.get("public_disconnect_observed_at"))
    completed = _as_utc(record.get("completed_at"))
    session_end = disconnect if disconnect and completed and end <= disconnect <= completed else end
    total = (session_end - start).total_seconds()
    buckets = record.get("state_durations_seconds")
    effective = _nonnegative_seconds(buckets.get("charging")) if isinstance(buckets, dict) else None
    pause = _nonnegative_seconds(buckets.get("paused")) if isinstance(buckets, dict) else None
    stop = _nonnegative_seconds(buckets.get("stop")) if isinstance(buckets, dict) else None
    anchor = _as_utc(record.get("state_last_accounted_at"))
    if effective is None or anchor is None or anchor < start:
        legacy_present = record.get("ended_at") is not None and record.get("duration_seconds") is not None
        legacy = _nonnegative_seconds(record.get("duration_seconds")) if legacy_present else elapsed
        return {**empty, "duration_seconds": legacy,
                "duration_basis": "session_elapsed" if legacy is not None else "unavailable",
                "session_elapsed_seconds": total}

    # An observed public stop can precede delayed cable/charging reports. The
    # charging clock cannot exceed the actual observed transfer boundary.
    observed_end = _as_utc(record.get("public_end_observed_at"))
    active_limit = (observed_end - start).total_seconds() if observed_end and start <= observed_end <= end else elapsed
    effective = min(effective, active_limit)
    pending = _nonnegative_seconds(record.get("pause_pending_seconds")) or 0.0
    accounted = effective + (pause or 0.0) + (stop or 0.0) + pending
    # Live measurements are published just after the accounting refresh.
    # Compare coverage up to that anchor, not the extra UI publication latency.
    coverage_limit = min(total, max(0.0, (anchor - start).total_seconds()))
    partial = coverage_limit - accounted > 2.0 or (
        record.get("ended_at") is not None and anchor < end and (end - anchor).total_seconds() > 2.0
    )
    return {
        "duration_seconds": effective,
        "duration_basis": "effective_partial" if partial else "effective",
        "effective_duration_seconds": effective,
        "session_elapsed_seconds": total,
        "paused_duration_seconds": pause,
        "stop_duration_seconds": stop,
    }
