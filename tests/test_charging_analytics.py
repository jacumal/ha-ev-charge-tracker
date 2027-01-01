from datetime import datetime, timedelta, timezone

from custom_components.ev_charge_tracker.charging_analytics import build_charging_analytics


def _session(started, **overrides):
    record = {
        "status": "completed", "started_at": started,
        "ended_at": (datetime.fromisoformat(started) + timedelta(hours=1)).isoformat() if started != "not-a-date" else None,
        "energy_valid": True, "energy_kwh": 20.0, "known_cost": 4.0,
        "priced_energy_kwh": 20.0, "cost_status": "complete", "currency": "EUR",
        "soc_start": 40.0, "soc_end": 60.0, "energy_efficiency": {"efficiency_pct": 90.0},
    }
    record.update(overrides)
    return record


def test_monthly_and_yearly_analytics_aggregate_sessions_and_costs():
    records = [_session("2026-01-03T08:00:00+00:00"), _session("2026-01-20T08:00:00+00:00", energy_kwh=10.0, known_cost=2.5, priced_energy_kwh=10.0), _session("2026-02-01T08:00:00+00:00", energy_kwh=30.0, known_cost=6.0, priced_energy_kwh=30.0)]
    result = build_charging_analytics(records)
    january = result["monthly"]["2026-01"]
    assert january["sessions"] == 2 and january["energy_kwh"] == 30.0
    assert january["known_cost"] == 6.5 and january["average_cost_per_kwh"] == 0.2167
    assert january["average_energy_per_session_kwh"] == 15.0
    assert result["yearly"]["2026"]["sessions"] == 3 and result["yearly"]["2026"]["energy_kwh"] == 60.0
    assert result["session_count"] == 3


def test_partial_cost_is_reported_without_claiming_full_pricing():
    result = build_charging_analytics([_session("2026-03-10T08:00:00+00:00", known_cost=1.25, priced_energy_kwh=5.0, cost_status="partial")])
    item = result["monthly"]["2026-03"]
    assert item["known_cost"] == 1.25 and item["average_cost_per_kwh"] == 0.25
    assert item["cost_complete_sessions"] == 0


def test_invalid_or_in_progress_sessions_are_excluded_but_missing_metrics_count():
    result = build_charging_analytics([_session("not-a-date"), _session("2026-03-10T08:00:00+00:00", status="charging"), {"status": "completed", "started_at": "2026-03-11T08:00:00+00:00"}])
    item = result["monthly"]["2026-03"]
    assert result["session_count"] == 1 and item["sessions"] == 1
    assert item["energy_kwh"] == 0.0 and item["average_energy_per_session_kwh"] is None
    assert item["average_cost_per_kwh"] is None and item["average_duration_minutes"] is None


def test_costs_are_never_combined_across_currencies():
    result = build_charging_analytics([
        _session("2026-04-01T08:00:00+00:00", known_cost=4, currency="EUR"),
        _session("2026-04-02T08:00:00+00:00", known_cost=5, currency="USD"),
    ])
    item = result["monthly"]["2026-04"]
    assert item["known_cost"] is None and item["average_cost_per_kwh"] is None
    assert item["currency"] is None
    assert item["currency_breakdown"]["EUR"]["known_cost"] == 4
    assert item["currency_breakdown"]["USD"]["known_cost"] == 5


def test_complete_cost_requires_a_valid_complete_amount_and_priced_energy():
    result = build_charging_analytics([_session("2026-05-01T08:00:00+00:00", cost_status="complete", known_cost=None, priced_energy_kwh=20)])
    assert result["monthly"]["2026-05"]["cost_complete_sessions"] == 0

 
