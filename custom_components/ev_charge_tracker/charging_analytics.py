"""Monthly/yearly charging analytics derived from consolidated session history."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import math


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def build_charging_analytics(records: list | None) -> dict:
    """Aggregate completed sessions by calendar month/year without mutating history.

    Partial known costs are retained separately from fully priced sessions. Invalid
    timestamps and non-completed records are ignored; missing metrics never become 0.
    """
    monthly = defaultdict(lambda: {
        "sessions": 0, "energy_kwh": 0.0, "known_cost": 0.0,
        "priced_energy_kwh": 0.0, "cost_complete_sessions": 0,
        "duration_seconds": 0.0, "duration_samples": 0,
        "efficiency_sum": 0.0, "efficiency_samples": 0,
    })
    yearly = defaultdict(lambda: {
        "sessions": 0, "energy_kwh": 0.0, "known_cost": 0.0,
        "priced_energy_kwh": 0.0, "cost_complete_sessions": 0,
        "duration_seconds": 0.0, "duration_samples": 0,
        "efficiency_sum": 0.0, "efficiency_samples": 0,
    })
    comparisons = []
    for record in records or []:
        if not isinstance(record, dict) or record.get("status") != "completed":
            continue
        try:
            started = datetime.fromisoformat(record.get("started_at") or "")
        except (TypeError, ValueError):
            continue
        month_key, year_key = started.strftime("%Y-%m"), started.strftime("%Y")
        energy = _number(record.get("energy_kwh")) if record.get("energy_valid") else None
        known_cost = _number(record.get("known_cost"))
        if known_cost is None:
            known_cost = _number(record.get("cost"))
        priced_energy = _number(record.get("priced_energy_kwh"))
        if priced_energy is None and known_cost is not None and record.get("cost_status") == "complete":
            priced_energy = energy
        duration = _number(record.get("duration_seconds"))
        if duration is None:
            try:
                ended = datetime.fromisoformat(record.get("ended_at") or "")
                duration = max(0.0, (ended - started).total_seconds())
            except (TypeError, ValueError):
                duration = None
        efficiency = _number((record.get("energy_efficiency") or {}).get("efficiency_pct"))
        for bucket in (monthly[month_key], yearly[year_key]):
            bucket["sessions"] += 1
            if energy is not None and energy >= 0:
                bucket["energy_kwh"] += energy
            if known_cost is not None and known_cost >= 0:
                bucket["known_cost"] += known_cost
            if priced_energy is not None and priced_energy > 0:
                bucket["priced_energy_kwh"] += priced_energy
            if record.get("cost_status") == "complete":
                bucket["cost_complete_sessions"] += 1
            if duration is not None and duration >= 0:
                bucket["duration_seconds"] += duration
                bucket["duration_samples"] += 1
            if efficiency is not None and 0 <= efficiency <= 100:
                bucket["efficiency_sum"] += efficiency
                bucket["efficiency_samples"] += 1
        comparisons.append({
            "started_at": record.get("started_at"),
            "energy_kwh": energy,
            "known_cost": known_cost,
            "cost_per_kwh": (known_cost / priced_energy) if known_cost is not None and priced_energy and priced_energy > 0 else None,
            "duration_seconds": duration,
            "soc_delta": (
                round(float(record["soc_end"]) - float(record["soc_start"]), 2)
                if _number(record.get("soc_start")) is not None and _number(record.get("soc_end")) is not None
                else None
            ),
            "efficiency_pct": efficiency,
            "cost_status": record.get("cost_status", "unknown"),
        })

    def finalize(source):
        output = {}
        for key, item in sorted(source.items()):
            energy = item["energy_kwh"]
            priced = item["priced_energy_kwh"]
            duration_count = item["duration_samples"]
            efficiency_count = item["efficiency_samples"]
            output[key] = {
                "sessions": item["sessions"],
                "energy_kwh": round(energy, 3),
                "known_cost": round(item["known_cost"], 2),
                "priced_energy_kwh": round(priced, 3),
                "average_cost_per_kwh": round(item["known_cost"] / priced, 4) if priced > 0 else None,
                "average_energy_per_session_kwh": round(energy / item["sessions"], 3) if item["sessions"] else None,
                "average_duration_minutes": round(item["duration_seconds"] / duration_count / 60, 1) if duration_count else None,
                "average_efficiency_pct": round(item["efficiency_sum"] / efficiency_count, 1) if efficiency_count else None,
                "cost_complete_sessions": item["cost_complete_sessions"],
            }
        return output

    comparisons.sort(key=lambda item: item.get("started_at") or "", reverse=True)
    return {
        "monthly": finalize(monthly),
        "yearly": finalize(yearly),
        "session_comparisons": comparisons[:50],
        "session_count": len(comparisons),
    }
