"""Regression tests for retaining the last valid parked battery-drain estimate."""

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator


def _coordinator():
    coordinator = object.__new__(EVChargeCoordinator)
    coordinator.data = {}
    return coordinator


def test_last_valid_estimate_remains_available_while_new_window_collects():
    coordinator = _coordinator()
    valid = {
        "status": "available",
        "soc_percent_per_day": 1.2,
        "energy_kwh_per_day": 0.98,
        "average_power_w": 40.8,
        "window_hours": 24.0,
        "sample_count": 8,
        "end_at": "2026-12-26T08:00:00+00:00",
        "windows": {"24h": {"status": "available"}, "7d": {"status": "collecting"}},
    }
    coordinator._publish_vampire_drain_result(valid)

    coordinator._publish_vampire_drain_result({
        "status": "collecting",
        "sample_count": 0,
        "windows": {"24h": {"status": "collecting"}, "7d": {"status": "collecting"}},
    })

    result = coordinator.data["vampire_drain"]
    assert result["status"] == "available"
    assert result["observation_status"] == "collecting"
    assert result["soc_percent_per_day"] == 1.2
    assert result["energy_kwh_per_day"] == 0.98
    assert result["last_valid_at"] == "2026-12-26T08:00:00+00:00"


def test_new_valid_estimate_replaces_the_retained_snapshot():
    coordinator = _coordinator()
    coordinator._publish_vampire_drain_result({
        "status": "available",
        "soc_percent_per_day": 1.2,
        "energy_kwh_per_day": 0.98,
        "end_at": "2026-12-26T08:00:00+00:00",
    })

    coordinator._publish_vampire_drain_result({
        "status": "no_detectable_drain",
        "soc_percent_per_day": 0.0,
        "energy_kwh_per_day": 0.0,
        "end_at": "2026-12-27T08:00:00+00:00",
    })

    assert coordinator.data["vampire_drain"]["status"] == "no_detectable_drain"
    assert coordinator.data["vampire_drain"]["soc_percent_per_day"] == 0.0
    assert coordinator.data["vampire_drain_last_valid"]["end_at"] == "2026-12-27T08:00:00+00:00"



def test_removing_required_sources_clears_retained_estimate_and_observation_window():
    coordinator = _coordinator()
    coordinator.data["vampire_drain_samples"] = [
        {"at": "2026-12-27T07:00:00+00:00", "soc_pct": 90.0},
        {"at": "2026-12-27T08:00:00+00:00", "soc_pct": 89.9},
    ]
    coordinator._publish_vampire_drain_result({
        "status": "available",
        "soc_percent_per_day": 1.2,
        "energy_kwh_per_day": 0.98,
        "end_at": "2026-12-27T08:00:00+00:00",
    })

    coordinator._publish_vampire_drain_result({"status": "not_configured"})

    assert "vampire_drain_last_valid" not in coordinator.data
    assert coordinator.data["vampire_drain_samples"] == []
    assert coordinator.data["vampire_drain"]["status"] == "not_configured"


def test_last_valid_timestamp_uses_latest_soc_sample_time():
    coordinator = _coordinator()
    coordinator.data["vampire_drain_samples"] = [
        {"at": "2026-12-27T07:55:00+00:00", "soc_pct": 90.1},
        {"at": "2026-12-27T08:00:00+00:00", "soc_pct": 90.0},
    ]

    coordinator._publish_vampire_drain_result({
        "status": "available",
        "soc_percent_per_day": 1.2,
        "energy_kwh_per_day": 0.98,
    })

    assert coordinator.data["vampire_drain_last_valid"]["last_valid_at"] == "2026-12-27T08:00:00+00:00"