def test_unknown_currency_costs_are_not_aggregated_with_each_other_or_known_currencies():
    result = build_charging_analytics([
        _session("2026-10-01T08:00:00+00:00", known_cost=4.0, priced_energy_kwh=20.0, currency=None),
        _session("2026-10-02T08:00:00+00:00", known_cost=5.0, priced_energy_kwh=25.0, currency=None),
        _session("2026-10-03T08:00:00+00:00", known_cost=3.0, priced_energy_kwh=15.0, currency="EUR"),
    ])
    month = result["monthly"]["2026-10"]
    unknown = month["currency_breakdown"]["UNKNOWN"]
    eur = month["currency_breakdown"]["EUR"]

    assert month["known_cost"] is None
    assert month["currency"] is None
    assert month["average_cost_per_kwh"] is None
    assert unknown["known_cost"] is None
    assert unknown["priced_energy_kwh"] is None
    assert unknown["known_cost_sessions"] == 2
    unknown_comparison = next(
        item for item in result["session_comparisons"]
        if item["started_at"] == "2026-10-02T08:00:00+00:00"
    )
    assert unknown_comparison["cost_per_kwh"] is None
    assert eur["known_cost"] == 3.0
    assert eur["average_cost_per_kwh"] == 0.2

    unknown_only = build_charging_analytics([
        _session("2026-11-01T08:00:00+00:00", known_cost=4.0, priced_energy_kwh=20.0, currency=None),
        _session("2026-11-02T08:00:00+00:00", known_cost=5.0, priced_energy_kwh=25.0, currency=None),
    ])["monthly"]["2026-11"]
    assert unknown_only["known_cost"] is None
    assert unknown_only["currency"] is None
    assert unknown_only["average_cost_per_kwh"] is None


def test_duration_rejects_negative_or_mixed_timezone_intervals_safely():
    result = build_charging_analytics([
        _session("2026-06-01T08:00:00+00:00", ended_at="2026-06-01T07:00:00+00:00"),
        _session("2026-06-02T08:00:00", ended_at="2026-06-02T09:00:00+00:00"),
    ])
    assert result["monthly"]["2026-06"]["average_duration_minutes"] == 60.0


def test_session_comparison_is_newest_first_and_bounded():
    first = datetime(2026, 1, 1, 8, tzinfo=timezone.utc)
    result = build_charging_analytics([_session((first + timedelta(days=day)).isoformat()) for day in range(60)])
    assert len(result["session_comparisons"]) == 50
    assert result["session_comparisons"][0]["started_at"] == (first + timedelta(days=59)).isoformat()


def test_mixed_tariff_sessions_keep_partial_and_complete_costs_separate_by_currency():
    result = build_charging_analytics([
        _session("2026-09-01T08:00:00+00:00", energy_kwh=20.0, known_cost=2.0, priced_energy_kwh=10.0, cost_status="partial", currency="EUR"),
        _session("2026-09-02T08:00:00+00:00", energy_kwh=15.0, known_cost=1.8, priced_energy_kwh=15.0, cost_status="complete", currency="EUR"),
        _session("2026-09-03T08:00:00+00:00", energy_kwh=10.0, known_cost=2.5, priced_energy_kwh=10.0, cost_status="complete", currency="USD"),
        _session("2026-09-04T08:00:00+00:00", energy_kwh=8.0, known_cost=None, priced_energy_kwh=None, cost_status="unknown", currency="EUR"),
    ])
    month = result["monthly"]["2026-09"]
    eur = month["currency_breakdown"]["EUR"]
    usd = month["currency_breakdown"]["USD"]

    assert month["sessions"] == 4
    assert month["energy_kwh"] == 53.0
    assert month["known_cost"] is None  # EUR and USD are never added together.
    assert month["currency"] is None
    assert eur["known_cost"] == 3.8
    assert eur["priced_energy_kwh"] == 25.0
    assert eur["average_cost_per_kwh"] == 0.152
    assert eur["complete_sessions"] == 1
    assert eur["known_cost_sessions"] == 2
    assert usd["known_cost"] == 2.5
    assert usd["priced_energy_kwh"] == 10.0
    assert usd["complete_sessions"] == 1
    assert month["cost_complete_sessions"] == 2


def test_cost_average_excludes_known_amount_without_priced_energy():
    result = build_charging_analytics([
        _session("2026-07-01T08:00:00+00:00", known_cost=2.0, priced_energy_kwh=10.0, cost_status="partial"),
        _session("2026-07-02T08:00:00+00:00", known_cost=5.0, priced_energy_kwh=None, cost_status="partial"),
    ])
    item = result["monthly"]["2026-07"]
    assert item["known_cost"] == 7.0
    assert item["average_cost_per_kwh"] == 0.2
    assert item["currency_breakdown"]["EUR"]["known_cost"] == 7.0


