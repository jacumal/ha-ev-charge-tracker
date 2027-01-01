from custom_components.ev_charge_tracker.energy_efficiency import (
    calculate_categorized_session_efficiency,
    calculate_session_efficiency,
)


def _record(**overrides):
    record = {
        "status": "completed",
        "energy_valid": True,
        "energy_kwh": 20.0,
        "soc_start": 40.0,
        "soc_end": 60.0,
    }
    record.update(overrides)
    return record


def test_efficiency_uses_soc_delta_and_reference_capacity_without_fixed_factor():
    result = calculate_session_efficiency(_record(), 80.0)
    assert result["status"] == "available"
    assert result["ac_energy_kwh"] == 20.0
    assert result["dc_energy_kwh"] == 16.0
    assert result["losses_kwh"] == 4.0
    assert result["efficiency_pct"] == 80.0
    assert result["estimated"] is True
    assert result["method"] == "soc_capacity_estimate"


def test_direct_dc_sensor_takes_priority_over_soc_capacity_estimate():
    result = calculate_session_efficiency(_record(dc_energy_kwh=17.5, dc_energy_valid=True), 120.0)
    assert result["status"] == "available"
    assert result["dc_energy_kwh"] == 17.5
    assert result["losses_kwh"] == 2.5
    assert result["efficiency_pct"] == 87.5
    assert result["estimated"] is False
    assert result["method"] == "direct_dc_sensor"


def test_efficiency_is_in_progress_without_publishing_final_soc():
    result = calculate_session_efficiency({
        "status": "charging", "energy_valid": True, "energy_kwh": 10,
        "soc_start": 30, "soc_last": 40, "soc_end": None,
    }, 70)
    assert result["status"] == "in_progress"
    assert result["dc_energy_kwh"] == 7.0


def test_efficiency_rejects_stale_ac_energy_even_when_last_total_is_present():
    result = calculate_session_efficiency(_record(energy_efficiency_ac_valid=False), 80)
    assert result["status"] == "missing_ac_energy"
    assert result["efficiency_pct"] is None


def test_efficiency_requires_measured_ac_energy_and_reference_capacity():
    assert calculate_session_efficiency(_record(energy_valid=False), 80)["status"] == "missing_ac_energy"
    assert calculate_session_efficiency(_record(), None)["status"] == "capacity_not_configured"


def test_efficiency_withholds_low_resolution_soc_change():
    result = calculate_session_efficiency(_record(soc_end=40.2), 80)
    assert result["status"] == "below_resolution"
    assert result["efficiency_pct"] is None


def test_efficiency_rejects_dc_estimate_above_ac_energy():
    result = calculate_session_efficiency(_record(energy_kwh=10), 80)
    assert result["status"] == "inconsistent_energy"
    assert result["efficiency_pct"] is None
    assert result["losses_kwh"] is None


def test_efficiency_rejects_invalid_soc_values():
    assert calculate_session_efficiency(_record(soc_start=105), 80)["status"] == "missing_soc"
    assert calculate_session_efficiency(_record(soc_end=20), 80)["status"] == "below_resolution"


from custom_components.ev_charge_tracker.energy_efficiency import (
    calculate_categorized_session_efficiency,
)


def _categorized_record(**overrides):
    record = {
        "status": "completed",
        "location_type": "domestic",
        "charging_type": "ac",
        "energy_measurement_point": "domestic_ac_meter",
        "energy_measurement_point_verified": True,
        "energy_valid": True,
        "energy_kwh": 20.0,
        "soc_start": 40.0,
        "soc_end": 60.0,
    }
    record.update(overrides)
    return record


def test_categorized_domestic_ac_uses_v2c_energy_and_soc_estimate():
    result = calculate_categorized_session_efficiency(_categorized_record(), 80)
    assert result["status"] == "available"
    assert result["category"] == "domestic_ac"
    assert result["input_energy_kwh"] == 20
    assert result["battery_energy_kwh"] == 16
    assert result["losses_kwh"] == 4
    assert result["efficiency_pct"] == 80
    assert result["estimated"] is True


