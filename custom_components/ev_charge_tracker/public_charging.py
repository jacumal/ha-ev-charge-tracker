"""Public charging telemetry integration using real OTA observation timestamps.

Energy is integrated only between consecutive valid observations. Long gaps are
never extrapolated; the next valid observation becomes a fresh baseline.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math

DEFAULT_PUBLIC_MAX_GAP_SECONDS = 600


def _timestamp(value: str | datetime) -> datetime | None:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except (TypeError, ValueError):
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)



def estimate_public_battery_gain_kwh(capacity_kwh, soc_start, soc_observed) -> float | None:
    """Estimated net battery gain, never a charger-side or OTA power measurement.

    The reference capacity is a hypothesis; SOC quantization and battery
    degradation can affect the estimate. Without a detectable positive gain
    do not report a misleading zero or negative delivered-energy value.
    """
    if any(isinstance(v, bool) for v in (capacity_kwh, soc_start, soc_observed)):
        return None
    try:
        capacity, start, end = map(float, (capacity_kwh, soc_start, soc_observed))
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(map(math.isfinite, (capacity, start, end))):
        return None
    if not (0 < capacity <= 500 and 0 <= start < end <= 100):
        return None
    return round(capacity * (end - start) / 100, 4)


def add_public_power_sample(
    session: dict,
    power_kw: float,
    observed_at: str | datetime,
    *,
    max_gap_seconds: int = DEFAULT_PUBLIC_MAX_GAP_SECONDS,
) -> bool:
    """Add one real OTA power observation and integrate a valid trapezoid.

    Returns True when a valid, strictly newer sample was accepted. The first
    sample is a baseline only. A gap above max_gap_seconds is recorded but
    contributes no energy; that sample becomes the next baseline.
    """
    try:
        power = float(power_kw)
    except (TypeError, ValueError, OverflowError):
        return False
    at = _timestamp(observed_at)
    if at is None or not math.isfinite(power) or power < 0:
        return False
    if not isinstance(max_gap_seconds, int) or max_gap_seconds <= 0:
        raise ValueError("max_gap_seconds must be a positive integer")

    previous_at = _timestamp(session.get("public_last_power_at"))
    previous_power = session.get("public_last_power_kw")
    if previous_at is not None:
        elapsed = (at - previous_at).total_seconds()
        if elapsed <= 0:
            return False
        if elapsed <= max_gap_seconds and isinstance(previous_power, (int, float)):
            energy = ((float(previous_power) + power) / 2.0) * elapsed / 3600.0
            session["public_energy_kwh"] = round(
                float(session.get("public_energy_kwh", 0.0)) + energy, 9
            )
            session["public_covered_seconds"] = (
                float(session.get("public_covered_seconds", 0.0)) + elapsed
            )
        else:
            gaps = session.setdefault("public_measurement_gaps", [])
            gaps.append({
                "from": previous_at.isoformat(),
                "to": at.isoformat(),
                "duration_seconds": round(elapsed, 3),
            })
            if len(gaps) > 200:
                del gaps[:-200]

    session["public_last_power_at"] = at.isoformat()
    session["public_last_power_kw"] = power
    session["public_last_power_sample_at"] = at.isoformat()
    # Keep durable evidence that at least one valid OTA sample was accepted.
    # Pause/stop boundaries clear the integration baseline, but must not erase
    # the fact that the session had samples when quality is consolidated.
    sample_count = session.get("public_power_sample_count", 0)
    if not isinstance(sample_count, int) or sample_count < 0:
        sample_count = 0
    session["public_power_sample_count"] = sample_count + 1
    session["public_energy_kwh"] = round(
        float(session.get("public_energy_kwh", 0.0)), 9
    )
    return True


def mark_public_power_discontinuity(
    session: dict,
    observed_at: str | datetime,
    *,
    reason: str,
) -> bool:
    """Break OTA integration across lifecycle or explicit observation gaps.

    Power samples on either side of a charging-state transition, reboot, or
    known unavailable observation must never be
    joined into a trapezoid: doing so would attribute energy to an interval in
    which charging may have been paused or disconnected.
    """
    if reason not in ("pause", "resume", "stop", "restart", "unavailable"):
        return False
    at = _timestamp(observed_at)
    if at is None:
        return False

    def add_gap(start: datetime | None, end: datetime) -> None:
        if start is None:
            return
        elapsed = (end - start).total_seconds()
        if elapsed <= 0:
            return
        gaps = session.setdefault("public_measurement_gaps", [])
        gaps.append({
            "from": start.isoformat(),
            "to": end.isoformat(),
            "duration_seconds": round(elapsed, 3),
        })
        if len(gaps) > 200:
            del gaps[:-200]

    previous_at = _timestamp(session.get("public_last_power_at"))
    add_gap(previous_at, at)
    session.pop("public_last_power_at", None)
    session.pop("public_last_power_kw", None)
    session.pop("public_last_power_sample_at", None)

    if reason == "pause":
        session["public_power_pause_started_at"] = at.isoformat()
    elif reason == "resume":
        pause_at = _timestamp(session.pop("public_power_pause_started_at", None))
        add_gap(pause_at, at)
    elif reason == "stop":
        pause_at = _timestamp(session.pop("public_power_pause_started_at", None))
        add_gap(pause_at, at)
    return True


def public_energy_quality(session: dict, *, ended_at: str | datetime | None = None) -> dict:
    """Return measured energy, coverage and partial-measurement metadata."""
    started = _timestamp(session.get("started_at"))
    ended = _timestamp(ended_at or session.get("ended_at"))
    if ended is None:
        ended = datetime.now(timezone.utc)
    elapsed = max(0.0, (ended - started).total_seconds()) if started else 0.0
    covered = max(0.0, float(session.get("public_covered_seconds", 0.0)))
    coverage = min(100.0, covered / elapsed * 100.0) if elapsed > 0 else 0.0
    gaps = session.get("public_measurement_gaps") or []
    has_samples = (
        session.get("public_last_power_at") is not None
        or session.get("public_power_sample_count", 0) > 0
        or covered > 0
    )
    complete = bool(has_samples and not gaps and coverage >= 99.9)
    return {
        "energy_kwh": round(float(session.get("public_energy_kwh", 0.0)), 4),
        "energy_measurement_status": "complete" if complete else "partial",
        "energy_coverage_pct": round(coverage, 1),
        "energy_covered_seconds": round(covered, 1),
        "energy_elapsed_seconds": round(elapsed, 1),
        "measurement_gaps": len(gaps),
    }