def test_cost_average_excludes_energy_without_a_known_monetary_amount():
    result = build_charging_analytics([
        _session("2026-08-01T08:00:00+00:00", known_cost=2.0, priced_energy_kwh=10.0, cost_status="partial"),
        _session("2026-08-02T08:00:00+00:00", known_cost=None, priced_energy_kwh=20.0, cost_status="partial"),
    ])
    item = result["monthly"]["2026-08"]
    assert item["known_cost"] == 2.0
    assert item["average_cost_per_kwh"] == 0.2
    assert item["currency_breakdown"]["EUR"]["priced_energy_kwh"] == 10.0


def test_monthly_and_yearly_buckets_use_home_assistant_local_timezone():
    from zoneinfo import ZoneInfo

    # 23:30 UTC on 31 December is 00:30 on 1 January in Madrid.
    record = _session("2026-12-31T23:30:00+00:00")
    result = build_charging_analytics([record], local_timezone=ZoneInfo("Europe/Madrid"))

    assert "2027-01" in result["monthly"]
    assert "2026-12" not in result["monthly"]
    assert "2027" in result["yearly"]
    assert "2026" not in result["yearly"]
    assert result["session_comparisons"][0]["started_at"] == record["started_at"]


def test_charging_breakdown_separates_domestic_public_ac_and_dc():
    records = [
        _session(
            "2026-12-01T08:00:00+00:00",
            location_type="domestic",
            charging_type="ac",
            energy_kwh=24.0,
            energy_efficiency={"efficiency_pct": 91.0},
            odometer_start_km=1000.0,
            odometer_end_km=1100.0,
        ),
        _session(
            "2026-12-02T08:00:00+00:00",
            location_type="public",
            charging_type="ac",
            energy_kwh=20.0,
            energy_measurement_status="complete",
            energy_input_kwh=20.0,
            energy_input_valid=True,
            energy_measurement_point_verified=True,
            measurement_quality="validated",
            public_cost_eur=8.0,
            odometer_start_km=1100.0,
            odometer_end_km=1200.0,
            energy_efficiency={"efficiency_pct": 99.0},
        ),
        _session(
            "2026-12-03T08:00:00+00:00",
            location_type="public",
            charging_type="dc",
            energy_kwh=40.0,
            energy_measurement_status="complete",
            energy_input_kwh=40.0,
            energy_input_valid=True,
            energy_measurement_point_verified=True,
            measurement_quality="validated",
            public_cost_eur=20.0,
            odometer_start_km=1200.0,
            odometer_end_km=1300.0,
        ),
        _session(
            "2026-12-04T08:00:00+00:00",
            location_type="public",
            charging_type="unknown",
            energy_kwh=10.0,
            public_cost_eur=None,
        ),
    ]

    result = build_charging_analytics(records)
    breakdown = result["charging_breakdown"]

    assert breakdown["domestic"]["sessions"] == 1
    assert breakdown["domestic"]["average_efficiency_pct"] == 91.0
    assert breakdown["public"]["sessions"] == 3
    assert breakdown["public"]["known_cost_sessions"] == 2
    assert breakdown["public"]["known_cost_eur"] == 28.0
    assert breakdown["public"]["average_cost_per_session_eur"] == 14.0
    assert breakdown["public"]["sessions_with_cost_pct"] == round(2 / 3 * 100, 1)
    assert breakdown["public"]["priced_energy_kwh"] == 60.0
    assert breakdown["public"]["average_cost_per_kwh_eur"] == round(28 / 60, 4)
    assert "cost_per_100km_eur" not in breakdown["public"]
    assert breakdown["public"]["efficiency_pct"] is None
    assert breakdown["public"]["efficiency_status"] == "separated_by_charging_type"
    assert breakdown["public_ac"]["sessions"] == 1
    assert breakdown["public_ac"]["known_cost_eur"] == 8.0
    assert breakdown["public_dc"]["sessions"] == 1
    assert breakdown["public_dc"]["known_cost_eur"] == 20.0
    assert breakdown["public_unknown"]["sessions"] == 1
    # Public efficiency must not leak into the domestic calculation.
    assert result["session_comparisons"][1]["efficiency_pct"] is None