def test_categorized_public_ac_requires_public_ac_meter_boundary_and_complete_quality():
    record = _categorized_record(
        location_type="public",
        charging_type="ac",
        energy_measurement_point="public_ac_output",
        energy_input_kwh=30,
        energy_input_valid=True,
        energy_input_method="public_charger_session_counter",
        measurement_quality="validated",
        soc_start=20,
        soc_end=50,
    )
    result = calculate_categorized_session_efficiency(record, 80)
    assert result["status"] == "available"
    assert result["category"] == "public_ac"
    assert result["input_energy_kwh"] == 30
    assert result["battery_energy_kwh"] == 24


def test_categorized_public_dc_is_separate_and_requires_dc_output_boundary():
    record = _categorized_record(
        location_type="public",
        charging_type="dc",
        energy_measurement_point="public_dc_output",
        energy_input_kwh=30,
        energy_input_valid=True,
        energy_input_method="public_charger_cumulative_counter",
        measurement_quality="validated",
        soc_start=20,
        soc_end=50,
    )
    result = calculate_categorized_session_efficiency(record, 80)
    assert result["status"] == "available"
    assert result["category"] == "public_dc"
    assert result["efficiency_pct"] == 80


def test_categorized_efficiency_withholds_unknown_category_or_measurement_boundary():
    unknown = calculate_categorized_session_efficiency(
        _categorized_record(charging_type="unknown"), 80
    )
    assert unknown["status"] == "unknown_category"
    wrong_boundary = calculate_categorized_session_efficiency(
        _categorized_record(energy_measurement_point="vehicle_reported_power"), 80
    )
    assert wrong_boundary["status"] == "unknown_measurement_point"
    assert wrong_boundary["efficiency_pct"] is None


def test_categorized_efficiency_requires_verified_physical_measurement_boundary():
    record = _categorized_record(energy_measurement_point_verified=False)
    result = calculate_categorized_session_efficiency(record, 80)
    assert result["status"] == "unverified_measurement_point"
    assert result["efficiency_pct"] is None
    assert result["input_energy_kwh"] is None


def test_categorized_public_efficiency_withholds_partial_telemetry():
    record = _categorized_record(
        location_type="public",
        charging_type="dc",
        energy_measurement_point="public_dc_output",
        energy_input_kwh=20,
        energy_input_valid=True,
        measurement_quality="partial",
    )
    result = calculate_categorized_session_efficiency(record, 80)
    assert result["status"] == "incomplete_measurement"
    assert result["efficiency_pct"] is None


def test_categorized_efficiency_rejects_energy_inconsistency_and_missing_soc():
    inconsistent = calculate_categorized_session_efficiency(
        _categorized_record(energy_kwh=10), 80
    )
    assert inconsistent["status"] == "inconsistent_energy"
    assert inconsistent["efficiency_pct"] is None
    missing_soc = calculate_categorized_session_efficiency(
        _categorized_record(soc_end=None), 80
    )
    assert missing_soc["status"] == "missing_soc"


def test_categorized_domestic_efficiency_withholds_unverified_v2c_meter_boundary():
    record = _categorized_record(
        energy_measurement_point="unverified_configured_energy_entity",
        energy_valid=True,
        energy_kwh=20,
    )
    result = calculate_categorized_session_efficiency(record, 80)
    assert result["status"] == "unknown_measurement_point"
    assert result["category"] == "domestic_ac"
    assert result["efficiency_pct"] is None
    assert result["input_energy_kwh"] is None


def test_categorized_efficiency_requires_a_valid_positive_input_counter():
    missing = calculate_categorized_session_efficiency(
        _categorized_record(energy_valid=False), 80
    )
    zero = calculate_categorized_session_efficiency(
        _categorized_record(energy_kwh=0), 80
    )
    assert missing["status"] == "missing_input_energy"
    assert zero["status"] == "missing_input_energy"
    assert missing["efficiency_pct"] is None
    assert zero["efficiency_pct"] is None


