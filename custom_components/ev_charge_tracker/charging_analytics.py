"""Monthly/yearly charging analytics derived from consolidated session history."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import math

from .energy_efficiency import public_charger_input_kwh, session_reported_energy
from .session_state import session_duration_summary


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None




def _aggregate_efficiency(items):
    """Energy-weight valid sessions without letting incomplete history poison the total.

    Legacy percentages without their original energy components are retained
    in session comparisons. They are excluded from a multi-session weighted
    aggregate rather than assigned invented weights. A single legacy session
    may still expose its stored percentage as a non-aggregated fallback.
    """
    if not items:
        return None, None, None, 0
    valid_pairs = []
    for item in items:
        input_energy = _number(item.get("efficiency_input_energy_kwh"))
        battery_energy = _number(item.get("efficiency_battery_energy_kwh"))
        if (
            input_energy is not None and battery_energy is not None
            and input_energy > 0 and battery_energy > 0
            and battery_energy <= input_energy
        ):
            valid_pairs.append((input_energy, battery_energy))
    if valid_pairs:
        input_total = sum(pair[0] for pair in valid_pairs)
        battery_total = sum(pair[1] for pair in valid_pairs)
        return battery_total / input_total * 100, input_total, battery_total, len(valid_pairs)
    if len(items) == 1:
        item = items[0]
        if (
            item.get("efficiency_input_energy_kwh") is None
            and item.get("efficiency_battery_energy_kwh") is None
        ):
            return _number(item.get("efficiency_pct")), None, None, 0
    return None, None, None, 0


def _efficiency_methods(items):
    """Separate measured, modelled and unspecified legacy results."""
    output = {}
    for method in ("measured", "estimated", "unknown"):
        group = [item for item in items if item.get("efficiency_basis") == method]
        pct, input_kwh, battery_kwh, paired = _aggregate_efficiency(group)
        output[method] = {"efficiency_pct": round(pct, 1) if pct is not None else None,
                          "sessions": len(group), "paired_sessions": paired,
                          "input_energy_kwh": round(input_kwh, 3) if input_kwh is not None else None,
                          "battery_energy_kwh": round(battery_kwh, 3) if battery_kwh is not None else None}
    return output


ENERGY_COVERAGE_BUCKETS = ("charger_complete", "charger_legacy", "charger_partial", "vehicle_telemetry", "unclassified", "missing")


def _energy_kind(record, energy, source):
    if energy is None:
        return "missing"
    if source in ("charger_meter", "charger_receipt"):
        return "charger_complete"
    if source == "vehicle_telemetry":
        return "vehicle_telemetry"
    if record.get("location_type") != "domestic":
        return "unclassified"
    if record.get("energy_meter_complete") is True:
        return "charger_complete"
    if record.get("energy_meter_complete") is False:
        return "charger_partial"
    return "charger_legacy"


def _energy_coverage(items):
    output = {}
    for kind in ENERGY_COVERAGE_BUCKETS:
        group = [item for item in items if item["energy_kind"] == kind]
        values = [item["energy_kwh"] for item in group if item["energy_kwh"] is not None]
        output[kind] = {"sessions": len(group), "energy_kwh": round(sum(values),3) if values else None}
    return output


def _complete_cost_pairs(items):
    """Keep cost/energy paired by session and currency; don't mix public OTA or partial meter readings."""
    groups = defaultdict(list)
    for item in items:
        if item["location_type"] == "public":
            if item["public_cost_eur"] is not None and item["public_meter_energy_kwh"] is not None:
                groups["EUR"].append((item["public_cost_eur"],item["public_meter_energy_kwh"]))
        elif (item["cost_status"] == "complete" and item["currency"] != "UNKNOWN"
                and item["energy_kind"] in ("charger_complete","charger_legacy")
                and item["energy_kwh"] is not None and item["energy_kwh"] > 0):
            groups[item["currency"]].append((item["known_cost"],item["energy_kwh"]))
    return {code:{"sessions":len(pairs), "cost":round(sum(c for c,_ in pairs),2),
                  "energy_kwh":round(sum(e for _,e in pairs),3),
                  "average_cost_per_kwh":round(sum(c for c,_ in pairs)/sum(e for _,e in pairs),4)}
            for code,pairs in sorted(groups.items())}

