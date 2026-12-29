"""End-to-end public charging lifecycle tests for the coordinator."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.const import (
    CONF_CHARGING_ENTITY,
    CONF_PLUGGED_ENTITY,
    CONF_PUBLIC_CHARGING_ENTITY,
    CONF_PUBLIC_POWER_ENTITY,
    CONF_PUBLIC_VOLTAGE_ENTITY,
    CONF_PUBLIC_CURRENT_ENTITY,
    CONF_PUBLIC_AC_CABLE_ENTITY,
    CONF_PUBLIC_DC_CABLE_ENTITY,
    CONF_PUBLIC_SOC_ENTITY,
    CONF_SOC_ENTITY,
    CONF_PUBLIC_ENERGY_ENTITY,
    CONF_PUBLIC_ENERGY_MODE,
    CONF_BATTERY_REFERENCE_CAPACITY_KWH,
    CONF_PUBLIC_RANGE_ENTITY,
    CONF_PUBLIC_RANGE_CLTC_ENTITY,
)


def _state(value, now, unit=None):
    attributes = {}
    if unit:
        attributes["unit_of_measurement"] = unit
    return SimpleNamespace(
        state=str(value),
        attributes=attributes,
        last_reported=now,
        last_updated=now,
    )


def _coordinator(monkeypatch, now):
    import custom_components.ev_charge_tracker.coordinator as module

    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now[0])
    coordinator = object.__new__(EVChargeCoordinator)
    coordinator.config = {
        CONF_CHARGING_ENTITY: "binary_sensor.v2c_charging",
        CONF_PLUGGED_ENTITY: "binary_sensor.v2c_cable",
        CONF_PUBLIC_CHARGING_ENTITY: "binary_sensor.car_charging",
        CONF_PUBLIC_POWER_ENTITY: "sensor.car_power",
        CONF_PUBLIC_VOLTAGE_ENTITY: "sensor.car_voltage",
        CONF_PUBLIC_CURRENT_ENTITY: "sensor.car_current",
        CONF_PUBLIC_AC_CABLE_ENTITY: "sensor.car_ac_cable",
        CONF_PUBLIC_DC_CABLE_ENTITY: "sensor.car_dc_cable",
        CONF_PUBLIC_SOC_ENTITY: "sensor.car_soc",
        CONF_SOC_ENTITY: "sensor.car_soc",
        CONF_PUBLIC_RANGE_ENTITY: "sensor.car_range",
        CONF_PUBLIC_RANGE_CLTC_ENTITY: "sensor.car_cltc",
    }
    states = {
        "binary_sensor.v2c_charging": _state("off", now[0]),
        "binary_sensor.v2c_cable": _state("off", now[0]),
        "binary_sensor.car_charging": _state("on", now[0]),
        "sensor.car_power": _state("0", now[0], "kW"),
        "sensor.car_voltage": _state("400", now[0], "V"),
        "sensor.car_current": _state("20", now[0], "A"),
        "sensor.car_ac_cable": _state("Conectado", now[0]),
        "sensor.car_dc_cable": _state("Desconectado", now[0]),
        "sensor.car_soc": _state("40", now[0], "%"),
        "sensor.car_range": _state("250", now[0], "km"),
        "sensor.car_cltc": _state("400", now[0], "km"),
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    coordinator._test_states = states
    coordinator.data = {
        "status": "idle",
        "session": None,
        "latest": None,
        "history": [],
        "diagnostic": "Esperando una nueva carga",
    }
    coordinator._currency_code = lambda: "EUR"
    return coordinator


def test_public_ac_session_integrates_ota_samples_and_commits_history(monkeypatch):
    now = [datetime(2026, 12, 24, 8, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)

    # The explicit vehicle + domestic charger OFF signature starts a public AC session.
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]
    assert session["location_type"] == "public"
    assert session["charging_type"] == "ac"
    assert session["soc_start"] == 40
    assert coordinator.data["status"] == "charging"

    # OTA power arrives in watts and is normalized to kW.
    now[0] += timedelta(minutes=5)
    power_state = _state("7200", now[0], "W")
    coordinator._test_states["sensor.car_power"] = power_state
    assert coordinator._handle_public_state_change("sensor.car_power", power_state)

    # Same numeric value, new report timestamp: the trapezoid is still integrated.
    now[0] += timedelta(minutes=5)
    repeated_state = _state("7200", now[0], "W")
    coordinator._test_states["sensor.car_power"] = repeated_state
    assert coordinator._handle_public_state_change("sensor.car_power", repeated_state)
    assert session["public_energy_kwh"] == pytest.approx(0.6)
    assert session["energy_kwh"] == pytest.approx(0.6)
    assert session["energy_valid"] is True
    assert session["public_covered_seconds"] == 300

    # A complete, fresh OFF snapshot arms the 30-second stop confirmation.
    now[0] += timedelta(minutes=5)
    for entity_id, value in (
        ("binary_sensor.car_charging", "off"),
        ("sensor.car_ac_cable", "Desconectado"),
        ("sensor.car_dc_cable", "Desconectado"),
    ):
        coordinator._test_states[entity_id] = _state(value, now[0])
    assert coordinator._handle_public_state_change(
        "sensor.car_ac_cable",
        coordinator._test_states["sensor.car_ac_cable"],
    )
    assert coordinator.data["session"] is not None
    assert "public_stop_candidate_at" in coordinator.data["session"]

    now[0] += timedelta(seconds=31)
    # Refresh the OFF snapshot; stale OTA states must not finalize the session.
    for entity_id in (
        "binary_sensor.car_charging",
        "sensor.car_ac_cable",
        "sensor.car_dc_cable",
    ):
        old = coordinator._test_states[entity_id]
        coordinator._test_states[entity_id] = _state(old.state, now[0])
    assert coordinator._check_public_stop_timeout()

    assert coordinator.data["session"] is None
    assert coordinator.data["status"] == "idle"
    assert coordinator.data["latest"]["location_type"] == "public"
    assert coordinator.data["latest"]["charging_type"] == "ac"
    assert coordinator.data["latest"]["energy_kwh"] == pytest.approx(0.6)
    assert coordinator.data["latest"]["energy_measurement_status"] == "partial"
    assert coordinator.data["history"][0]["session_id"] == coordinator.data["latest"]["session_id"]


def test_public_stop_signature_exposes_pending_finalization_until_confirmed(monkeypatch):
    now = [datetime(2026, 12, 24, 8, 30, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]

    now[0] += timedelta(minutes=10)
    for entity_id, value in (
        ("binary_sensor.car_charging", "off"),
        ("sensor.car_ac_cable", "Desconectado"),
        ("sensor.car_dc_cable", "Desconectado"),
    ):
        coordinator._test_states[entity_id] = _state(value, now[0])

    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"] is session
    assert session["status"] == "pending_finalization"
    assert coordinator.data["status"] == "pending_finalization"

    # The 30-second stability window is still required before consolidation.
    now[0] += timedelta(seconds=29)
    for entity_id in (
        "binary_sensor.car_charging",
        "sensor.car_ac_cable",
        "sensor.car_dc_cable",
    ):
        old_state = coordinator._test_states[entity_id]
        coordinator._test_states[entity_id] = _state(old_state.state, now[0])
    assert not coordinator._check_public_stop_timeout()
    assert coordinator.data["session"] is session

    now[0] += timedelta(seconds=2)
    for entity_id in (
        "binary_sensor.car_charging",
        "sensor.car_ac_cable",
        "sensor.car_dc_cable",
    ):
        old_state = coordinator._test_states[entity_id]
        coordinator._test_states[entity_id] = _state(old_state.state, now[0])
    assert coordinator._check_public_stop_timeout()
    assert coordinator.data["session"] is None
    assert coordinator.data["status"] == "idle"


def test_public_dc_classification_does_not_depend_on_v2c_power(monkeypatch):
    now = [datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator._test_states["sensor.car_ac_cable"] = _state("Desconectado", now[0])
    coordinator._test_states["sensor.car_dc_cable"] = _state("Conectado", now[0])

    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"]["location_type"] == "public"
    assert coordinator.data["session"]["charging_type"] == "dc"
    assert coordinator.data["session"]["public_energy_kwh"] == 0.0


def test_public_session_does_not_require_v2c_charging_telemetry(monkeypatch):
    now = [datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    # A public session needs fresh vehicle telemetry and an explicitly
    # disconnected domestic cable; domestic charger charging telemetry is irrelevant.
    coordinator._test_states["binary_sensor.v2c_charging"] = _state("unavailable", now[0])

    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"]["location_type"] == "public"
    assert coordinator.data["status"] == "charging"


@pytest.mark.parametrize("dc_state, expected_type", [("off", "ac"), ("on", "dc")])
def test_real_public_charge_starts_with_stable_disconnected_domestic_cable(monkeypatch, dc_state, expected_type):
    now = [datetime(2026, 12, 28, 17, 51, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator._test_states["binary_sensor.v2c_cable"] = _state("off", now[0] - timedelta(hours=25))
    coordinator._test_states["binary_sensor.v2c_charging"] = _state("unavailable", now[0])
    coordinator._test_states["sensor.car_ac_cable"] = _state("on", now[0])
    coordinator._test_states["sensor.car_dc_cable"] = _state(dc_state, now[0])
    coordinator._test_states["sensor.car_power"] = _state("128.4" if dc_state == "on" else "9.6", now[0], "kW")

    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging", coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]
    assert session["location_type"] == "public"
    assert session["charging_type"] == expected_type
    assert session["public_vehicle_cable_connected"] is True
    assert session["public_live_power_kw"] == (128.4 if dc_state == "on" else 9.6)

    # Reproduce the rest of the real session: repeated OTA power, a physical
    # unplug, then a confirmed history record. The wallbox never reports again.
    power_kw = 128.4 if dc_state == "on" else 9.6
    power_state = coordinator._test_states["sensor.car_power"]
    assert coordinator._handle_public_state_change("sensor.car_power", power_state)
    now[0] += timedelta(minutes=5)
    power_state = _state(str(power_kw), now[0], "kW")
    coordinator._test_states["sensor.car_power"] = power_state
    assert coordinator._handle_public_state_change("sensor.car_power", power_state)
    assert session["energy_kwh"] == pytest.approx(power_kw / 12)
    assert session["energy_valid"] is True
    now[0] += timedelta(minutes=1)
    for entity_id in ("binary_sensor.car_charging", "sensor.car_ac_cable", "sensor.car_dc_cable"):
        coordinator._test_states[entity_id] = _state("off", now[0])
    coordinator._test_states["sensor.car_power"] = _state("0", now[0], "kW")
    coordinator._test_states["sensor.car_soc"] = _state("50", now[0], "%")
    assert coordinator._handle_public_state_change("binary_sensor.car_charging", coordinator._test_states["binary_sensor.car_charging"])
    assert session["public_vehicle_cable_connected"] is False
    assert coordinator.data["status"] == "pending_finalization"
    now[0] += timedelta(seconds=31)
    assert coordinator._check_public_stop_timeout()
    assert coordinator.data["session"] is None
    assert len(coordinator.data["history"]) == 1
    latest = coordinator.data["latest"]
    assert latest["location_type"] == "public"
    assert latest["charging_type"] == expected_type
    assert latest["soc_start"] == 40
    assert latest["soc_end"] == 50
    assert latest["energy_kwh"] == pytest.approx(power_kw / 12, abs=1e-4)
    assert latest["energy_valid"] is True


@pytest.mark.parametrize("domestic_state", ["on", "unknown", "unavailable", "invalid", None, "restored"])
def test_public_start_requires_explicit_non_restored_domestic_off(monkeypatch, domestic_state):
    now = [datetime(2026, 12, 28, 17, 51, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    if domestic_state is None:
        del coordinator._test_states["binary_sensor.v2c_cable"]
    elif domestic_state == "restored":
        restored = _state("off", now[0])
        restored.attributes["restored"] = True
        coordinator._test_states["binary_sensor.v2c_cable"] = restored
    else:
        coordinator._test_states["binary_sensor.v2c_cable"] = _state(domestic_state, now[0])
    assert not coordinator._handle_public_state_change(
        "binary_sensor.car_charging", coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"] is None


def test_domestic_soc_reader_and_session_capture_accept_zero_percent(monkeypatch):
    now = [datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator._test_states["sensor.car_soc"] = _state("0", now[0], "%")
    coordinator.data["session"] = {
        "started_at": (now[0] - timedelta(minutes=1)).isoformat(),
        "soc_start": 0,
        "soc_max": 0,
        "soc_last": None,
        "soc_last_at": None,
    }

    assert coordinator._read_soc(require_fresh=False) == 0
    assert coordinator._read_soc() == 0
    assert coordinator._capture_soc_observation() is True
    assert coordinator.data["session"]["soc_last"] == 0
    assert coordinator.data["session"]["soc_max"] == 0


def test_zero_public_soc_is_captured_as_session_start(monkeypatch):
    now = [datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator._test_states["sensor.car_soc"] = _state("0", now[0], "%")

    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"]["soc_start"] == 0
    assert coordinator.data["session"]["public_soc_start"] == 0


def test_public_soc_requires_percentage_unit_and_valid_range():
    from custom_components.ev_charge_tracker.coordinator import _soc_from_state

    now = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)
    assert _soc_from_state(_state("0", now, "%")) == 0
    assert _soc_from_state(_state("100", now, "%")) == 100
    assert _soc_from_state(_state("101", now, "%")) is None
    assert _soc_from_state(_state("-1", now, "%")) is None
    assert _soc_from_state(_state("40", now, "kWh")) is None
    assert _soc_from_state(_state("unknown", now, "%")) is None


def test_public_soc_zero_is_retained_during_session(monkeypatch):
    now = [datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    now[0] += timedelta(minutes=1)
    soc = _state("0", now[0], "%")
    coordinator._test_states["sensor.car_soc"] = soc
    assert coordinator._handle_public_state_change("sensor.car_soc", soc)
    assert coordinator.data["session"]["public_soc_last"] == 0


def test_stale_public_soc_is_not_captured_as_session_start(monkeypatch):
    now = [datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator._test_states["sensor.car_soc"] = _state(
        "40", now[0] - timedelta(minutes=11), "%"
    )

    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"]["soc_start"] is None
    assert coordinator.data["session"]["public_soc_start"] is None



def test_public_ota_gap_pause_and_resume_never_extrapolates(monkeypatch):
    now = [datetime(2026, 12, 24, 11, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]

    # First valid OTA sample establishes the baseline.
    power = _state("7200", now[0], "W")
    coordinator._test_states["sensor.car_power"] = power
    assert coordinator._handle_public_state_change("sensor.car_power", power)

    # A second report integrates five minutes at 7.2 kW (0.6 kWh).
    now[0] += timedelta(minutes=5)
    power = _state("7200", now[0], "W")
    coordinator._test_states["sensor.car_power"] = power
    assert coordinator._handle_public_state_change("sensor.car_power", power)
    assert session["public_energy_kwh"] == pytest.approx(0.6)

    # Time passing without an OTA report must not extrapolate energy.
    now[0] += timedelta(minutes=11)
    assert session["public_energy_kwh"] == pytest.approx(0.6)
    assert session["public_last_power_kw"] == pytest.approx(7.2)

    # The next sample is more than ten minutes after the previous one:
    # it marks a gap and becomes a new baseline, adding no energy.
    power = _state("7200", now[0], "W")
    coordinator._test_states["sensor.car_power"] = power
    assert coordinator._handle_public_state_change("sensor.car_power", power)
    assert session["public_energy_kwh"] == pytest.approx(0.6)
    assert len(session["public_measurement_gaps"]) == 1

    # A zero-power sample records a pause. Resumption starts a fresh interval.
    now[0] += timedelta(minutes=2)
    power = _state("0", now[0], "W")
    coordinator._test_states["sensor.car_power"] = power
    assert coordinator._handle_public_state_change("sensor.car_power", power)
    assert session["public_energy_kwh"] == pytest.approx(0.72)

    now[0] += timedelta(minutes=2)
    power = _state("7200", now[0], "W")
    coordinator._test_states["sensor.car_power"] = power
    assert coordinator._handle_public_state_change("sensor.car_power", power)
    assert session["public_energy_kwh"] == pytest.approx(0.84)

    now[0] += timedelta(minutes=5)
    power = _state("7200", now[0], "W")
    coordinator._test_states["sensor.car_power"] = power
    assert coordinator._handle_public_state_change("sensor.car_power", power)
    assert session["public_energy_kwh"] == pytest.approx(1.44)


def test_public_soc_observation_does_not_change_integrated_energy(monkeypatch):
    now = [datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]

    power = _state("6000", now[0], "W")
    coordinator._test_states["sensor.car_power"] = power
    coordinator._handle_public_state_change("sensor.car_power", power)
    now[0] += timedelta(minutes=5)
    power = _state("6000", now[0], "W")
    coordinator._test_states["sensor.car_power"] = power
    coordinator._handle_public_state_change("sensor.car_power", power)
    energy_before_soc = session["public_energy_kwh"]

    now[0] += timedelta(minutes=1)
    soc = _state("45", now[0], "%")
    coordinator._test_states["sensor.car_soc"] = soc
    assert coordinator._handle_public_state_change("sensor.car_soc", soc)
    assert session["public_soc_last"] == 45
    assert session["public_soc_last_at"] == now[0].isoformat()
    assert session["public_energy_kwh"] == energy_before_soc


def test_restored_public_session_does_not_duplicate_and_waits_for_fresh_stop(monkeypatch):
    now = [datetime(2026, 12, 24, 13, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    restored = {
        "started_at": (now[0] - timedelta(hours=1)).isoformat(),
        "ended_at": None,
        "status": "charging",
        "location_type": "public",
        "charging_type": "dc",
        "public_energy_kwh": 2.4,
        "public_covered_seconds": 1200,
        "public_last_power_kw": 50.0,
        "public_last_power_at": (now[0] - timedelta(minutes=1)).isoformat(),
        "public_measurement_gaps": [],
    }
    coordinator.data["session"] = restored
    coordinator.data["status"] = "charging"

    # A fresh OFF snapshot after restart only rearms the stop candidate.
    for entity_id, value in (
        ("binary_sensor.car_charging", "off"),
        ("sensor.car_ac_cable", "Desconectado"),
        ("sensor.car_dc_cable", "Desconectado"),
    ):
        coordinator._test_states[entity_id] = _state(value, now[0])
    assert not coordinator._check_public_stop_timeout()
    assert coordinator.data["session"] is restored
    assert restored["public_energy_kwh"] == pytest.approx(2.4)
    assert restored["charging_type"] == "dc"
    assert restored["public_stop_candidate_at"] == now[0].isoformat()

    # A later fresh OFF snapshot completes the 30-second confirmation.
    now[0] += timedelta(seconds=31)
    for entity_id in (
        "binary_sensor.car_charging",
        "sensor.car_ac_cable",
        "sensor.car_dc_cable",
    ):
        old = coordinator._test_states[entity_id]
        coordinator._test_states[entity_id] = _state(old.state, now[0])
    assert coordinator._check_public_stop_timeout()
    assert coordinator.data["session"] is None
    assert coordinator.data["latest"]["location_type"] == "public"
    assert coordinator.data["latest"]["charging_type"] == "dc"
    assert coordinator.data["latest"]["energy_kwh"] == pytest.approx(2.4)



def test_invalid_ota_power_reports_never_replace_last_valid_sample(monkeypatch):
    now = [datetime(2026, 12, 24, 14, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]

    valid = _state("7200", now[0], "W")
    coordinator._test_states["sensor.car_power"] = valid
    assert coordinator._handle_public_state_change("sensor.car_power", valid)
    baseline_at = session["public_last_power_at"]
    baseline_power = session["public_last_power_kw"]

    invalid_reports = (
        _state("unavailable", now[0] + timedelta(minutes=1), "W"),
        _state("unknown", now[0] + timedelta(minutes=2), "W"),
        _state("-100", now[0] + timedelta(minutes=3), "W"),
        _state("NaN", now[0] + timedelta(minutes=4), "W"),
        _state("7200", now[0] + timedelta(minutes=5)),
        _state("7200", now[0] + timedelta(minutes=6), "kWh"),
    )
    for report in invalid_reports:
        coordinator._test_states["sensor.car_power"] = report
        assert coordinator._handle_public_state_change("sensor.car_power", report)
        assert session["public_last_power_at"] == baseline_at
        assert session["public_last_power_kw"] == baseline_power
        assert session["public_energy_kwh"] == 0.0


def test_public_stop_candidate_is_cancelled_when_vehicle_reports_charging_again(monkeypatch):
    import custom_components.ev_charge_tracker.coordinator as module

    now = [datetime(2026, 12, 24, 14, 30, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]
    session["public_stop_candidate_at"] = (now[0] - timedelta(seconds=31)).isoformat()

    # The fresh charging-ON report invalidates the previously observed stop.
    charging = _state("on", now[0])
    coordinator._test_states["binary_sensor.car_charging"] = charging
    assert not coordinator._check_public_stop_timeout()
    assert "public_stop_candidate_at" not in session
    assert coordinator.data["session"] is session
    assert coordinator.data["history"] == []


def test_public_stop_candidate_is_cancelled_when_off_snapshot_becomes_stale(monkeypatch):
    import custom_components.ev_charge_tracker.coordinator as module

    now = [datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]
    session["public_stop_candidate_at"] = (now[0] - timedelta(seconds=31)).isoformat()

    stale = now[0] - timedelta(seconds=601)
    for entity_id in (
        "binary_sensor.car_charging",
        "sensor.car_ac_cable",
        "sensor.car_dc_cable",
    ):
        old = coordinator._test_states[entity_id]
        coordinator._test_states[entity_id] = _state(old.state, stale)

    assert not coordinator._check_public_stop_timeout()
    assert "public_stop_candidate_at" not in session
    assert coordinator.data["session"] is session
    assert coordinator.data["history"] == []


def test_public_handler_never_takes_ownership_of_an_active_domestic_session(monkeypatch):
    now = [datetime(2026, 12, 24, 15, 30, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    domestic_session = {
        "location_type": "domestic",
        "started_at": now[0].isoformat(),
        "status": "charging",
        "energy_kwh": 2.4,
    }
    coordinator.data["session"] = domestic_session
    coordinator.data["status"] = "charging"

    result = coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )

    assert result is False
    assert coordinator.data["session"] is domestic_session
    assert coordinator.data["session"]["location_type"] == "domestic"
    assert coordinator.data["session"]["energy_kwh"] == 2.4
    assert coordinator.data["history"] == []



@pytest.mark.parametrize(
    ("ac_state", "dc_state", "expected"),
    [
        ("Conectado", "Conectado", "dc"),
        ("unknown", "Conectado", "dc"),
        ("Conectado", "unavailable", "unknown"),
    ],
)
def test_public_session_keeps_location_and_uses_dedicated_dc_evidence(
    monkeypatch, ac_state, dc_state, expected
):
    now = [datetime(2026, 12, 24, 16, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator._test_states["sensor.car_ac_cable"] = _state(ac_state, now[0])
    coordinator._test_states["sensor.car_dc_cable"] = _state(dc_state, now[0])

    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"]["location_type"] == "public"
    assert coordinator.data["session"]["charging_type"] == expected




def test_stale_public_cable_on_is_not_used_to_confirm_public_start(monkeypatch):
    now = [datetime(2026, 12, 24, 16, 5, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    stale_at = now[0] - timedelta(minutes=11)
    coordinator._test_states["sensor.car_ac_cable"] = _state("Conectado", stale_at)
    coordinator._test_states["sensor.car_dc_cable"] = _state("Desconectado", now[0])

    assert not coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"] is None


def test_fresh_public_cable_can_start_when_other_cable_report_is_stale(monkeypatch):
    now = [datetime(2026, 12, 24, 16, 10, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    stale_at = now[0] - timedelta(minutes=11)
    coordinator._test_states["sensor.car_ac_cable"] = _state("Conectado", now[0])
    coordinator._test_states["sensor.car_dc_cable"] = _state("Conectado", stale_at)

    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"]["location_type"] == "public"
    assert coordinator.data["session"]["charging_type"] == "unknown"


def test_public_session_does_not_start_without_any_connected_cable(monkeypatch):
    now = [datetime(2026, 12, 24, 16, 15, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator._test_states["sensor.car_ac_cable"] = _state("Desconectado", now[0])
    coordinator._test_states["sensor.car_dc_cable"] = _state("Desconectado", now[0])

    assert not coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"] is None


def test_domestic_primary_transition_still_uses_domestic_start_path(monkeypatch):
    now = [datetime(2026, 12, 24, 16, 30, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator.config[CONF_CHARGING_ENTITY] = "binary_sensor.v2c_charging"
    coordinator._handle_public_state_change = lambda *_: False
    started = []
    coordinator._start_session = lambda: started.append(True)
    coordinator._charging_entity_ids = lambda: set()
    coordinator._capture_curve_sample = lambda **_: None
    coordinator._try_finalize = lambda: None
    coordinator._refresh_energy_efficiency = lambda: None
    coordinator._refresh_source_diagnostic = lambda: None
    coordinator.async_set_updated_data = lambda *_: None
    coordinator._schedule_save = lambda: None

    old_state = _state("off", now[0] - timedelta(seconds=1))
    new_state = _state("on", now[0])
    event = SimpleNamespace(data={
        "entity_id": "binary_sensor.v2c_charging",
        "old_state": old_state,
        "new_state": new_state,
    })

    coordinator._handle_state_change(event)

    assert started == [True]
    assert coordinator.data["session"] is None

def test_public_finalization_commits_partial_measurement_and_is_idempotent(monkeypatch):
    now = [datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    previous = {"session_id": "older-session", "energy_kwh": 4.2, "location_type": "public"}
    coordinator.data["history"] = [previous]
    coordinator.data["latest"] = previous
    started = now[0] - timedelta(minutes=30)
    session = {
        "session_id": "current-session",
        "started_at": started.isoformat(),
        "ended_at": None,
        "status": "charging",
        "location_type": "public",
        "charging_type": "dc",
        "public_energy_kwh": 2.75,
        "public_covered_seconds": 600.0,
        "public_measurement_gaps": [
            {"at": (started + timedelta(minutes=15)).isoformat(), "duration_seconds": 900}
        ],
        "public_last_power_kw": 50.0,
        "public_last_power_at": (started + timedelta(minutes=20)).isoformat(),
        "public_soc_start": 40.0,
        "public_soc_end": None,
    }
    coordinator.data["session"] = session
    coordinator.data["status"] = "charging"

    coordinator._test_states["sensor.car_soc"] = _state("65", now[0], "%")
    monkeypatch.setattr(
        "custom_components.ev_charge_tracker.coordinator.dt_util.utcnow",
        lambda: now[0],
    )

    coordinator._finalize_public_session()

    record = coordinator.data["latest"]
    assert coordinator.data["session"] is None
    assert coordinator.data["status"] == "idle"
    assert record["status"] == "completed"
    assert record["ended_at"] == now[0].isoformat()
    assert record["location_type"] == "public"
    assert record["charging_type"] == "dc"
    assert record["public_energy_kwh"] == pytest.approx(2.75)
    assert record["energy_kwh"] == pytest.approx(2.75)
    assert record["energy_measurement_status"] == "partial"
    # The fixture already contains one historical gap. Finalization also
    # closes the unobserved interval from the last OTA sample to session stop.
    assert record["measurement_gaps"] == 2
    assert record["public_measurement_gaps"] == session["public_measurement_gaps"]
    assert record["public_measurement_gaps"][-1]["from"] == (
        started + timedelta(minutes=20)
    ).isoformat()
    assert record["public_measurement_gaps"][-1]["to"] == now[0].isoformat()
    assert record["energy_covered_seconds"] == pytest.approx(600.0)
    assert record["energy_coverage_pct"] == pytest.approx(33.3)
    assert record["public_soc_end"] == pytest.approx(65.0)
    assert record["energy_source"] == "vehicle_ota_power_integration"
    assert coordinator.data["history"][0] is record
    assert coordinator.data["history"][1] is previous
    assert coordinator.data["latest"] is record

    history_after_first_commit = list(coordinator.data["history"])
    coordinator._finalize_public_session()
    assert coordinator.data["history"] == history_after_first_commit
    assert coordinator.data["latest"] is record


def test_new_public_session_preserves_completed_history_without_duplicate_latest(monkeypatch):
    now = [datetime(2026, 12, 24, 19, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    first = {
        "session_id": "first",
        "started_at": (now[0] - timedelta(hours=2)).isoformat(),
        "ended_at": (now[0] - timedelta(hours=1)).isoformat(),
        "status": "completed",
        "location_type": "public",
        "charging_type": "ac",
        "energy_kwh": 8.1,
        "public_measurement_status": "complete",
    }
    coordinator.data["latest"] = first
    coordinator.data["history"] = [first]

    second = {
        "session_id": "second",
        "started_at": now[0].isoformat(),
        "ended_at": None,
        "status": "charging",
        "location_type": "public",
        "charging_type": "dc",
        "public_energy_kwh": 0.0,
        "public_covered_seconds": 0.0,
        "public_measurement_gaps": [],
    }
    coordinator.data["session"] = second
    coordinator.data["status"] = "charging"
    monkeypatch.setattr(coordinator, "_public_number", lambda _key: None)
    monkeypatch.setattr(
        "custom_components.ev_charge_tracker.coordinator.dt_util.utcnow",
        lambda: now[0] + timedelta(minutes=1),
    )

    coordinator._finalize_public_session()
    latest = coordinator.data["latest"]

    assert latest["session_id"] == second["started_at"]
    # No interval was integrated: a single/missing OTA sample is only a baseline,
    # never a valid 0 kWh measurement.
    assert latest["energy_valid"] is False
    assert latest["energy_kwh"] == 0.0
    assert coordinator.data["history"] == [latest, first]
    assert len({item["session_id"] for item in coordinator.data["history"]}) == 2
    assert coordinator.data["history"][1]["energy_kwh"] == pytest.approx(8.1)
    assert coordinator.data["history"][1]["charging_type"] == "ac"


def test_public_meter_report_event_updates_restored_session_without_double_count(monkeypatch):
    from custom_components.ev_charge_tracker.const import CONF_PUBLIC_ENERGY_ENTITY

    now = [datetime(2026, 12, 24, 17, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator.config[CONF_PUBLIC_ENERGY_ENTITY] = "sensor.public_meter"
    coordinator._test_states["sensor.public_meter"] = _state("52.0", now[0], "kWh")
    session = {
        "started_at": (now[0] - timedelta(hours=1)).isoformat(),
        "ended_at": None,
        "status": "charging",
        "location_type": "public",
        "charging_type": "ac",
        "public_meter_source_entity": "sensor.public_meter",
        "public_meter_mode": "session",
        "public_meter_baseline_kwh": 40.0,
        "public_meter_last_kwh": 52.0,
        "public_meter_last_at": (now[0] - timedelta(minutes=1)).isoformat(),
        "energy_input_kwh": 12.0,
        "energy_input_valid": True,
        "public_meter_reset_detected": False,
    }
    coordinator.data["session"] = session
    coordinator._handle_public_state_change("sensor.public_meter", coordinator._test_states["sensor.public_meter"])
    assert session["energy_input_kwh"] == 12.0
    assert session["energy_input_valid"] is True

    # A newer state-report event with the same meter value refreshes freshness.
    now[0] += timedelta(minutes=1)
    report = _state("52.0", now[0], "kWh")
    coordinator._test_states["sensor.public_meter"] = report
    event = SimpleNamespace(data={"entity_id": "sensor.public_meter", "new_state": report})
    coordinator.async_set_updated_data = lambda data: None
    coordinator._schedule_save = lambda: None
    coordinator._handle_state_report(event)
    assert session["energy_input_kwh"] == 12.0
    assert session["energy_input_valid"] is True
    assert session["public_meter_last_kwh"] == 52.0
    assert session["public_meter_last_at"] == now[0].isoformat()


def test_public_meter_recovers_after_temporary_unavailable_state_without_losing_baseline(monkeypatch):
    from custom_components.ev_charge_tracker.const import CONF_PUBLIC_ENERGY_ENTITY

    now = [datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator.config[CONF_PUBLIC_ENERGY_ENTITY] = "sensor.public_meter"
    session = {
        "started_at": (now[0] - timedelta(hours=1)).isoformat(),
        "ended_at": None,
        "status": "charging",
        "location_type": "public",
        "charging_type": "dc",
        "public_meter_source_entity": "sensor.public_meter",
        "public_meter_mode": "session",
        "public_meter_baseline_kwh": 40.0,
        "public_meter_last_kwh": 52.0,
        "public_meter_last_at": (now[0] - timedelta(minutes=2)).isoformat(),
        "energy_input_kwh": 12.0,
        "energy_input_valid": True,
        "public_energy_valid": True,
        "public_meter_reset_detected": False,
        "energy_measurement_point": "public_dc_output",
        "energy_measurement_point_verified": True,
    }
    coordinator.data["session"] = session

    # A temporary unavailable state invalidates confidence but must not erase
    # the persisted baseline or the last accepted counter reading.
    event = SimpleNamespace(data={
        "entity_id": "sensor.public_meter",
        "old_state": _state("52.0", now[0] - timedelta(minutes=1), "kWh"),
        "new_state": _state("unavailable", now[0], "kWh"),
    })
    coordinator.async_set_updated_data = lambda data: None
    coordinator._schedule_save = lambda: None
    coordinator._handle_state_change(event)
    assert session["energy_input_valid"] is False
    assert session["public_meter_baseline_kwh"] == 40.0
    assert session["public_meter_last_kwh"] == 52.0
    assert session["energy_input_kwh"] == 12.0

    # A fresh report at the same counter value restores validity without
    # adding the already-counted energy a second time.
    now[0] += timedelta(minutes=1)
    recovered = _state("52.0", now[0], "kWh")
    coordinator._test_states["sensor.public_meter"] = recovered
    event = SimpleNamespace(data={
        "entity_id": "sensor.public_meter",
        "old_state": _state("unavailable", now[0] - timedelta(minutes=1), "kWh"),
        "new_state": recovered,
    })
    coordinator._handle_state_change(event)
    assert session["energy_input_valid"] is True
    assert session["public_energy_valid"] is True
    assert session["energy_input_kwh"] == 12.0
    assert session["public_meter_baseline_kwh"] == 40.0
    assert session["public_meter_last_kwh"] == 52.0
    assert session["energy_measurement_point"] == "public_dc_output"


def test_public_pause_and_resume_keeps_same_session_and_exposes_paused_status(monkeypatch):
    now = [datetime(2026, 12, 24, 19, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)

    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]
    session_id = session["started_at"]

    # Integrate two fresh power observations before the pause.
    for minute in (0, 5):
        now[0] += timedelta(minutes=minute if minute else 0)
        power = _state("7200", now[0], "W")
        coordinator._test_states["sensor.car_power"] = power
        coordinator._handle_public_state_change("sensor.car_power", power)
    energy_before_pause = session["public_energy_kwh"]

    # Charging stops but the AC connector remains attached: this is a pause,
    # not a completed session or a new charging event.
    now[0] += timedelta(minutes=1)
    paused = _state("off", now[0])
    coordinator._test_states["binary_sensor.car_charging"] = paused
    assert coordinator._handle_public_state_change("binary_sensor.car_charging", paused)
    assert coordinator.data["session"] is session
    assert session["started_at"] == session_id
    assert session["status"] == "paused"
    assert coordinator.data["status"] == "paused"
    assert coordinator.data["history"] == []
    assert "public_power_pause_started_at" in session

    # Resume on the same connected cable; retain session identity and energy.
    now[0] += timedelta(minutes=3)
    resumed = _state("on", now[0])
    coordinator._test_states["binary_sensor.car_charging"] = resumed
    assert coordinator._handle_public_state_change("binary_sensor.car_charging", resumed)
    assert coordinator.data["session"] is session
    assert session["started_at"] == session_id
    assert session["status"] == "charging"
    assert coordinator.data["status"] == "charging"
    assert session["public_energy_kwh"] >= energy_before_pause
    assert coordinator.data["history"] == []
    assert "public_power_pause_started_at" not in session

    # The next OTA power report after resume is a new baseline; it must not
    # integrate across the paused interval.
    now[0] += timedelta(seconds=1)
    resumed_power = _state("7200", now[0], "W")
    coordinator._test_states["sensor.car_power"] = resumed_power
    coordinator._handle_public_state_change("sensor.car_power", resumed_power)
    assert session["public_energy_kwh"] == pytest.approx(energy_before_pause)
    assert "public_power_pause_started_at" not in session


def test_restored_public_session_recovers_paused_state_without_new_session(monkeypatch):
    now = [datetime(2026, 12, 24, 20, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    restored = {
        "started_at": (now[0] - timedelta(hours=1)).isoformat(),
        "ended_at": None,
        "status": "charging",
        "location_type": "public",
        "charging_type": "ac",
        "public_energy_kwh": 1.25,
        "public_covered_seconds": 600,
        "public_measurement_gaps": [],
    }
    coordinator.data["session"] = restored
    coordinator.data["status"] = "charging"

    # HA restarts while the vehicle is paused but remains physically connected.
    coordinator._test_states["binary_sensor.car_charging"] = _state("off", now[0])
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"] is restored
    assert restored["status"] == "paused"
    assert coordinator.data["status"] == "paused"
    assert restored["public_energy_kwh"] == pytest.approx(1.25)
    assert coordinator.data["history"] == []

    # The next explicit ON observation resumes the same restored session.
    now[0] += timedelta(minutes=4)
    coordinator._test_states["binary_sensor.car_charging"] = _state("on", now[0])
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"] is restored
    assert restored["status"] == "charging"
    assert restored["public_energy_kwh"] == pytest.approx(1.25)


@pytest.mark.asyncio
async def test_manual_public_cost_update_clear_and_persistence_are_session_scoped(monkeypatch):
    from copy import deepcopy

    now = [datetime(2026, 12, 24, 21, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    public = {
        "session_id": "public-session-1",
        "started_at": "2026-12-24T18:00:00+00:00",
        "ended_at": "2026-12-24T18:45:00+00:00",
        "location_type": "public",
        "charging_type": "dc",
        "public_cost_eur": None,
    }
    domestic = {
        "session_id": "domestic-session-1",
        "started_at": "2026-12-23T18:00:00+00:00",
        "ended_at": "2026-12-23T19:00:00+00:00",
        "location_type": "domestic",
        "known_cost": 2.5,
    }
    coordinator.data["history"] = [public, domestic]
    coordinator.data["latest"] = dict(public)
    coordinator.async_set_updated_data = lambda data: None
    persisted = []

    async def save():
        persisted.append(deepcopy(coordinator.data))

    coordinator._async_save = save

    assert await coordinator.async_set_public_session_cost("public-session-1", 12.75)
    assert public["public_cost_eur"] == 12.75
    assert coordinator.data["latest"]["public_cost_eur"] == 12.75
    assert public["public_cost_entered_at"] == now[0].isoformat()
    assert domestic["known_cost"] == 2.5
    assert persisted[-1]["history"][0]["public_cost_eur"] == 12.75

    # Simulate restoration from the persisted Store payload.
    restored = deepcopy(persisted[-1])
    assert restored["history"][0]["public_cost_eur"] == 12.75
    assert restored["latest"]["public_cost_eur"] == 12.75

    # Clearing a cost removes both the amount and its entry timestamp.
    assert await coordinator.async_set_public_session_cost("public-session-1", None)
    assert "public_cost_eur" in public and public["public_cost_eur"] is None
    assert "public_cost_entered_at" not in public
    assert "public_cost_entered_at" not in coordinator.data["latest"]
    assert persisted[-1]["history"][0]["public_cost_eur"] is None

    # A domestic session cannot be edited through the public-cost action.
    assert not await coordinator.async_set_public_session_cost("domestic-session-1", 99.0)
    assert domestic["known_cost"] == 2.5


def test_public_category_efficiency_updates_live_from_charger_meter_and_soc(monkeypatch):
    now = [datetime(2026, 12, 24, 14, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    from custom_components.ev_charge_tracker.const import CONF_PUBLIC_ENERGY_MODE

    coordinator.config.update({
        CONF_PUBLIC_ENERGY_ENTITY: "sensor.public_meter",
        CONF_PUBLIC_ENERGY_MODE: "cumulative",
        CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0,
    })
    coordinator._test_states["sensor.public_meter"] = _state("100", now[0], "kWh")

    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    # Until a positive counter delta establishes the configured charger-side
    # boundary, the category must remain unverified.
    assert coordinator.data["categorized_energy_efficiency"]["status"] == "unknown_measurement_point"

    # A fresh charger counter increase and current SOC should update the
    # categorized efficiency before the session is finalized.
    now[0] += timedelta(minutes=5)
    coordinator._test_states["sensor.public_meter"] = _state("110", now[0], "kWh")
    coordinator._test_states["sensor.car_soc"] = _state("50", now[0], "%")
    assert coordinator._handle_public_state_change(
        "sensor.public_meter",
        coordinator._test_states["sensor.public_meter"],
    )

    result = coordinator.data["categorized_energy_efficiency"]
    assert result["status"] == "in_progress"
    assert result["category"] == "public_ac"
    assert result["input_energy_kwh"] == pytest.approx(10.0)
    assert result["battery_energy_kwh"] == pytest.approx(8.0)
    assert result["efficiency_pct"] == pytest.approx(80.0)


def test_public_meter_unavailable_at_session_start_never_uses_late_baseline(monkeypatch):
    from custom_components.ev_charge_tracker.const import CONF_PUBLIC_ENERGY_ENTITY

    now = [datetime(2026, 12, 24, 22, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator.config[CONF_PUBLIC_ENERGY_ENTITY] = "sensor.public_meter"
    # No meter state exists when the public session starts.
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]
    assert session["public_meter_baseline_missing"] is True

    # A later counter value cannot become a new baseline and produce a partial
    # but apparently validated energy total.
    now[0] += timedelta(minutes=5)
    late = _state("15", now[0], "kWh")
    coordinator._test_states["sensor.public_meter"] = late
    assert coordinator._handle_public_state_change("sensor.public_meter", late)
    assert "public_meter_baseline_kwh" not in session
    assert session["energy_input_valid"] is False
    assert session["measurement_quality"] == "partial"



def test_public_meter_entity_or_mode_change_invalidates_active_session(monkeypatch):
    from custom_components.ev_charge_tracker.const import (
        CONF_PUBLIC_ENERGY_ENTITY,
        CONF_PUBLIC_ENERGY_MODE,
    )

    now = [datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator.config[CONF_PUBLIC_ENERGY_ENTITY] = "sensor.public_meter"
    coordinator.config[CONF_PUBLIC_ENERGY_MODE] = "cumulative"
    coordinator._test_states["sensor.public_meter"] = _state("100", now[0], "kWh")

    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]
    assert session["public_meter_source_entity"] == "sensor.public_meter"
    assert session["public_meter_mode"] == "cumulative"

    now[0] += timedelta(minutes=5)
    reading = _state("110", now[0], "kWh")
    coordinator._test_states["sensor.public_meter"] = reading
    assert coordinator._handle_public_state_change("sensor.public_meter", reading)
    assert session["energy_input_kwh"] == pytest.approx(10.0)
    assert session["energy_input_valid"] is True

    # Switching the configured entity mid-session must not compare a new
    # counter with the old meter's baseline.
    coordinator.config[CONF_PUBLIC_ENERGY_ENTITY] = "sensor.other_public_meter"
    now[0] += timedelta(minutes=1)
    other = _state("500", now[0], "kWh")
    coordinator._test_states["sensor.other_public_meter"] = other
    assert coordinator._handle_public_state_change("sensor.other_public_meter", other)
    assert session["public_meter_source_changed"] is True
    assert session["energy_input_valid"] is False
    assert session["measurement_quality"] == "partial"

    # Reverting the configuration cannot repair a session whose measurement
    # boundary was interrupted: the missing interval is unrecoverable.
    coordinator.config[CONF_PUBLIC_ENERGY_ENTITY] = "sensor.public_meter"
    coordinator.config[CONF_PUBLIC_ENERGY_MODE] = "cumulative"
    assert not coordinator._capture_public_energy_meter(session, reading)
    assert session["public_meter_source_changed"] is True
    assert session["energy_input_valid"] is False

    # Changing counter mode is equally unsafe, even if the entity is unchanged.
    coordinator.config[CONF_PUBLIC_ENERGY_MODE] = "session"
    assert not coordinator._capture_public_energy_meter(session, reading)
    assert session["public_meter_source_changed"] is True
    assert session["energy_input_valid"] is False


@pytest.mark.parametrize(
    ("configured_entity", "unconfigured_key", "charging_type", "cable_value"),
    [
        ("sensor.car_ac_cable", CONF_PUBLIC_DC_CABLE_ENTITY, "ac", "Conectado"),
        ("sensor.car_dc_cable", CONF_PUBLIC_AC_CABLE_ENTITY, "dc", "Conectado"),
    ],
)
def test_public_session_with_one_configured_cable_sensor_starts_and_finalizes(
    monkeypatch, configured_entity, unconfigured_key, charging_type, cable_value
):
    now = [datetime(2026, 12, 24, 17, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator.config[unconfigured_key] = None
    unconfigured_entity = (
        "sensor.car_dc_cable"
        if unconfigured_key == CONF_PUBLIC_DC_CABLE_ENTITY
        else "sensor.car_ac_cable"
    )
    coordinator._test_states.pop(unconfigured_entity)

    # A single configured cable sensor is enough to classify the public
    # connector type and detect the beginning of a public session.
    coordinator._test_states[configured_entity] = _state(cable_value, now[0])
    assert coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    session = coordinator.data["session"]
    assert session["location_type"] == "public"
    assert session["charging_type"] == charging_type

    # The configured cable and charging state both report OFF. The absent,
    # unconfigured cable entity must not block the stop candidate.
    now[0] += timedelta(minutes=10)
    coordinator._test_states["binary_sensor.car_charging"] = _state("off", now[0])
    coordinator._test_states[configured_entity] = _state("Desconectado", now[0])
    assert coordinator._handle_public_state_change(
        configured_entity, coordinator._test_states[configured_entity]
    )
    assert session.get("public_stop_candidate_at") == now[0].isoformat()

    # Fresh OFF reports after the 30-second stability window finalize once.
    now[0] += timedelta(seconds=31)
    coordinator._test_states["binary_sensor.car_charging"] = _state("off", now[0])
    coordinator._test_states[configured_entity] = _state("Desconectado", now[0])
    assert coordinator._check_public_stop_timeout()
    assert coordinator.data["session"] is None
    assert coordinator.data["latest"]["charging_type"] == charging_type



@pytest.mark.parametrize(
    ("configured_entity", "unconfigured_key", "charging_type"),
    [
        ("sensor.car_ac_cable", CONF_PUBLIC_DC_CABLE_ENTITY, "ac"),
        ("sensor.car_dc_cable", CONF_PUBLIC_AC_CABLE_ENTITY, "dc"),
    ],
)
def test_restored_public_session_with_one_configured_cable_finalizes_safely(
    monkeypatch, configured_entity, unconfigured_key, charging_type
):
    now = [datetime(2026, 12, 25, 18, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator.config[unconfigured_key] = None
    unconfigured_entity = (
        "sensor.car_dc_cable"
        if unconfigured_key == CONF_PUBLIC_DC_CABLE_ENTITY
        else "sensor.car_ac_cable"
    )
    coordinator._test_states.pop(unconfigured_entity)

    restored = {
        "started_at": (now[0] - timedelta(hours=1)).isoformat(),
        "ended_at": None,
        "status": "charging",
        "location_type": "public",
        "charging_type": charging_type,
        "public_energy_kwh": 3.2,
        "public_covered_seconds": 1800,
        "public_measurement_gaps": [],
    }
    coordinator.data["session"] = restored
    coordinator.data["status"] = "charging"

    # Startup must re-arm from the one configured cable and charging state.
    coordinator._test_states["binary_sensor.car_charging"] = _state("off", now[0])
    coordinator._test_states[configured_entity] = _state("Desconectado", now[0])
    assert not coordinator._check_public_stop_timeout()
    assert coordinator.data["session"] is restored
    assert restored["public_stop_candidate_at"] == now[0].isoformat()

    now[0] += timedelta(seconds=31)
    coordinator._test_states["binary_sensor.car_charging"] = _state("off", now[0])
    coordinator._test_states[configured_entity] = _state("Desconectado", now[0])
    assert coordinator._check_public_stop_timeout()
    assert coordinator.data["session"] is None
    assert coordinator.data["latest"]["charging_type"] == charging_type
    assert coordinator.data["latest"]["energy_kwh"] == pytest.approx(3.2)


@pytest.mark.parametrize("invalid_state", ["unknown", "unavailable"])
def test_configured_public_cable_unknown_or_unavailable_never_confirms_stop(
    monkeypatch, invalid_state
):
    now = [datetime(2026, 12, 25, 19, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    session = {
        "started_at": (now[0] - timedelta(hours=1)).isoformat(),
        "ended_at": None,
        "status": "charging",
        "location_type": "public",
        "charging_type": "ac",
        "public_energy_kwh": 1.5,
        "public_measurement_gaps": [],
        "public_stop_candidate_at": (now[0] - timedelta(seconds=31)).isoformat(),
    }
    coordinator.data["session"] = session
    coordinator._test_states["binary_sensor.car_charging"] = _state("off", now[0])
    coordinator._test_states["sensor.car_ac_cable"] = _state(invalid_state, now[0])
    coordinator._test_states["sensor.car_dc_cable"] = _state("Desconectado", now[0])

    assert not coordinator._check_public_stop_timeout()
    assert coordinator.data["session"] is session
    assert "public_stop_candidate_at" not in session
    assert coordinator.data["history"] == []



def test_stale_public_off_snapshot_cannot_arm_stop_confirmation(monkeypatch):
    now = [datetime(2026, 12, 25, 20, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    session = {
        "started_at": (now[0] - timedelta(hours=1)).isoformat(),
        "ended_at": None,
        "status": "charging",
        "location_type": "public",
        "charging_type": "ac",
        "public_energy_kwh": 2.0,
        "public_measurement_gaps": [],
    }
    coordinator.data["session"] = session
    coordinator.data["status"] = "charging"

    # The latest power event is fresh, but the charging/cable OFF values are
    # older than the accepted telemetry window and cannot start the timer.
    stale_at = now[0] - timedelta(seconds=601)
    coordinator._test_states["binary_sensor.car_charging"] = _state("off", stale_at)
    coordinator._test_states["sensor.car_ac_cable"] = _state("Desconectado", stale_at)
    coordinator._test_states["sensor.car_dc_cable"] = _state("Desconectado", stale_at)
    fresh_power = _state("0", now[0], "kW")
    coordinator._test_states["sensor.car_power"] = fresh_power

    assert coordinator._handle_public_state_change("sensor.car_power", fresh_power)
    assert "public_stop_candidate_at" not in session
    assert coordinator.data["session"] is session
    assert coordinator.data["history"] == []


def test_public_start_retries_on_unchanged_vehicle_cable_report_and_upgrades_dc(monkeypatch):
    now = [datetime(2026, 12, 27, 10, 58, 38, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator._test_states["binary_sensor.v2c_cable"] = _state("off", now[0] - timedelta(hours=2))
    coordinator._test_states["sensor.car_ac_cable"] = _state("on", now[0] - timedelta(minutes=11))
    coordinator._test_states["sensor.car_dc_cable"] = _state("off", now[0])
    assert not coordinator._handle_public_state_change("binary_sensor.car_charging", coordinator._test_states["binary_sensor.car_charging"])
    report = _state("on", now[0])
    coordinator._test_states["sensor.car_ac_cable"] = report
    coordinator.async_set_updated_data = lambda *_: None
    coordinator._schedule_save = lambda: None
    coordinator._handle_state_report(SimpleNamespace(data={"entity_id": "sensor.car_ac_cable", "new_state": report}))
    session = coordinator.data["session"]
    assert session["charging_type"] == "ac"
    original_start = session["started_at"]
    now[0] += timedelta(seconds=2)
    report = _state("on", now[0])
    coordinator._test_states["sensor.car_dc_cable"] = report
    assert coordinator._handle_public_state_change("sensor.car_dc_cable", report)
    assert coordinator.data["session"] is session
    assert session["started_at"] == original_start
    assert session["charging_type"] == "dc"
    now[0] += timedelta(seconds=2)
    report = _state("off", now[0])
    coordinator._test_states["sensor.car_dc_cable"] = report
    assert coordinator._handle_public_state_change("sensor.car_dc_cable", report)
    assert session["charging_type"] == "dc"
    assert coordinator.data["history"] == []


@pytest.mark.asyncio
async def test_manual_public_receipt_edit_and_clear_updates_only_completed_session(monkeypatch):
    from copy import deepcopy
    from custom_components.ev_charge_tracker.charging_analytics import build_charging_analytics
    now = [datetime(2026, 12, 29, 20, 0, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    c.config[CONF_BATTERY_REFERENCE_CAPACITY_KWH] = 81.9
    public = {"session_id":"public-1","location_type":"public","charging_type":"dc","status":"completed",
        "started_at":"2026-12-29T18:32:00+00:00","ended_at":"2026-12-29T19:00:00+00:00",
        "soc_start":73,"soc_end":90,"energy_kwh":0,"energy_valid":False,"public_cost_eur":6}
    domestic = {**public,"session_id":"domestic-1","location_type":"domestic"}
    active = {**public,"session_id":"active-1","ended_at":None,"status":"charging"}
    c.data.update(history=[public,domestic,active],latest=dict(public))
    persisted=[]
    async def save(): persisted.append(deepcopy(c.data))
    c._async_save=save
    c.async_set_updated_data=lambda data: None
    for invalid in [0,-5,True,float("inf"),float("nan"),"invalid"]:
        with pytest.raises(ValueError):
            await c.async_set_public_session_receipt_energy("public-1",invalid)
    assert not await c.async_set_public_session_receipt_energy("missing",15)
    assert not await c.async_set_public_session_receipt_energy("domestic-1",15)
    assert not await c.async_set_public_session_receipt_energy("active-1",15)
    assert not persisted
    assert await c.async_set_public_session_receipt_energy("public-1",15)
    assert public["public_receipt_energy_kwh"] == 15
    assert public["public_receipt_energy_entered_at"] == now[0].isoformat()
    assert c.data["latest"]["categorized_energy_efficiency"]["efficiency_pct"] == pytest.approx(92.82)
    stats=build_charging_analytics(c.data["history"])["charging_breakdown"]["public_dc"]
    assert stats["average_cost_per_kwh_eur"] == pytest.approx(.4)
    assert stats["efficiency_pct"] == pytest.approx(92.8)
    assert public["energy_valid"] is False and public["energy_kwh"] == 0
    assert "public_receipt_energy_kwh" not in domestic
    assert await c.async_set_public_session_receipt_energy("public-1",15)
    assert len(persisted)==1
    assert persisted[0]["latest"]["public_receipt_energy_kwh"]==15
    assert await c.async_set_public_session_receipt_energy("public-1",None)
    assert c.data["latest"]["public_receipt_energy_kwh"] is None
    assert "public_receipt_energy_entered_at" not in c.data["latest"]
    assert public["categorized_energy_efficiency"]["efficiency_pct"] is None
    assert build_charging_analytics(c.data["history"])["charging_breakdown"]["public_dc"]["average_cost_per_kwh_eur"] is None