def test_categorized_efficiency_does_not_clamp_physically_inconsistent_result():
    result = calculate_categorized_session_efficiency(
        _categorized_record(energy_kwh=10), 80
    )
    assert result["status"] == "inconsistent_energy"
    assert result["battery_energy_kwh"] == 16
    assert result["efficiency_pct"] is None
    assert result["losses_kwh"] is None


def test_categorized_efficiency_keeps_partial_session_distinct_from_completed():
    result = calculate_categorized_session_efficiency(
        _categorized_record(status="charging", soc_end=None, soc_last=50), 80
    )
    assert result["status"] == "in_progress"
    assert result["efficiency_pct"] == 40


def test_categorized_domestic_ac_uses_explicit_confirmed_wallbox_input_fields():
    result = calculate_categorized_session_efficiency(
        _categorized_record(
            energy_input_kwh=20.0,
            energy_input_valid=True,
            energy_input_method="v2c_cumulative_counter",
        ),
        80,
    )
    assert result["status"] == "available"
    assert result["measurement_point"] == "domestic_ac_meter"
    assert result["input_energy_kwh"] == 20.0
    assert result["input_energy_method"] == "v2c_cumulative_counter"
    assert result["efficiency_pct"] == 80.0


def test_categorized_domestic_ac_does_not_use_stored_input_when_counter_is_stale():
    result = calculate_categorized_session_efficiency(
        _categorized_record(
            energy_input_kwh=20.0,
            energy_input_valid=False,
            energy_valid=True,
        ),
        80,
    )
    assert result["status"] == "missing_input_energy"
    assert result["efficiency_pct"] is None


def test_categorized_efficiency_falls_back_when_preferred_energy_field_is_null():
    record = {
        "location_type": "domestic",
        "charging_type": "ac",
        "energy_measurement_point": "domestic_ac_meter",
        "energy_measurement_point_verified": True,
        "energy_input_kwh": None,
        "energy_input_valid": True,
        "energy_kwh": 20.0,
        "energy_valid": True,
        "status": "completed",
        "soc_start": 40.0,
        "soc_end": 60.0,
    }
    result = calculate_categorized_session_efficiency(record, 80.0)
    assert result["status"] == "available"
    assert result["input_energy_kwh"] == 20.0
    assert result["battery_energy_kwh"] == 16.0
    assert result["efficiency_pct"] == 80.0


def test_in_progress_efficiency_preserves_zero_soc_instead_of_using_maximum():
    record = {
        "location_type": "domestic",
        "charging_type": "ac",
        "energy_measurement_point": "domestic_ac_meter",
        "energy_measurement_point_verified": True,
        "energy_input_kwh": 10.0,
        "energy_input_valid": True,
        "status": "charging",
        "soc_start": 0.0,
        "soc_last": 0.0,
        "soc_max": 50.0,
    }
    result = calculate_categorized_session_efficiency(record, 80.0)
    assert result["status"] == "below_resolution"
    assert result["efficiency_pct"] is None


def test_public_efficiency_never_uses_vehicle_ota_energy_as_charger_input():
    record = _categorized_record(
        location_type="public",
        charging_type="ac",
        energy_measurement_point="public_ac_output",
        public_energy_kwh=30.0,
        public_energy_valid=True,
        energy_valid=True,
        measurement_quality="complete",
        soc_start=20,
        soc_end=50,
    )
    result = calculate_categorized_session_efficiency(record, 80)
    assert result["status"] == "missing_input_energy"
    assert result["input_energy_kwh"] is None
    assert result["efficiency_pct"] is None


def test_public_efficiency_requires_validated_charger_meter_quality():
    record = _categorized_record(
        location_type="public",
        charging_type="dc",
        energy_measurement_point="public_dc_output",
        energy_input_kwh=30.0,
        energy_input_valid=True,
        public_energy_kwh=30.0,
        public_energy_valid=True,
        measurement_quality="complete",
    )
    result = calculate_categorized_session_efficiency(record, 80)
    assert result["status"] == "incomplete_measurement"
    assert result["efficiency_pct"] is None


