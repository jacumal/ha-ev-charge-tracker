"""Shared normalized charging-session state transitions."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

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
