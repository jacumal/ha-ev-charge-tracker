from datetime import datetime, timedelta, timezone

from custom_components.ev_charge_tracker.battery_health import (
    estimate_battery_health,
    session_capacity_sample,
)


def _record(energy=20, start=20, end=45, hours=4):
    started = datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc)
    ended = started + timedelta(hours=hours)
    return {
        "status": "completed",
        "energy_valid": True,
        "energy_kwh": energy,
        "soc_start": start,
        "soc_end": end,
        "started_at": started.isoformat(),
        "ended_at": ended.isoformat(),
    }


def test_capacity_sample_converts_grid_energy_with_efficiency():
    assert session_capacity_sample(_record()) == 72.0


def test_rejects_small_soc_delta_and_invalid_energy():
    assert session_capacity_sample(_record(start=40, end=45)) is None
    assert session_capacity_sample(_record(energy=0)) is None


def test_requires_three_valid_sessions_for_soh():
    result = estimate_battery_health([_record(), _record(), _record()], 81.9)
    assert result["samples"] == 3
    assert result["soh"] == 87.9
    assert result["confidence"] == "low"


def test_rejects_unfinished_session():
    record = _record()
    record["status"] = "active"
    assert session_capacity_sample(record) is None


def test_insufficient_data_does_not_publish_soh():
    result = estimate_battery_health([_record(), _record()], 81.9)
    assert result["soh"] is None
    assert result["confidence"] == "insufficient"


def test_rejects_soc_outside_physical_range():
    assert session_capacity_sample(_record(start=105, end=130)) is None


def test_capacity_is_available_without_nominal_reference_but_soh_is_not():
    result = estimate_battery_health([_record(), _record(), _record()], None)
    assert result["capacity_kwh"] == 72.0
    assert result["soh"] is None
    assert result["degradation_kwh"] is None
    assert result["samples"] == 3



def test_rejects_invalid_efficiency_values():
    record = _record()
    assert session_capacity_sample(record, efficiency="not-a-number") is None
    assert session_capacity_sample(record, efficiency=1.5) is None



def test_accepts_legacy_completed_session_without_energy_valid_flag():
    record = _record(energy=54.06, start=33.6, end=92.2, hours=12.25)
    record.pop("energy_valid")
    result = estimate_battery_health([record], 81.9)
    assert result["samples"] == 1
    assert result["confidence"] == "insufficient"
    assert result["total_sessions"] == 1
    assert result["rejected_sessions"] == {}


def test_explicit_invalid_energy_flag_is_still_rejected():
    record = _record(energy=54.06, start=33.6, end=92.2, hours=12.25)
    record["energy_valid"] = False
    result = estimate_battery_health([record], 81.9)
    assert result["samples"] == 0
    assert result["rejected_sessions"] == {"energia_no_validada": 1}


def test_battery_health_reports_missing_final_soc_reason():
    record = _record()
    record["soc_end"] = None
    result = estimate_battery_health([record], 81.9)
    assert result["samples"] == 0
    assert result["rejected_sessions"] == {"soc_final_ausente": 1}


def test_battery_health_accepts_naive_iso_timestamps_as_utc():
    record = _record(energy=54.06, start=33.6, end=92.2, hours=12.25)
    record["started_at"] = record["started_at"].replace("+00:00", "")
    record["ended_at"] = record["ended_at"].replace("+00:00", "")
    result = estimate_battery_health([record], 81.9)
    assert result["samples"] == 1


def test_capacity_above_reference_is_explicitly_flagged():
    records = [_record(energy=54.06, start=33.6, end=92.2, hours=12.25) for _ in range(3)]
    result = estimate_battery_health(records, 81.9, 0.9)
    assert result["samples"] == 3
    assert result["capacity_kwh"] == 83.03
    assert result["soh"] == 100.0
    assert result["capacity_above_reference"] is True
