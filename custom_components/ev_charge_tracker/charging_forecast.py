"""Conservative power and SOC-rate observations for charge forecasting.

Forecasting never changes recorded energy, duration or SOC. Missing observations
are not replaced by zero, and interrupted intervals never enter a learned rate.
"""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite

MAX_POWER_KW = 1000
MAX_GAP_SECONDS = 600


def _num(value):
    try:
        if isinstance(value, bool):
            return None
        value = float(value)
        return value if isfinite(value) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _at(value):
    try:
        result = datetime.fromisoformat(value)
        return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result
    except (TypeError, ValueError, OverflowError):
        return None


def measured_power_average(samples):
    """Trapezoid average over observed positive intervals, with coverage."""
    points = {}
    for sample in samples or []:
        if not isinstance(sample, dict):
            continue
        at, power = _at(sample.get("at")), _num(sample.get("power_kw"))
        if at is not None and power is not None and 0 <= power <= MAX_POWER_KW:
            # At conflicting timestamps retain the lower reading (pause wins).
            points[at] = min(points.get(at, power), power)
    points = sorted(points.items())
    energy, seconds = 0.0, 0.0
    for (a, pa), (b, pb) in zip(points, points[1:]):
        gap = (b-a).total_seconds()
        if 0 < gap <= MAX_GAP_SECONDS and min(pa, pb) > 0.05:
            energy += gap * (pa+pb)/2
            seconds += gap
    if sum(power > 0.05 for _, power in points) < 3 or seconds <= 0:
        return None, 0
    return round(energy/seconds, 3), round(seconds, 1)


def observed_dc_bands(record):
    """Return bounded per-5-point SOC rates from real public DC observations.

    Each interval needs distinct SOC timestamps, the same charging segment,
    positive power near both endpoints and no intervening zero/gap. Only bins
    wholly traversed by a contiguous observed interval are learned. Adjacent
    intervals can cover a bin collectively. No extrapolation across gaps.
    """
    if record.get("location_type") != "public":
        return {}
    start, end = _at(record.get("started_at")), _at(record.get("ended_at"))
    if start is None or end is None or end <= start:
        return {}
    groups = {}
    for sample in record.get("curve_samples") or []:
        if not isinstance(sample, dict):
            continue
        segment = sample.get("public_curve_segment")
        if not isinstance(segment, int):
            continue
        group = groups.setdefault(segment, {"soc": {}, "power": {}, "breaks": []})
        at = _at(sample.get("at"))
        if at is None or not start <= at <= end:
            continue
        if sample.get("gap") or sample.get("status") != "charging":
            group["breaks"].append(at)
            continue
        for key, ts, dst, limit in (("soc_pct", "soc_at", "soc", 100), ("power_kw", "power_at", "power", MAX_POWER_KW)):
            observed, value = _at(sample.get(ts)), _num(sample.get(key))
            if observed is not None and start <= observed <= at and value is not None and 0 <= value <= limit:
                existing = group[dst].get(observed)
                if dst == "power":
                    group[dst][observed] = value if existing is None else min(existing, value)
                elif existing is None:
                    group[dst][observed] = value
                elif existing != value:
                    group["breaks"].append(observed)
    # Accumulate non-overlapping SOC spans and elapsed time. Reject regressions
    # and keep only a complete five-point band's worth of observed progress.
    bins = {}
    for group in groups.values():
        soc, power = sorted(group["soc"].items()), sorted(group["power"].items())
        for (a, sa), (b, sb) in zip(soc, soc[1:]):
            seconds, delta = (b-a).total_seconds(), sb-sa
            if not (30 <= seconds <= MAX_GAP_SECONDS and 1 <= delta <= 20 and delta/seconds*3600 <= 1200):
                continue
            if any(a <= gap <= b for gap in group["breaks"]):
                continue
            if not power:
                continue
            first = min(power, key=lambda point: abs((point[0]-a).total_seconds()))
            last = min(power, key=lambda point: abs((point[0]-b).total_seconds()))
            if abs((first[0]-a).total_seconds()) > 120 or abs((last[0]-b).total_seconds()) > 120:
                continue
            # A zero just after a positively observed end is not a pause
            # within the interval that already ended.
            nearby = sorted(set([first, last] + [(t, p) for t, p in power if a <= t <= b]))
            if min(p for _, p in nearby) <= 0.05:
                continue
            if any((v[0]-u[0]).total_seconds() > MAX_GAP_SECONDS for u,v in zip(nearby, nearby[1:])):
                continue
            for low in range(0, 100, 5):
                left, right = max(sa, low), min(sb, low+5)
                if right > left:
                    bins.setdefault(low, []).append((left, right, seconds/delta))
    result = {}
    for low, spans in bins.items():
        cursor, duration = float(low), 0.0
        for left, right, rate in sorted(spans):
            if left > cursor + 1e-6:
                break
            if right > cursor:
                duration += (right-cursor)*rate
                cursor = right
        if cursor >= low+5-1e-6:
            # Store seconds per SOC percentage point (not synthetic samples).
            result[str(low)] = round(duration/5, 2)
    return result


def confirmed_ac_rate(record, duration_seconds, duration_basis):
    """Return observed SOC points/hour for a confirmed, complete AC session."""
    if record.get("charging_type") != "ac" or record.get("location_type") != "domestic":
        return None
    if duration_basis != "effective" or record.get("soc_start_quality") not in ("confirmed", "corroborated") or record.get("soc_end_quality") not in ("confirmed", "late_observation"):
        return None
    start, end, seconds = _num(record.get("soc_start")), _num(record.get("soc_end")), _num(duration_seconds)
    if start is None or end is None or seconds is None or not (0 <= start < end <= 100 and end-start >= 10 and seconds >= 900):
        return None
    rate = (end-start)*3600/seconds
    return round(rate, 3) if 0 < rate <= 100 else None