def test_public_cost_per_100km_is_not_reported_without_driving_consumption_data():
    result = build_charging_analytics([
        _session(
            "2026-12-10T08:00:00+00:00",
            location_type="public", charging_type="dc",
            energy_kwh=20.0, public_cost_eur=10.0,
            odometer_start_km=100.0, odometer_end_km=100.0,
        ),
    ])
    stats = result["charging_breakdown"]["public"]
    # Odometer does not advance while charging; charging-session distance is
    # not a valid proxy for vehicle driving consumption.
    assert "cost_per_100km_eur" not in stats


def test_public_cost_statistics_keep_missing_amounts_and_energy_unknown():
    result = build_charging_analytics([
        _session(
            "2026-12-20T08:00:00+00:00",
            location_type="public", charging_type="ac",
            energy_valid=False, energy_kwh=0.0, public_cost_eur=5.0,
        ),
        _session(
            "2026-12-21T08:00:00+00:00",
            location_type="public", charging_type="ac",
            energy_valid=True, energy_kwh=10.0, energy_measurement_status="complete", public_cost_eur=None,
        ),
    ])
    stats = result["charging_breakdown"]["public"]
    assert stats["known_cost_eur"] == 5.0
    assert stats["priced_energy_kwh"] is None
    assert stats["average_cost_per_kwh_eur"] is None
    assert stats["sessions_with_cost_pct"] == 50.0


def test_public_average_cost_per_kwh_uses_only_costs_with_valid_energy():
    result = build_charging_analytics([
        _session(
            "2026-12-22T08:00:00+00:00",
            location_type="public", charging_type="ac",
            energy_valid=True, energy_kwh=10.0,
            energy_measurement_status="complete", public_cost_eur=5.0,
            energy_input_kwh=10.0, energy_input_valid=True,
            energy_measurement_point_verified=True, measurement_quality="validated",
        ),
        _session(
            "2026-12-23T08:00:00+00:00",
            location_type="public", charging_type="dc",
            energy_valid=False, energy_kwh=0.0, public_cost_eur=10.0,
        ),
    ])
    stats = result["charging_breakdown"]["public"]
    # The second session's €10 is included in known total cost/session stats,
    # but must not be divided by the first session's 10 kWh.
    assert stats["known_cost_eur"] == 15.0
    assert stats["average_cost_per_session_eur"] == 7.5
    assert stats["priced_energy_kwh"] == 10.0
    assert stats["average_cost_per_kwh_eur"] == 0.5


def test_public_partial_energy_is_not_used_for_full_session_cost_per_kwh():
    result = build_charging_analytics([
        _session(
            "2026-12-22T08:00:00+00:00",
            location_type="public", charging_type="ac",
            energy_valid=True, energy_kwh=5.0,
            energy_measurement_status="partial",
            public_cost_eur=10.0,
        ),
        _session(
            "2026-12-23T08:00:00+00:00",
            location_type="public", charging_type="dc",
            energy_valid=True, energy_kwh=20.0,
            energy_measurement_status="complete",
            public_cost_eur=10.0,
            energy_input_kwh=20.0, energy_input_valid=True,
            energy_measurement_point_verified=True, measurement_quality="validated",
        ),
    ])
    stats = result["charging_breakdown"]["public"]
    assert stats["known_cost_eur"] == 20.0
    assert stats["priced_energy_kwh"] == 20.0
    assert stats["average_cost_per_kwh_eur"] == 0.5
    partial = next(
        item for item in result["session_comparisons"]
        if item["energy_measurement_status"] == "partial"
    )
    assert partial["public_cost_per_kwh"] is None


