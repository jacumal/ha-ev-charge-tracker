from datetime import datetime, timedelta, timezone

from custom_components.ev_charge_tracker.charging_analytics import build_charging_analytics


def _session(started, **overrides):
    record = {
        "status": "completed",
        "started_at": started,
        "ended_at": (datetime.fromisoformat(started) + timedelta(hours=1)).isoformat() if started != "not-a-date" else None,
        "energy_valid": True,
        "energy_kwh": 20.0,
        "known_cost": 4.0,
        "priced_energy_kwh": 20.0,
        "cost_status": "complete",
        "soc_start": 40.0,
        "soc_end": 60.0,
        "energy_efficiency": {"efficiency_pct": 90.0},
    }
    record.update(overrides)
    return record


def test_monthly_and_yearly_analytics_aggregate_sessions_and_costs():
    records = [
        _session("2026-01-03T08:00:00+00:00"),
        _session("2026-01-20T08:00:00+00:00", energy_kwh=10.0, known_cost=2.5, priced_energy_kwh=10.0),
        _session("2026-02-01T08:00:00+00:00", energy_kwh=30.0, known_cost=6.0, priced_energy_kwh=30.0),
    ]
    result = build_charging_analytics(records)
    january = result["monthly"]["2026-01"]
    assert january["sessions"] == 2
    assert january["energy_kwh"] == 30.0
    assert january["known_cost"] == 6.5
    assert january["average_cost_per_kwh"] == 0.2167
    assert result["yearly"]["2026"]["sessions"] == 3
    assert result["yearly"]["2026"]["energy_kwh"] == 60.0
    assert result["session_count"] == 3


def test_partial_cost_is_reported_without_claiming_full_pricing():
    result = build_charging_analytics([
        _session(
            "2026-03-10T08:00:00+00:00",
            known_cost=1.25,
            priced_energy_kwh=5.0,
            cost_status="partial",
        )
    ])
    item = result["monthly"]["2026-03"]
    assert item["known_cost"] == 1.25
    assert item["average_cost_per_kwh"] == 0.25
    assert item["cost_complete_sessions"] == 0


def test_invalid_or_in_progress_sessions_are_excluded():
    result = build_charging_analytics([
        _session("not-a-date"),
        _session("2026-03-10T08:00:00+00:00", status="charging"),
        {"status": "completed", "started_at": "2026-03-11T08:00:00+00:00"},
    ])
    # Completed sessions remain countable when individual metrics are missing.
    assert result["session_count"] == 1
    assert result["monthly"]["2026-03"]["sessions"] == 1
    assert result["monthly"]["2026-03"]["energy_kwh"] == 0.0
    assert result["monthly"]["2026-03"]["average_cost_per_kwh"] is None


def test_session_comparison_is_newest_first_and_bounded():
    first = datetime(2026, 1, 1, 8, tzinfo=timezone.utc)
    records = [
        _session((first + timedelta(days=day)).isoformat())
        for day in range(60)
    ]
    result = build_charging_analytics(records)
    assert len(result["session_comparisons"]) == 50
    assert result["session_comparisons"][0]["started_at"] == (first + timedelta(days=59)).isoformat()
