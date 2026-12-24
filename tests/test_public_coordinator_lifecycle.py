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

    # The explicit vehicle + V2C OFF signature starts a public AC session.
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
    assert session["public_energy_kwh"] == pytest.approx(1.2)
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
    assert coordinator.data["latest"]["energy_kwh"] == pytest.approx(1.2)
    assert coordinator.data["latest"]["energy_measurement_status"] == "partial"
    assert coordinator.data["history"][0]["session_id"] == coordinator.data["latest"]["session_id"]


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


def test_missing_v2c_off_telemetry_never_starts_public_session(monkeypatch):
    now = [datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)]
    coordinator = _coordinator(monkeypatch, now)
    coordinator._test_states["binary_sensor.v2c_charging"] = _state("unavailable", now[0])

    assert not coordinator._handle_public_state_change(
        "binary_sensor.car_charging",
        coordinator._test_states["binary_sensor.car_charging"],
    )
    assert coordinator.data["session"] is None
    assert coordinator.data["status"] == "idle"