def test_categorized_efficiency_is_energy_weighted_and_separated_by_charge_type():
    records = [
        _session(
            "2026-12-01T08:00:00+00:00",
            location_type="domestic", charging_type="ac",
            energy_efficiency={"efficiency_pct": 90.0},
            categorized_energy_efficiency={
                "status": "available", "category": "domestic_ac",
                "input_energy_kwh": 10.0, "battery_energy_kwh": 9.0,
                "losses_kwh": 1.0, "efficiency_pct": 90.0,
            },
        ),
        _session(
            "2026-12-02T08:00:00+00:00",
            location_type="domestic", charging_type="ac",
            energy_efficiency={"efficiency_pct": 80.0},
            categorized_energy_efficiency={
                "status": "available", "category": "domestic_ac",
                "input_energy_kwh": 30.0, "battery_energy_kwh": 24.0,
                "losses_kwh": 6.0, "efficiency_pct": 80.0,
            },
        ),
        _session(
            "2026-12-03T08:00:00+00:00",
            location_type="public", charging_type="ac",
            energy_efficiency={"efficiency_pct": 99.0},
            categorized_energy_efficiency={
                "status": "available", "category": "public_ac",
                "input_energy_kwh": 20.0, "battery_energy_kwh": 18.0,
                "losses_kwh": 2.0, "efficiency_pct": 90.0,
            },
            energy_measurement_status="complete",
        ),
        _session(
            "2026-12-04T08:00:00+00:00",
            location_type="public", charging_type="dc",
            categorized_energy_efficiency={
                "status": "available", "category": "public_dc",
                "input_energy_kwh": 40.0, "battery_energy_kwh": 30.0,
                "losses_kwh": 10.0, "efficiency_pct": 75.0,
            },
            energy_measurement_status="complete",
        ),
    ]

    result = build_charging_analytics(records)
    breakdown = result["charging_breakdown"]

    domestic = breakdown["domestic"]
    assert domestic["efficiency_sessions"] == 2
    assert domestic["efficiency_input_energy_kwh"] == 40.0
    assert domestic["efficiency_battery_energy_kwh"] == 33.0
    assert domestic["efficiency_losses_kwh"] == 7.0
    assert domestic["average_efficiency_pct"] == 82.5

    # The combined public bucket must not calculate a blended AC/DC
    # efficiency; those results belong to the separate technology buckets.
    public = breakdown["public"]
    assert public["efficiency_pct"] is None
    assert public["efficiency_status"] == "separated_by_charging_type"
    assert public["efficiency_sessions"] == 2

    public_ac = breakdown["public_ac"]
    assert public_ac["efficiency_sessions"] == 1
    assert public_ac["efficiency_pct"] == 90.0
    assert public_ac["efficiency_losses_kwh"] == 2.0

    public_dc = breakdown["public_dc"]
    assert public_dc["efficiency_sessions"] == 1
    assert public_dc["efficiency_pct"] == 75.0
    assert public_dc["efficiency_losses_kwh"] == 10.0

    # Monthly and yearly analytics retain all three categories independently.
    month = result["monthly"]["2026-12"]
    assert month["average_efficiency_pct"] == 82.5
    assert month["efficiency_sessions"] == 2
    assert month["efficiency_by_category"]["domestic_ac"]["efficiency_pct"] == 82.5
    assert month["efficiency_by_category"]["public_ac"]["efficiency_pct"] == 90.0
    assert month["efficiency_by_category"]["public_dc"]["efficiency_pct"] == 75.0
    year = result["yearly"]["2026"]["efficiency_by_category"]
    assert year["domestic_ac"]["efficiency_pct"] == 82.5
    assert year["public_ac"]["efficiency_pct"] == 90.0
    assert year["public_dc"]["efficiency_pct"] == 75.0


def test_public_legacy_efficiency_is_not_misclassified_as_verified_grid_efficiency():
    result = build_charging_analytics([
        _session(
            "2026-12-10T08:00:00+00:00",
            location_type="public", charging_type="dc",
            energy_efficiency={"efficiency_pct": 95.0},
        ),
    ])
    stats = result["charging_breakdown"]["public_dc"]
    assert stats["efficiency_pct"] is None
    assert stats["efficiency_sessions"] == 0