def build_charging_analytics(records: list | None, local_timezone=None) -> dict:
    """Aggregate valid completed sessions using Home Assistant's local calendar.

    Monetary values are never combined across currencies. When supplied, the
    local timezone determines month/year buckets; stored timestamps remain
    unchanged in the session comparison output.
    """
    monthly, yearly = defaultdict(list), defaultdict(list)
    comparisons = []
    seen = set()
    for record in records or []:
        if not isinstance(record, dict) or record.get("status") != "completed":
            continue
        try:
            started = datetime.fromisoformat(record.get("started_at") or "")
        except (TypeError, ValueError):
            continue
        # Legacy naive timestamps are interpreted in HA's configured zone,
        # not in the agent/browser timezone.
        if local_timezone is not None:
            started = started.replace(tzinfo=local_timezone) if started.tzinfo is None else started.astimezone(local_timezone)
        identity = record.get("session_id")
        identity = identity if isinstance(identity,str) and identity else None
        if identity and identity in seen:
            continue
        if identity:
            seen.add(identity)

        raw_energy = _number(record.get("energy_kwh"))
        energy, reported_source = session_reported_energy(record)
        # Historical aggregates require an explicit validity flag for raw
        # readings. Validated charger meters/tickets are independent of it.
        if reported_source in ("session_meter", "vehicle_telemetry") and not record.get("energy_valid"):
            energy = reported_source = None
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
        duration_summary = session_duration_summary(record)
        categorized = record.get("categorized_energy_efficiency")
        if not isinstance(categorized, dict):
            categorized = {}
        legacy_efficiency = record.get("energy_efficiency")
        legacy_pct = _number(legacy_efficiency.get("efficiency_pct")) if isinstance(legacy_efficiency, dict) else None
        category = categorized.get("category")
        efficiency = _number(categorized.get("efficiency_pct")) if categorized.get("status") == "available" else None
        if (efficiency is None and record.get("location_type") == "domestic"
                and record.get("charging_type") == "ac" and not categorized.get("status")):
            efficiency = legacy_pct
        if efficiency is not None and not 0 < efficiency <= 100:
            efficiency = None
        input_energy = _number(categorized.get("input_energy_kwh")) if categorized.get("status") == "available" else None
        battery_energy = _number(categorized.get("battery_energy_kwh")) if categorized.get("status") == "available" else None
        losses_energy = _number(categorized.get("losses_kwh")) if categorized.get("status") == "available" else None
        if input_energy is None and efficiency is not None and record.get("location_type") == "domestic":
            input_energy = _number(record.get("energy_input_kwh", record.get("energy_kwh")))
            battery_energy = _number(legacy_efficiency.get("dc_energy_kwh")) if isinstance(legacy_efficiency, dict) else None
            losses_energy = input_energy - battery_energy if input_energy is not None and battery_energy is not None else None
        if input_energy is None or battery_energy is None or input_energy <= 0 or battery_energy <= 0 or battery_energy > input_energy:
            input_energy = battery_energy = losses_energy = None
        soc_start, soc_end = _number(record.get("soc_start")), _number(record.get("soc_end"))
        soc_delta = round(soc_end - soc_start, 2) if soc_start is not None and soc_end is not None and 0 <= soc_start <= 100 and 0 <= soc_end <= 100 else None

        location_type = record.get("location_type") if record.get("location_type") in ("domestic", "public") else "unknown"
        charging_type = record.get("charging_type") if record.get("charging_type") in ("ac", "dc") else "unknown"
        public_cost = _number(record.get("public_cost_eur")) if location_type == "public" else None
        if public_cost is not None and public_cost < 0:
            public_cost = None
        # Independently measured charger energy or an explicitly entered
        # charger-ticket total; never use vehicle-side OTA for €/kWh.
        public_meter_energy = public_charger_input_kwh(record)
        if location_type == "public":
            # A reclassified record may retain a former domestic tariff. Its
            # public manual cost is the sole public cost source.
            known_cost = priced_energy = None
            complete_cost = False
        estimate_flag = categorized.get("estimated") if categorized.get("status") == "available" else (legacy_efficiency.get("estimated") if isinstance(legacy_efficiency, dict) else None)
        efficiency_basis = ("measured" if estimate_flag is False else "estimated" if estimate_flag is True else "unknown") if efficiency is not None else None
        normalized = {
            "started_at": record.get("started_at"),
            "energy_kwh": energy,
            "reported_energy_source": reported_source,
            "energy_kind": _energy_kind(record,energy,reported_source),
            "tariff_estimated": bool(record.get("tariff_estimated")),
            "vehicle_telemetry_energy_kwh": raw_energy if location_type == "public" and record.get("energy_valid") else None,
            "known_cost": known_cost,
            "currency": currency,
            "priced_energy_kwh": priced_energy,
            "cost_per_kwh": known_cost / priced_energy if currency != "UNKNOWN" and known_cost is not None and priced_energy else None,
            **duration_summary,
            "soc_delta": soc_delta,
            "efficiency_pct": efficiency,
            "efficiency_basis": efficiency_basis,
            "efficiency_category": category or ("domestic_ac" if location_type == "domestic" and charging_type == "ac" and efficiency is not None else None),
            "efficiency_input_energy_kwh": input_energy,
            "efficiency_battery_energy_kwh": battery_energy,
            "efficiency_losses_kwh": losses_energy,
            "location_type": location_type,
            "charging_type": charging_type,
            "public_cost_eur": public_cost,
            "energy_measurement_status": record.get("energy_measurement_status"),
            "public_meter_energy_kwh": public_meter_energy,
            "public_meter_energy_valid": public_meter_energy is not None,
            "public_cost_per_kwh": public_cost / public_meter_energy if (
                public_cost is not None and public_meter_energy is not None
            ) else None,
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
            effective_durations = [x["duration_seconds"] for x in items if x["duration_basis"] == "effective"]
            legacy_durations = [x["duration_seconds"] for x in items if x["duration_basis"] == "session_elapsed"]
            durations = effective_durations or legacy_durations
            duration_basis = "effective" if effective_durations else "session_elapsed" if legacy_durations else "unavailable"
            efficiency_items = [x for x in items if x["efficiency_pct"] is not None and x["efficiency_category"] == "domestic_ac"]
            efficiency_by_category = {}
            for efficiency_category in ("domestic_ac", "domestic_dc", "public_ac", "public_dc"):
                category_items = [
                    x for x in items
                    if x["efficiency_pct"] is not None
                    and x["efficiency_category"] == efficiency_category
                ]
                category_pct, category_input, category_battery, weighted_sessions = _aggregate_efficiency(category_items)
                efficiency_by_category[efficiency_category] = {
                    "efficiency_pct": round(category_pct, 1) if category_pct is not None else None,
                    "sessions": len(category_items),
                    "efficiency_by_method": _efficiency_methods(category_items),
                    "energy_weighted_sessions": weighted_sessions,
                    "sessions_without_energy_pair": len(category_items) - weighted_sessions,
                    "input_energy_kwh": round(category_input, 3) if category_input is not None else None,
                    "battery_energy_kwh": round(category_battery, 3) if category_battery is not None else None,
                    "losses_kwh": round(category_input - category_battery, 3)
                    if category_input is not None and category_battery is not None else None,
                }
            weighted_efficiency, aggregated_input, aggregated_battery, weighted_sessions = _aggregate_efficiency(efficiency_items)
            efficiency_input = aggregated_input or 0.0
            efficiency_battery = aggregated_battery or 0.0
            currencies = defaultdict(lambda: {"known_cost": 0.0, "priced_cost": 0.0, "priced_energy_kwh": 0.0, "complete_sessions": 0, "known_cost_sessions": 0})
            for item in items:
                if item["location_type"] == "public":
                    continue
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
            public_cost_items = [x for x in items if x["public_cost_eur"] is not None]
            public_energy_items = [
                x for x in public_cost_items
                if x.get("public_meter_energy_kwh") is not None
                and x.get("public_meter_energy_valid")
            ]
            public_priced_energy = sum(x["public_meter_energy_kwh"] for x in public_energy_items)
            public_priced_cost = sum(x["public_cost_eur"] for x in public_energy_items)
            output[key] = {
                "sessions": len(items),
                "energy_sessions": len(energies),
                "vehicle_telemetry_energy_sessions": sum(x["reported_energy_source"] == "vehicle_telemetry" for x in items),
                # Preserve the legacy recorded sum, but expose separate
                # evidence totals and matched-cost coverage for new clients.
                "energy_kwh": round(sum(energies), 3),
                "energy_coverage": _energy_coverage(items),
                "complete_cost_pairs_by_currency": _complete_cost_pairs(items),
                "estimated_cost_sessions": sum(x["tariff_estimated"] and x["known_cost"] is not None for x in items),
                "average_energy_per_session_kwh": round(sum(energies) / len(energies), 3) if energies else None,
                "known_cost": single["known_cost"] if single else None,
                "currency": single_code if single_code != "UNKNOWN" else None,
                "priced_energy_kwh": single["priced_energy_kwh"] if single else None,
                "average_cost_per_kwh": single["average_cost_per_kwh"] if single else None,
                "cost_complete_sessions": sum(x["complete_sessions"] for x in currency_breakdown.values()),
                "public_cost_eur": round(sum(x["public_cost_eur"] for x in public_cost_items), 2) if public_cost_items else None,
                "public_cost_sessions": len(public_cost_items),
                "public_priced_energy_kwh": round(public_priced_energy, 3) if public_priced_energy > 0 else None,
                "public_average_cost_per_kwh_eur": round(public_priced_cost / public_priced_energy, 4) if public_priced_energy > 0 else None,
                "average_duration_minutes": round(sum(durations) / len(durations) / 60, 1) if durations else None,
                "average_duration_basis": duration_basis,
                "duration_sessions": len(durations),
                "average_efficiency_pct": round(weighted_efficiency, 1) if weighted_efficiency is not None else None,
                "efficiency_by_category": efficiency_by_category,
                "efficiency_sessions": len(efficiency_items),
                "efficiency_weighted_sessions": weighted_sessions,
                "efficiency_sessions_without_energy_pair": len(efficiency_items) - weighted_sessions,
                "efficiency_input_energy_kwh": round(efficiency_input, 3) if efficiency_input > 0 else None,
                "efficiency_battery_energy_kwh": round(efficiency_battery, 3) if efficiency_battery > 0 else None,
                "currency_breakdown": currency_breakdown,
            }
        return output

    def absolute_start(item):
        parsed=datetime.fromisoformat(item["started_at"])
        return (parsed.replace(tzinfo=local_timezone or timezone.utc) if parsed.tzinfo is None else parsed).timestamp()
    comparisons.sort(key=absolute_start,reverse=True)
    def category_stats(items, public=False, separate_efficiency=False):
        energies = [x["energy_kwh"] for x in items if x["energy_kwh"] is not None]
        efficiency_items = [x for x in items if x["efficiency_pct"] is not None]
        weighted_efficiency, aggregated_input, aggregated_battery, weighted_sessions = _aggregate_efficiency(efficiency_items)
        input_energy = aggregated_input or 0.0
        battery_energy = aggregated_battery or 0.0
        efficiency_fields = {
            "efficiency_pct": round(weighted_efficiency, 1) if weighted_efficiency is not None else None,
            "efficiency_by_method": _efficiency_methods(efficiency_items),
            "efficiency_sessions": len(efficiency_items),
            "efficiency_weighted_sessions": weighted_sessions,
            "efficiency_sessions_without_energy_pair": len(efficiency_items) - weighted_sessions,
            "efficiency_input_energy_kwh": round(input_energy, 3) if input_energy > 0 else None,
            "efficiency_battery_energy_kwh": round(battery_energy, 3) if battery_energy > 0 else None,
            "efficiency_losses_kwh": round(input_energy - battery_energy, 3) if input_energy > 0 and battery_energy > 0 else None,
        }
        if public:
            priced = [x for x in items if x["public_cost_eur"] is not None]
            cost_total = sum(x["public_cost_eur"] for x in priced)
            # €/kWh must use only matched cost + valid measured-energy sessions.
            # Do not let a priced session with missing OTA energy inflate the
            # numerator while its energy is absent from the denominator.
            energy_priced = [
                x for x in priced
                if x.get("public_meter_energy_kwh") is not None
                and x.get("public_meter_energy_valid")
            ]
            priced_energy = sum(x["public_meter_energy_kwh"] for x in energy_priced)
            cost_for_energy = sum(x["public_cost_eur"] for x in energy_priced)
            return {
                "sessions": len(items),
                "energy_sessions": len(energies),
                "vehicle_telemetry_energy_sessions": sum(x["reported_energy_source"] == "vehicle_telemetry" for x in items),
                "energy_kwh": round(sum(energies), 3),
                "energy_coverage": _energy_coverage(items),
                "complete_cost_pairs_by_currency": _complete_cost_pairs(items),
                "known_cost_sessions": len(priced),
                "sessions_with_cost_pct": round(len(priced) / len(items) * 100, 1) if items else None,
                "known_cost_eur": round(cost_total, 2) if priced else None,
                "average_cost_per_session_eur": round(cost_total / len(priced), 2) if priced else None,
                "priced_energy_kwh": round(priced_energy, 3) if priced_energy > 0 else None,
                "average_cost_per_kwh_eur": round(cost_for_energy / priced_energy, 4) if priced_energy > 0 else None,
                **({
                    "efficiency_pct": None,
                    "efficiency_sessions": len(efficiency_items),
                    "efficiency_weighted_sessions": None,
                    "efficiency_sessions_without_energy_pair": None,
                    "efficiency_input_energy_kwh": None,
                    "efficiency_battery_energy_kwh": None,
                    "efficiency_losses_kwh": None,
                } if separate_efficiency else efficiency_fields),
                "efficiency_status": (
                    "separated_by_charging_type" if separate_efficiency
                    else "available" if weighted_efficiency is not None
                    else "not_measurable_without_valid_meter_and_battery_energy"
                ),
            }
        return {
            "sessions": len(items),
            "energy_sessions": len(energies),
            "energy_kwh": round(sum(energies), 3),
            "energy_coverage": _energy_coverage(items),
            "complete_cost_pairs_by_currency": _complete_cost_pairs(items),
            **({key: (value if key == "efficiency_sessions" else None)
                for key, value in efficiency_fields.items()} if separate_efficiency else efficiency_fields),
            "average_efficiency_pct": round(weighted_efficiency, 1) if weighted_efficiency is not None and not separate_efficiency else None,
        }

    domestic_items = [x for x in comparisons if x["location_type"] == "domestic"]
    domestic_ac = [x for x in domestic_items if x["charging_type"] == "ac"]
    domestic_dc = [x for x in domestic_items if x["charging_type"] == "dc"]
    domestic_unknown = [x for x in domestic_items if x["charging_type"] == "unknown"]
    public_items = [x for x in comparisons if x["location_type"] == "public"]
    public_ac = [x for x in public_items if x["charging_type"] == "ac"]
    public_dc = [x for x in public_items if x["charging_type"] == "dc"]
    public_unknown = [x for x in public_items if x["charging_type"] == "unknown"]
    charging_breakdown = {
        "domestic": category_stats(domestic_items, separate_efficiency=bool(domestic_dc or domestic_unknown)),
        "domestic_ac": category_stats(domestic_ac),
        "domestic_dc": category_stats(domestic_dc),
        "domestic_unknown": category_stats(domestic_unknown),
        # Public AC and DC efficiencies are deliberately reported only in
        # their dedicated buckets; a combined public percentage would mix
        # different charging technologies and measurement conditions.
        "public": category_stats(public_items, public=True, separate_efficiency=True),
        "public_ac": category_stats(public_ac, public=True),
        "public_dc": category_stats(public_dc, public=True),
        "public_unknown": category_stats(public_unknown, public=True),
    }

    return {
        "monthly": finalize(monthly),
        "yearly": finalize(yearly),
        "session_comparisons": comparisons[:50],
        "session_count": len(comparisons),
        "energy_coverage": _energy_coverage(comparisons),
        "complete_cost_pairs_by_currency": _complete_cost_pairs(comparisons),
        "charging_breakdown": charging_breakdown,
    }