def test_public_ticket_supplies_independent_charger_energy_and_preserves_ota():
    import pytest
    record = _record(location_type="public", charging_type="dc",
        started_at="2026-12-29T18:32:00Z", ended_at="2026-12-29T19:00:00Z",
        soc_start=73, soc_end=90, energy_valid=False, energy_kwh=0,
        public_receipt_energy_kwh=15, public_estimate_capacity_kwh=81.9)
    result = calculate_categorized_session_efficiency(record, 100)
    assert result["status"] == "available"
    assert result["category"] == "public_dc"
    assert result["input_energy_kwh"] == 15
    assert result["battery_energy_kwh"] == pytest.approx(13.923)
    assert result["efficiency_pct"] == pytest.approx(92.82)
    assert result["input_energy_method"] == "manual_public_charger_receipt"
    assert result["measurement_quality"] == "user_reported"
    assert result["estimated"] is True
    assert record["energy_valid"] is False
    assert record["energy_kwh"] == 0
    assert "energy_input_kwh" not in record
    assert "energy_measurement_point_verified" not in record
    # Validated automatic counter takes precedence; receipt stays independent.
    record.update(energy_input_kwh=16, energy_input_valid=True,
        energy_measurement_point="public_dc_output", energy_measurement_point_verified=True,
        energy_input_method="public_charger_session_counter", measurement_quality="validated")
    auto = calculate_categorized_session_efficiency(record, 81.9)
    assert auto["input_energy_kwh"] == 16
    assert auto["input_energy_method"] == "public_charger_session_counter"
    assert auto["measurement_quality"] == "validated"
    # Missing SOC or inconsistent receipt never yields a false efficiency.
    record.update(energy_input_valid=False, soc_end=None)
    assert calculate_categorized_session_efficiency(record,81.9)["status"] == "missing_soc"
    record.update(soc_end=90,public_receipt_energy_kwh=5)
    assert calculate_categorized_session_efficiency(record,81.9)["status"] == "inconsistent_energy"
    record.update(public_receipt_energy_kwh=None)
    assert calculate_categorized_session_efficiency(record,81.9)["efficiency_pct"] is None


def test_domestic_dc_requires_its_own_verified_meter_boundary():
    home_dc = _categorized_record(location_type="domestic", charging_type="dc",
                                  energy_measurement_point="domestic_dc_output",
                                  energy_input_kwh=20, energy_input_valid=True, measurement_quality="validated")
    result = calculate_categorized_session_efficiency(home_dc, 80)
    assert result["category"] == "domestic_dc"
    assert result["status"] == "available"
    home_dc["energy_measurement_point"] = "domestic_ac_meter"
    result = calculate_categorized_session_efficiency(home_dc, 80)
    assert result["status"] == "unknown_measurement_point"
    assert result["efficiency_pct"] is None

def test_category_uses_independent_configured_dc_counter_and_rejects_partial():
    record = _categorized_record(dc_energy_valid=True, dc_energy_complete=True,
                                 dc_energy_source_entity="sensor.net_battery", dc_energy_kwh=17.5)
    result = calculate_categorized_session_efficiency(record, 80)
    assert result["efficiency_pct"] == 87.5
    assert result["efficiency_basis"] == "measured"
    assert result["estimated"] is False
    record["dc_energy_complete"] = False
    result = calculate_categorized_session_efficiency(record, 80)
    assert result["efficiency_pct"] == 80
    assert result["efficiency_basis"] == "estimated"
    assert result["soc_sensitivity_efficiency_pct"] == [76.0, 84.0]


def test_battery_energy_derived_from_soc_cannot_masquerade_as_independent():
    result = calculate_categorized_session_efficiency(_categorized_record(
        battery_energy_valid=True, battery_energy_kwh=18,
        battery_energy_method="soc_capacity_estimate"), 80)
    assert result["estimated"] is True
    assert result["battery_energy_kwh"] == 16

def test_partial_domestic_meter_never_produces_efficiency():
    record = _categorized_record(energy_meter_complete=False)
    assert calculate_categorized_session_efficiency(record, 80)["status"] == "incomplete_measurement"
    assert calculate_session_efficiency(record, 80)["efficiency_pct"] is None