def test_monthly_and_yearly_public_manual_costs_are_separately_aggregated():
    result = build_charging_analytics([
        _session(
            "2026-12-10T08:00:00+00:00",
            location_type="public", charging_type="ac",
            energy_valid=True, energy_kwh=20.0, known_cost=None, priced_energy_kwh=None,
            energy_measurement_status="complete", public_cost_eur=8.0,
            energy_input_kwh=20.0, energy_input_valid=True,
            energy_measurement_point_verified=True, measurement_quality="validated",
        ),
        _session(
            "2026-12-11T08:00:00+00:00",
            location_type="public", charging_type="dc",
            energy_valid=True, energy_kwh=30.0, known_cost=None, priced_energy_kwh=None,
            energy_measurement_status="partial", public_cost_eur=12.0,
        ),
        _session(
            "2026-12-12T08:00:00+00:00",
            location_type="domestic", charging_type="ac",
            energy_kwh=10.0, known_cost=1.5, priced_energy_kwh=10.0,
            cost_status="complete",
        ),
    ])
    month = result["monthly"]["2026-12"]
    year = result["yearly"]["2026"]
    assert month["known_cost"] == 1.5
    assert month["public_cost_eur"] == 20.0
    assert month["public_cost_sessions"] == 2
    assert month["public_priced_energy_kwh"] == 20.0
    assert month["public_average_cost_per_kwh_eur"] == 0.4
    assert year["public_cost_eur"] == 20.0
    assert year["public_cost_sessions"] == 2
    assert year["public_priced_energy_kwh"] == 20.0
    assert year["public_average_cost_per_kwh_eur"] == 0.4


def test_complete_vehicle_ota_energy_is_not_used_as_public_cost_meter():
    result = build_charging_analytics([
        _session(
            "2026-12-24T08:00:00+00:00",
            location_type="public", charging_type="dc",
            energy_valid=True, energy_kwh=30.0,
            energy_measurement_status="complete", public_cost_eur=15.0,
            energy_source="leapmotor_ota_power_integration",
            energy_input_valid=False,
            energy_measurement_point_verified=False,
        ),
    ])
    stats = result["charging_breakdown"]["public"]
    assert stats["known_cost_eur"] == 15.0
    assert stats["priced_energy_kwh"] is None
    assert stats["average_cost_per_kwh_eur"] is None
    comparison = result["session_comparisons"][0]
    assert comparison["energy_kwh"] == 30.0  # OTA analytics remain visible.
    assert comparison["public_meter_energy_kwh"] is None
    assert comparison["public_cost_per_kwh"] is None


def test_incomplete_legacy_efficiency_does_not_poison_valid_weighted_sessions():
    result = build_charging_analytics([
        _session(
            "2026-12-11T08:00:00+00:00",
            location_type="domestic",
            charging_type="ac",
            categorized_energy_efficiency={
                "status": "available",
                "category": "domestic_ac",
                "input_energy_kwh": 10.0,
                "battery_energy_kwh": 8.0,
                "efficiency_pct": 80.0,
            },
        ),
        _session(
            "2026-12-12T08:00:00+00:00",
            location_type="domestic",
            charging_type="ac",
            categorized_energy_efficiency={
                "status": "available",
                "category": "domestic_ac",
                "efficiency_pct": 90.0,
            },
        ),
    ])

    domestic = result["charging_breakdown"]["domestic"]
    assert domestic["efficiency_sessions"] == 2
    assert domestic["efficiency_weighted_sessions"] == 1
    assert domestic["efficiency_sessions_without_energy_pair"] == 1
    assert domestic["average_efficiency_pct"] == 80.0
    assert domestic["efficiency_input_energy_kwh"] == 10.0

    monthly = result["monthly"]["2026-12"]
    assert monthly["efficiency_by_category"]["domestic_ac"]["sessions"] == 2
    assert monthly["efficiency_by_category"]["domestic_ac"]["energy_weighted_sessions"] == 1
    assert monthly["efficiency_by_category"]["domestic_ac"]["sessions_without_energy_pair"] == 1
    assert monthly["efficiency_by_category"]["domestic_ac"]["efficiency_pct"] == 80.0


def test_multiple_legacy_percentages_without_energy_pairs_are_not_averaged():
    result = build_charging_analytics([
        _session(
            "2026-12-13T08:00:00+00:00",
            location_type="domestic",
            charging_type="ac",
            energy_efficiency={"efficiency_pct": 80.0},
        ),
        _session(
            "2026-12-14T08:00:00+00:00",
            location_type="domestic",
            charging_type="ac",
            energy_efficiency={"efficiency_pct": 90.0},
        ),
    ])

    domestic = result["charging_breakdown"]["domestic"]
    assert domestic["efficiency_sessions"] == 2
    assert domestic["efficiency_weighted_sessions"] == 0
    assert domestic["efficiency_sessions_without_energy_pair"] == 2
    assert domestic["average_efficiency_pct"] is None


