from custom_components.ev_charge_tracker.energy_efficiency import calculate_session_efficiency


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
