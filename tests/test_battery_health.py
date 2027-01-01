from datetime import datetime, timedelta, timezone

from custom_components.ev_charge_tracker.battery_health import (
    estimate_battery_health,
    session_capacity_sample,
    session_capacity_sample_diagnostic,
)


def _record(energy=20, start=20, end=45, hours=4, day=0):
    started = datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc) + timedelta(days=day)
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
    result = estimate_battery_health([_record(day=i) for i in range(3)], 81.9)
    assert result["samples"] == 3
    assert result["soh"] == 87.9
    assert result["confidence"] == "low"


def test_rejects_unfinished_session():
    record = _record()
    record["status"] = "active"
    assert session_capacity_sample(record) is None


def test_insufficient_data_does_not_publish_soh():
    result = estimate_battery_health([_record(day=i) for i in range(2)], 81.9)
    assert result["soh"] is None
    assert result["confidence"] == "insufficient"


def test_rejects_soc_outside_physical_range():
    assert session_capacity_sample(_record(start=105, end=130)) is None


def test_capacity_is_available_without_nominal_reference_but_soh_is_not():
    result = estimate_battery_health([_record(day=i) for i in range(3)], None)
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
    records = [_record(energy=54.06, start=33.6, end=92.2, hours=12.25, day=i) for i in range(3)]
    result = estimate_battery_health(records, 81.9, 0.9)
    assert result["samples"] == 3
    assert result["capacity_kwh"] == 83.03
    assert result["soh"] == 100.0
    assert result["capacity_above_reference"] is True

def _domestic(day=0, **changes):
    return {**_record(energy=34.53, start=52, end=90, hours=18, day=day),
            "location_type": "domestic", "charging_type": "ac",
            "energy_measurement_point": "domestic_ac_meter",
            "energy_measurement_point_verified": True,
            "energy_input_valid": True, "soc_start_quality": "confirmed",
            "soc_end_quality": "confirmed", **changes}


def test_real_session_sensitivity_is_not_a_measured_soh():
    records = [_domestic(day=i*4) for i in range(12)]
    result = estimate_battery_health(records, 81.9, 0.8)
    assert result["soh"] == 88.8
    assert result["method"] == "charger_assumption"
    assert result["confidence"] == "low"
    assert result["nominal_within_range"] is True
    assert result["soh_range_pct"][0] < result["soh"] < result["soh_range_pct"][1]
    assert result["uncertainty_method"] == "sensitivity_not_confidence_interval"


def test_public_partial_and_unverified_charger_samples_never_train_health():
    records = [
        _domestic(location_type="public", charging_type="dc", energy_kwh=17.29,
                  energy_source="vehicle_ota_power_integration"),
        _domestic(day=1, energy_measurement_point_verified=False),
        _domestic(day=2, soc_start_quality="early_observation"),
    ]
    result = estimate_battery_health(records, 81.9)
    assert result["samples"] == 0
    assert result["confidence"] == "insufficient"
    assert result["rejected_sessions"] == {"energia_bateria_independiente_ausente": 1,
                                           "punto_medida_no_verificado": 1,
                                           "soc_no_confirmado": 1}


def test_independent_battery_measurement_prioritized_and_not_mixed():
    direct = [_domestic(day=i*4, dc_energy_valid=True, dc_energy_complete=True,
                        dc_energy_source_entity="sensor.net_battery",
                        energy_source_entity="sensor.wallbox", dc_energy_kwh=31.12)
              for i in range(12)]
    assumed = [_domestic(day=100+i) for i in range(12)]
    result = estimate_battery_health(direct+assumed, 81.9, 0.8)
    assert result["method"] == "direct_battery_energy"
    assert result["samples"] == 12
    assert result["capacity_kwh"] == 81.89
    assert result["confidence"] == "good"
    assert result["efficiency_assumption"] is None
    assert estimate_battery_health(direct+assumed, 81.9, 0.95)["soh"] == result["soh"]


def test_disperse_duplicate_and_too_recent_samples_do_not_create_high_confidence():
    duplicate = _domestic()
    assert estimate_battery_health([duplicate]*12, 81.9)["samples"] == 1
    direct = [_domestic(day=i*4, battery_energy_valid=True, battery_energy_kwh=20+i*2)
              for i in range(12)]
    assert estimate_battery_health(direct, 81.9)["confidence"] == "low"
    recent = [_domestic(day=i/12, battery_energy_valid=True, battery_energy_kwh=30)
              for i in range(12)]
    assert estimate_battery_health(recent, 81.9)["confidence"] == "low"


def test_bms_takes_precedence_without_session_count_or_efficiency_assumption():
    result = estimate_battery_health([], 81.9, 0.8,
                                    bms_observation={"soh": 97, "at": "2026-12-30T00:00:00+00:00"})
    assert result["soh"] == 97
    assert result["capacity_kwh"] == 79.44
    assert result["confidence"] == "bms_reported"
    assert estimate_battery_health([], 81.9, bms_observation={"soh": 101})["soh"] is None


def test_incomplete_dc_meter_or_derived_battery_energy_not_independent():
    for changes in ({"dc_energy_valid": True, "dc_energy_complete": False,
                     "dc_energy_source_entity": "sensor.battery", "dc_energy_kwh": 31},
                    {"battery_energy_valid": True, "battery_energy_method": "soc_capacity_estimate",
                     "battery_energy_kwh": 31}):
        result = estimate_battery_health([_domestic(day=i, **changes) for i in range(3)], 81.9)
        assert result["method"] == "charger_assumption"

def test_partial_domestic_meter_is_not_a_valid_capacity_sample():
    assert session_capacity_sample_diagnostic(_domestic(energy_meter_complete=False))[1] == "energia_no_validada"