def test_receipt_replaces_ota_in_all_energy_statistics_without_mutating_records():
    public = _session(
        "2026-12-10T08:00:00+00:00", location_type="public", charging_type="dc",
        energy_kwh=12, energy_measurement_status="partial", public_receipt_energy_kwh=25.5,
        public_cost_eur=10, known_cost=None, priced_energy_kwh=None,
    )
    unknown = _session(
        "2026-12-11T08:00:00+00:00", location_type="public", charging_type="unknown",
        energy_valid=False, energy_kwh=0, public_receipt_energy_kwh=16,
        public_cost_eur=4, known_cost=None, priced_energy_kwh=None,
    )
    home = _session("2026-12-12T08:00:00+00:00", location_type="domestic", charging_type="ac",
                    energy_kwh=8, public_receipt_energy_kwh=99, priced_energy_kwh=8)
    records = [public, unknown, home]
    def check(total, public_total, source, value):
        result = build_charging_analytics(records)
        assert result["monthly"]["2026-12"]["energy_kwh"] == total
        assert result["yearly"]["2026"]["energy_kwh"] == total
        assert result["charging_breakdown"]["public"]["energy_kwh"] == public_total
        assert result["charging_breakdown"]["domestic"]["energy_kwh"] == 8
        comparison = result["session_comparisons"][-1]
        assert comparison["energy_kwh"] == value
        assert comparison["reported_energy_source"] == source
        assert comparison["vehicle_telemetry_energy_kwh"] == 12
        assert public["energy_kwh"] == 12
        return result
    initial = check(49.5, 41.5, "charger_receipt", 25.5)
    assert initial["monthly"]["2026-12"]["public_priced_energy_kwh"] == 41.5
    assert initial["charging_breakdown"]["public_unknown"]["energy_kwh"] == 16
    public["public_receipt_energy_kwh"] = 20
    check(44, 36, "charger_receipt", 20)
    public.update(energy_input_kwh=27, energy_input_valid=True,
                  energy_measurement_point_verified=True, measurement_quality="validated")
    check(51, 43, "charger_meter", 27)
    public.update(energy_input_valid=False, public_receipt_energy_kwh=None)
    fallback = check(36, 28, "vehicle_telemetry", 12)
    assert fallback["monthly"]["2026-12"]["vehicle_telemetry_energy_sessions"] == 1
    assert fallback["monthly"]["2026-12"]["public_priced_energy_kwh"] == 16


def test_effective_duration_means_never_mix_legacy_or_partial_accounting():
    records = [
        _session("2026-12-01T08:00:00+00:00",
                 state_last_accounted_at="2026-12-01T09:00:00+00:00",
                 state_durations_seconds={"charging": 2400, "paused": 600, "stop": 600}),
        _session("2026-12-02T08:00:00+00:00"),
        _session("2026-12-03T08:00:00+00:00",
                 state_last_accounted_at="2026-12-03T09:00:00+00:00",
                 state_durations_seconds={"charging": 600, "paused": 600, "stop": 0}),
    ]
    analytics = build_charging_analytics(records)
    month = analytics["monthly"]["2026-12"]
    assert month["average_duration_minutes"] == 40
    assert month["average_duration_basis"] == "effective"
    assert month["duration_sessions"] == 1
    assert [r["duration_basis"] for r in analytics["session_comparisons"]] == [
        "effective_partial", "session_elapsed", "effective"
    ]
    assert [r["duration_seconds"] for r in analytics["session_comparisons"]] == [600, 3600, 2400]


