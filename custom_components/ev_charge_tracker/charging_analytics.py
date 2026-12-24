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


def _duration_seconds(record, started):
    duration = _number(record.get("duration_seconds"))
    if duration is not None:
        return duration if duration >= 0 else None
    try:
        ended = datetime.fromisoformat(record.get("ended_at") or "")
    except (TypeError, ValueError):
        return None
    if started.tzinfo is None and ended.tzinfo is not None:
        started = started.replace(tzinfo=ended.tzinfo)
    elif started.tzinfo is not None and ended.tzinfo is None:
        ended = ended.replace(tzinfo=started.tzinfo)
    seconds = (ended - started).total_seconds()
    return seconds if seconds >= 0 and math.isfinite(seconds) else None


def build_charging_analytics(records: list | None, local_timezone=None) -> dict:
    """Aggregate valid completed sessions using Home Assistant's local calendar.

    Monetary values are never combined across currencies. When supplied, the
    local timezone determines month/year buckets; stored timestamps remain
    unchanged in the session comparison output.
    """
    monthly, yearly = defaultdict(list), defaultdict(list)
    comparisons = []
    for record in records or []:
        if not isinstance(record, dict) or record.get("status") != "completed":
            continue
        try:
            started = datetime.fromisoformat(record.get("started_at") or "")
        except (TypeError, ValueError):
            continue
        if local_timezone is not None and started.tzinfo is not None:
            started = started.astimezone(local_timezone)

        energy_value = _number(record.get("energy_kwh"))
        energy = energy_value if record.get("energy_valid") and energy_value is not None and energy_value >= 0 else None
        known_cost = _number(record.get("known_cost"))
        if known_cost is None:
            known_cost = _number(record.get("cost"))
        if known_cost is not None and known_cost < 0:
            known_cost = None
        currency = str(record.get("currency") or "UNKNOWN").strip().upper()
        if not currency or len(currency) > 12:
            currency = "UNKNOWN"

        priced_energy = _number(record.get("priced_energy_kwh"))
        if priced_energy is None and record.get("cost_status") == "complete" and known_cost is not None:
            priced_energy = energy
        if priced_energy is None or priced_energy <= 0 or priced_energy > (energy if energy is not None else float("inf")) + 0.0001:
            priced_energy = None

        complete_cost = bool(
            record.get("cost_status") == "complete"
            and known_cost is not None
            and energy is not None
            and priced_energy is not None
            and priced_energy >= energy - 0.0001
        )
        duration = _duration_seconds(record, started)
        efficiency_record = record.get("energy_efficiency")
        efficiency = _number(efficiency_record.get("efficiency_pct")) if isinstance(efficiency_record, dict) else None
        if efficiency is not None and not 0 <= efficiency <= 100:
            efficiency = None
        soc_start, soc_end = _number(record.get("soc_start")), _number(record.get("soc_end"))
        soc_delta = round(soc_end - soc_start, 2) if soc_start is not None and soc_end is not None and 0 <= soc_start <= 100 and 0 <= soc_end <= 100 else None

        location_type = record.get("location_type") if record.get("location_type") in ("domestic", "public") else "unknown"
        charging_type = record.get("charging_type") if record.get("charging_type") in ("ac", "dc") else "unknown"
        public_cost = _number(record.get("public_cost_eur")) if location_type == "public" else None
        if public_cost is not None and public_cost < 0:
            public_cost = None
        odometer_start = _number(record.get("odometer_start_km"))
        odometer_end = _number(record.get("odometer_end_km"))
        distance_km = (
            odometer_end - odometer_start
            if odometer_start is not None and odometer_end is not None
            and odometer_end > odometer_start else None
        )
        public_energy = energy if location_type == "public" else None
        normalized = {
            "started_at": record.get("started_at"),
            "energy_kwh": energy,
            "known_cost": known_cost,
            "currency": currency,
            "priced_energy_kwh": priced_energy,
            "cost_per_kwh": known_cost / priced_energy if currency != "UNKNOWN" and known_cost is not None and priced_energy else None,
            "duration_seconds": duration,
            "soc_delta": soc_delta,
            "efficiency_pct": efficiency if location_type == "domestic" else None,
            "location_type": location_type,
            "charging_type": charging_type,
            "public_cost_eur": public_cost,
            "public_cost_per_kwh": public_cost / public_energy if public_cost is not None and public_energy is not None and public_energy > 0 else None,
            "distance_km": distance_km,
            "public_cost_per_100km": public_cost * 100 / distance_km if public_cost is not None and distance_km is not None and distance_km > 0 else None,
            "cost_status": "complete" if complete_cost else ("partial" if known_cost is not None else "unknown"),
        }
        month_key, year_key = started.strftime("%Y-%m"), started.strftime("%Y")
        monthly[month_key].append(normalized)
        yearly[year_key].append(normalized)
        comparisons.append(normalized)

    def finalize(source):
        output = {}
        for key, items in sorted(source.items()):
            energies = [x["energy_kwh"] for x in items if x["energy_kwh"] is not None]
            durations = [x["duration_seconds"] for x in items if x["duration_seconds"] is not None]
            efficiencies = [x["efficiency_pct"] for x in items if x["efficiency_pct"] is not None]
            currencies = defaultdict(lambda: {"known_cost": 0.0, "priced_cost": 0.0, "priced_energy_kwh": 0.0, "complete_sessions": 0, "known_cost_sessions": 0})
            for item in items:
                bucket = currencies[item["currency"]]
                if item["known_cost"] is not None:
                    bucket["known_cost_sessions"] += 1
                if item["currency"] == "UNKNOWN":
                    # Legacy sessions without a currency code cannot safely be
                    # added together: their original amounts may use different
                    # currencies. Preserve the count, but withhold monetary sums.
                    if item["cost_status"] == "complete":
                        bucket["complete_sessions"] += 1
                    continue
                if item["known_cost"] is not None:
                    bucket["known_cost"] += item["known_cost"]
                # Only energy with a known monetary amount belongs in the
                # average-cost denominator. A tariff segment can have an
                # energy allocation even when its price/cost is unavailable.
                if item["priced_energy_kwh"] is not None and item["known_cost"] is not None:
                    bucket["priced_energy_kwh"] += item["priced_energy_kwh"]
                    bucket["priced_cost"] += item["known_cost"]
                if item["cost_status"] == "complete":
                    bucket["complete_sessions"] += 1
            currency_breakdown = {}
            for code, bucket in sorted(currencies.items()):
                priced = bucket["priced_energy_kwh"]
                currency_breakdown[code] = {
                    "known_cost": None if code == "UNKNOWN" else round(bucket["known_cost"], 2),
                    "priced_energy_kwh": None if code == "UNKNOWN" else round(priced, 3),
                    "average_cost_per_kwh": round(bucket["priced_cost"] / priced, 4) if code != "UNKNOWN" and priced > 0 else None,
                    "complete_sessions": bucket["complete_sessions"],
                    "known_cost_sessions": bucket["known_cost_sessions"],
                }
            single_code = next(iter(currency_breakdown)) if len(currency_breakdown) == 1 else None
            single = currency_breakdown.get(single_code) if single_code and single_code != "UNKNOWN" else None
            output[key] = {
                "sessions": len(items),
                "energy_sessions": len(energies),
                "energy_kwh": round(sum(energies), 3),
                "average_energy_per_session_kwh": round(sum(energies) / len(energies), 3) if energies else None,
                "known_cost": single["known_cost"] if single else None,
                "currency": single_code if single_code != "UNKNOWN" else None,
                "priced_energy_kwh": single["priced_energy_kwh"] if single else None,
                "average_cost_per_kwh": single["average_cost_per_kwh"] if single else None,
                "cost_complete_sessions": sum(x["complete_sessions"] for x in currency_breakdown.values()),
                "average_duration_minutes": round(sum(durations) / len(durations) / 60, 1) if durations else None,
                "average_efficiency_pct": round(sum(efficiencies) / len(efficiencies), 1) if efficiencies else None,
                "currency_breakdown": currency_breakdown,
            }
        return output

    comparisons.sort(key=lambda item: item.get("started_at") or "", reverse=True)
    def category_stats(items, public=False):
        energies = [x["energy_kwh"] for x in items if x["energy_kwh"] is not None]
        efficiencies = [x["efficiency_pct"] for x in items if x["efficiency_pct"] is not None]
        if public:
            priced = [x for x in items if x["public_cost_eur"] is not None]
            cost_total = sum(x["public_cost_eur"] for x in priced)
            # €/kWh must use only matched cost + valid measured-energy sessions.
            # Do not let a priced session with missing OTA energy inflate the
            # numerator while its energy is absent from the denominator.
            energy_priced = [
                x for x in priced
                if x["energy_kwh"] is not None and x["energy_kwh"] > 0
            ]
            priced_energy = sum(x["energy_kwh"] for x in energy_priced)
            cost_for_energy = sum(x["public_cost_eur"] for x in energy_priced)
            distances = [x for x in priced if x["distance_km"] is not None]
            distance_total = sum(x["distance_km"] for x in distances)
            cost_for_distance = sum(x["public_cost_eur"] for x in distances)
            return {
                "sessions": len(items),
                "energy_sessions": len(energies),
                "energy_kwh": round(sum(energies), 3),
                "known_cost_sessions": len(priced),
                "sessions_with_cost_pct": round(len(priced) / len(items) * 100, 1) if items else None,
                "known_cost_eur": round(cost_total, 2) if priced else None,
                "average_cost_per_session_eur": round(cost_total / len(priced), 2) if priced else None,
                "priced_energy_kwh": round(priced_energy, 3) if priced_energy > 0 else None,
                "average_cost_per_kwh_eur": round(cost_for_energy / priced_energy, 4) if priced_energy > 0 else None,
                "distance_with_cost_km": round(distance_total, 2) if distance_total > 0 else None,
                "cost_per_100km_eur": round(cost_for_distance * 100 / distance_total, 2) if distance_total > 0 else None,
                "efficiency_pct": None,
                "efficiency_status": "not_measurable_without_grid_energy",
            }
        return {
            "sessions": len(items),
            "energy_sessions": len(energies),
            "energy_kwh": round(sum(energies), 3),
            "average_efficiency_pct": round(sum(efficiencies) / len(efficiencies), 1) if efficiencies else None,
            "efficiency_sessions": len(efficiencies),
        }

    domestic_items = [x for x in comparisons if x["location_type"] == "domestic"]
    public_items = [x for x in comparisons if x["location_type"] == "public"]
    public_ac = [x for x in public_items if x["charging_type"] == "ac"]
    public_dc = [x for x in public_items if x["charging_type"] == "dc"]
    public_unknown = [x for x in public_items if x["charging_type"] == "unknown"]
    charging_breakdown = {
        "domestic": category_stats(domestic_items),
        "public": category_stats(public_items, public=True),
        "public_ac": category_stats(public_ac, public=True),
        "public_dc": category_stats(public_dc, public=True),
        "public_unknown": category_stats(public_unknown, public=True),
    }

    return {
        "monthly": finalize(monthly),
        "yearly": finalize(yearly),
        "session_comparisons": comparisons[:50],
        "session_count": len(comparisons),
        "charging_breakdown": charging_breakdown,
    }