def test_domestic_ac_dc_pending_categories_do_not_mix_efficiency_or_energy():
    items=[]
    for day,typ,kwh,eff in [(1,"ac",10,80),(2,"dc",20,90),(3,"unknown",30,None)]:
        record=_session(f"2026-12-0{day}T08:00:00+00:00", location_type="domestic",
                        charging_type=typ, energy_kwh=kwh, categorized_energy_efficiency={
                            "status":"available" if eff else "unknown_category",
                            "category":"domestic_"+typ if eff else None,
                            "efficiency_pct":eff,"input_energy_kwh":kwh,
                            "battery_energy_kwh":kwh*eff/100 if eff else None})
        items.append(record)
    result=build_charging_analytics(items)
    breakdown=result["charging_breakdown"]
    assert breakdown["domestic"]["sessions"]==3 and breakdown["domestic"]["energy_kwh"]==60
    assert breakdown["domestic"]["average_efficiency_pct"] is None
    assert breakdown["domestic_ac"]["average_efficiency_pct"]==80
    assert breakdown["domestic_dc"]["average_efficiency_pct"]==90
    assert breakdown["domestic_unknown"]["average_efficiency_pct"] is None
    month=result["monthly"]["2026-12"]
    assert month["efficiency_by_category"]["domestic_dc"]["efficiency_pct"]==90
    assert month["efficiency_by_category"]["domestic_ac"]["efficiency_pct"]==80


def test_efficiency_methods_are_separated_within_category():
    records = []
    for i, method, battery in [(1, False, 18), (2, True, 16), (3, None, 14)]:
        records.append(_session(f"2026-03-0{i}T08:00:00+00:00",
            location_type="domestic", charging_type="ac",
            categorized_energy_efficiency={
                "status": "available", "category": "domestic_ac",
                "input_energy_kwh": 20, "battery_energy_kwh": battery,
                "efficiency_pct": battery/20*100, "estimated": method}))
    analytics = build_charging_analytics(records)
    for methods in (analytics["charging_breakdown"]["domestic_ac"]["efficiency_by_method"],
                    analytics["monthly"]["2026-03"]["efficiency_by_category"]["domestic_ac"]["efficiency_by_method"]):
        assert methods["measured"]["efficiency_pct"] == 90
        assert methods["estimated"]["efficiency_pct"] == 80
        assert methods["unknown"]["efficiency_pct"] == 70
        assert all(m["sessions"] == 1 for m in methods.values())


def test_energy_coverage_does_not_conflate_ticket_partial_counter_and_vehicle_telemetry():
    records = [
        _session("2026-12-31T23:30:00+00:00",session_id="unique-ticket",location_type="public",charging_type="dc",
                 energy_kwh=12,public_receipt_energy_kwh=28.49,public_cost_eur=10),
        _session("2027-01-01T01:00:00+00:00",location_type="public",charging_type="ac",
                 energy_kwh=9,public_cost_eur=4,energy_measurement_status="partial"),
        _session("2027-01-01T02:00:00+00:00",location_type="domestic",charging_type="ac",
                 energy_kwh=34.53,energy_meter_complete=True,known_cost=6.93,priced_energy_kwh=34.53),
        _session("2027-01-01T04:00:00+00:00",location_type="domestic",charging_type="ac",
                 energy_kwh=5,energy_meter_complete=False,known_cost=2,priced_energy_kwh=5),
        _session("2027-01-01T06:00:00+00:00",location_type="domestic",energy_kwh=2,energy_valid=False,known_cost=None),
    ]
    from zoneinfo import ZoneInfo
    result=build_charging_analytics(records+[records[0]],local_timezone=ZoneInfo("Europe/Madrid"))
    month=result["monthly"]["2027-01"]
    assert month["sessions"]==5
    coverage=month["energy_coverage"]
    assert coverage["charger_complete"]=={"sessions":2,"energy_kwh":63.02}
    assert coverage["vehicle_telemetry"]=={"sessions":1,"energy_kwh":9}
    assert coverage["charger_partial"]=={"sessions":1,"energy_kwh":5}
    assert coverage["missing"]=={"sessions":1,"energy_kwh":None}
    assert month["complete_cost_pairs_by_currency"]["EUR"]=={
        "sessions":2,"cost":16.93,"energy_kwh":63.02,"average_cost_per_kwh":round(16.93/63.02,4)}
    # Former domestic costs on public corrected records do not double count.
    assert month["known_cost"]==8.93
    assert month["public_cost_eur"]==14
