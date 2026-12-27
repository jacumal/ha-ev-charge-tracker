"""Regression tests for public-session isolation in the coordinator."""

import asyncio
from unittest.mock import AsyncMock

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.const import CONF_FINALIZATION, FINALIZE_ODOMETER


def _public_coordinator():
    coordinator = object.__new__(EVChargeCoordinator)
    coordinator.config = {CONF_FINALIZATION: FINALIZE_ODOMETER}
    coordinator.data = {
        "status": "charging",
        "session": {
            "location_type": "public",
            "started_at": "2026-12-24T08:00:00+00:00",
            "ended_at": None,
            "status": "charging",
            "public_energy_kwh": 0.0,
        },
        "history": [],
        "latest": None,
    }
    return coordinator


def test_generic_finalizer_never_processes_a_public_session():
    coordinator = _public_coordinator()
    called = []
    coordinator._try_finalize_v2c_automation = lambda *_: called.append("v2c")

    coordinator._try_finalize()

    assert called == []
    assert coordinator.data["session"]["ended_at"] is None
    assert coordinator.data["status"] == "charging"


def test_periodic_update_uses_public_stop_gate_without_domestic_measurements():
    coordinator = _public_coordinator()
    calls = []
    coordinator._reconcile_source_diagnostics = lambda: False
    coordinator._check_public_stop_timeout = lambda: calls.append("public_stop")
    coordinator._refresh_source_diagnostic = lambda: None
    coordinator._async_save = AsyncMock()

    def domestic_path_must_not_run():
        raise AssertionError("Domestic measurement path ran during a public session")

    coordinator._capture_soc_observation = domestic_path_must_not_run
    coordinator._capture_curve_sample = domestic_path_must_not_run
    coordinator._capture_vampire_drain_observation = domestic_path_must_not_run
    coordinator._try_finalize = domestic_path_must_not_run
    coordinator._refresh_energy_efficiency = domestic_path_must_not_run
    coordinator._async_check_vampire_drain_alert = domestic_path_must_not_run

    result = asyncio.run(coordinator._async_update_data())

    assert result is coordinator.data
    assert calls == ["public_stop"]
    # The normalized timeline is initialized and persisted even when this
    # restored public session has no optional vehicle telemetry mappings.
    # This preserves the accounting anchor across restart without invoking
    # any domestic measurement/finalization path.
    coordinator._async_save.assert_awaited_once()
    assert coordinator.data["session"]["location_type"] == "public"
    assert coordinator.data["session"]["normalized_state"] == "charging"
    assert coordinator.data["session"]["state_last_accounted_at"]


def test_public_stop_rearms_after_restart_from_fresh_off_snapshot(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    from custom_components.ev_charge_tracker.const import (
        CONF_PUBLIC_CHARGING_ENTITY,
        CONF_PUBLIC_AC_CABLE_ENTITY,
        CONF_PUBLIC_DC_CABLE_ENTITY,
    )

    now = datetime.now(timezone.utc)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: now)
    coordinator = _public_coordinator()
    coordinator.config.update({
        CONF_PUBLIC_CHARGING_ENTITY: "binary_sensor.car_charging",
        CONF_PUBLIC_AC_CABLE_ENTITY: "sensor.ac_cable",
        CONF_PUBLIC_DC_CABLE_ENTITY: "sensor.dc_cable",
    })
    states = {
        "binary_sensor.car_charging": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
        "sensor.ac_cable": SimpleNamespace(
            state="Desconectado", last_reported=now, last_updated=now, attributes={}
        ),
        "sensor.dc_cable": SimpleNamespace(
            state="Desconectado", last_reported=now, last_updated=now, attributes={}
        ),
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    finalized = []
    coordinator._finalize_public_session = lambda: finalized.append(True)

    # First fresh OFF snapshot after restart arms a new 30-second window.
    assert not coordinator._check_public_stop_timeout()
    assert coordinator.data["session"]["public_stop_candidate_at"] == now.isoformat()
    assert finalized == []

    later = now + timedelta(seconds=31)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: later)
    assert coordinator._check_public_stop_timeout()
    assert finalized == [True]


def test_public_stop_does_not_arm_from_stale_off_snapshot(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    from custom_components.ev_charge_tracker.const import (
        CONF_PUBLIC_CHARGING_ENTITY,
        CONF_PUBLIC_AC_CABLE_ENTITY,
        CONF_PUBLIC_DC_CABLE_ENTITY,
    )

    now = datetime.now(timezone.utc)
    stale = now - timedelta(seconds=601)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: now)
    coordinator = _public_coordinator()
    coordinator.config.update({
        CONF_PUBLIC_CHARGING_ENTITY: "binary_sensor.car_charging",
        CONF_PUBLIC_AC_CABLE_ENTITY: "sensor.ac_cable",
        CONF_PUBLIC_DC_CABLE_ENTITY: "sensor.dc_cable",
    })
    states = {
        "binary_sensor.car_charging": SimpleNamespace(
            state="off", last_reported=stale, last_updated=stale, attributes={}
        ),
        "sensor.ac_cable": SimpleNamespace(
            state="off", last_reported=stale, last_updated=stale, attributes={}
        ),
        "sensor.dc_cable": SimpleNamespace(
            state="off", last_reported=stale, last_updated=stale, attributes={}
        ),
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    assert not coordinator._check_public_stop_timeout()
    assert "public_stop_candidate_at" not in coordinator.data["session"]


def test_public_stop_candidate_is_cancelled_when_vehicle_reports_charging_again(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    from custom_components.ev_charge_tracker.const import (
        CONF_PUBLIC_CHARGING_ENTITY,
        CONF_PUBLIC_AC_CABLE_ENTITY,
        CONF_PUBLIC_DC_CABLE_ENTITY,
    )

    now = datetime.now(timezone.utc)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: now)
    coordinator = _public_coordinator()
    coordinator.config.update({
        CONF_PUBLIC_CHARGING_ENTITY: "binary_sensor.car_charging",
        CONF_PUBLIC_AC_CABLE_ENTITY: "sensor.ac_cable",
        CONF_PUBLIC_DC_CABLE_ENTITY: "sensor.dc_cable",
    })
    coordinator.data["session"]["public_stop_candidate_at"] = (
        now - timedelta(seconds=31)
    ).isoformat()
    states = {
        "binary_sensor.car_charging": SimpleNamespace(
            state="on", last_reported=now, last_updated=now, attributes={}
        ),
        "sensor.ac_cable": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
        "sensor.dc_cable": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    finalized = []
    coordinator._finalize_public_session = lambda: finalized.append(True)

    assert not coordinator._check_public_stop_timeout()
    assert "public_stop_candidate_at" not in coordinator.data["session"]
    assert finalized == []


def test_public_stop_candidate_is_cancelled_when_connector_reappears(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    from custom_components.ev_charge_tracker.const import (
        CONF_PUBLIC_CHARGING_ENTITY,
        CONF_PUBLIC_AC_CABLE_ENTITY,
        CONF_PUBLIC_DC_CABLE_ENTITY,
    )

    now = datetime.now(timezone.utc)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: now)
    coordinator = _public_coordinator()
    coordinator.config.update({
        CONF_PUBLIC_CHARGING_ENTITY: "binary_sensor.car_charging",
        CONF_PUBLIC_AC_CABLE_ENTITY: "sensor.ac_cable",
        CONF_PUBLIC_DC_CABLE_ENTITY: "sensor.dc_cable",
    })
    coordinator.data["session"]["public_stop_candidate_at"] = (
        now - timedelta(seconds=31)
    ).isoformat()
    states = {
        "binary_sensor.car_charging": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
        "sensor.ac_cable": SimpleNamespace(
            state="on", last_reported=now, last_updated=now, attributes={}
        ),
        "sensor.dc_cable": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    finalized = []
    coordinator._finalize_public_session = lambda: finalized.append(True)

    assert not coordinator._check_public_stop_timeout()
    assert "public_stop_candidate_at" not in coordinator.data["session"]
    assert finalized == []

def test_public_stop_is_vetoed_by_fresh_positive_power(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    from custom_components.ev_charge_tracker.const import (
        CONF_PUBLIC_CHARGING_ENTITY,
        CONF_PUBLIC_AC_CABLE_ENTITY,
        CONF_PUBLIC_DC_CABLE_ENTITY,
        CONF_PUBLIC_POWER_ENTITY,
    )

    now = datetime.now(timezone.utc)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: now)
    coordinator = _public_coordinator()
    coordinator.config.update({
        CONF_PUBLIC_CHARGING_ENTITY: "binary_sensor.car_charging",
        CONF_PUBLIC_AC_CABLE_ENTITY: "sensor.ac_cable",
        CONF_PUBLIC_DC_CABLE_ENTITY: "sensor.dc_cable",
        CONF_PUBLIC_POWER_ENTITY: "sensor.car_power",
    })
    coordinator.data["session"]["public_stop_candidate_at"] = (
        now - timedelta(seconds=31)
    ).isoformat()
    states = {
        "binary_sensor.car_charging": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
        "sensor.ac_cable": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
        "sensor.dc_cable": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
        "sensor.car_power": SimpleNamespace(
            state="1.2", last_reported=now, last_updated=now,
            attributes={"unit_of_measurement": "kW"}
        ),
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    finalized = []
    coordinator._finalize_public_session = lambda: finalized.append(True)

    assert not coordinator._check_public_stop_timeout()
    assert "public_stop_candidate_at" not in coordinator.data["session"]
    assert finalized == []

def test_public_session_without_cable_mappings_never_infers_unplugged(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    from custom_components.ev_charge_tracker.const import CONF_PUBLIC_CHARGING_ENTITY

    now = datetime.now(timezone.utc)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: now)
    coordinator = _public_coordinator()
    coordinator.config[CONF_PUBLIC_CHARGING_ENTITY] = "binary_sensor.car_charging"
    coordinator.data["session"]["normalized_state"] = "charging"
    coordinator.data["session"]["state_last_accounted_at"] = (
        now - timedelta(seconds=10)
    ).isoformat()
    states = {
        "binary_sensor.car_charging": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    assert coordinator._update_normalized_session_state()
    assert coordinator.data["session"]["normalized_state"] == "charging"
    assert coordinator.data["session"]["ended_at"] is None
    assert coordinator.data["session"]["pause_started_at"] == now.isoformat()


def test_unconfigured_public_connector_is_unknown_not_disconnected(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    from custom_components.ev_charge_tracker.const import (
        CONF_PUBLIC_CHARGING_ENTITY,
        CONF_PUBLIC_AC_CABLE_ENTITY,
        CONF_PUBLIC_DC_CABLE_ENTITY,
    )

    now = datetime.now(timezone.utc)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: now)
    coordinator = _public_coordinator()
    coordinator.config.update({
        CONF_PUBLIC_CHARGING_ENTITY: "binary_sensor.car_charging",
        CONF_PUBLIC_AC_CABLE_ENTITY: "sensor.ac_cable",
    })
    states = {
        "binary_sensor.car_charging": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
        "sensor.ac_cable": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    assert coordinator._public_cable_state(CONF_PUBLIC_AC_CABLE_ENTITY) is False
    assert coordinator._public_cable_state(CONF_PUBLIC_DC_CABLE_ENTITY) is None
    # The unconfigured DC signal is excluded; the configured AC sensor
    # and charging sensor are both explicitly OFF, so stop can be armed.
    assert coordinator._public_stop_is_confirmed()
    assert not coordinator._check_public_stop_timeout()
    assert coordinator.data["session"]["public_stop_candidate_at"] == now.isoformat()
    assert coordinator.data["session"]["ended_at"] is None


def test_public_normalized_state_does_not_infer_unplugged_from_single_connector(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    from custom_components.ev_charge_tracker.const import (
        CONF_PUBLIC_CHARGING_ENTITY,
        CONF_PUBLIC_AC_CABLE_ENTITY,
    )

    now = datetime.now(timezone.utc)
    monkeypatch.setattr(coordinator_module.dt_util, "utcnow", lambda: now)
    coordinator = _public_coordinator()
    coordinator.config.update({
        CONF_PUBLIC_CHARGING_ENTITY: "binary_sensor.car_charging",
        CONF_PUBLIC_AC_CABLE_ENTITY: "sensor.ac_cable",
    })
    coordinator.data["session"]["normalized_state"] = "charging"
    coordinator.data["session"]["state_last_accounted_at"] = (
        now - timedelta(seconds=10)
    ).isoformat()
    states = {
        "binary_sensor.car_charging": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
        "sensor.ac_cable": SimpleNamespace(
            state="off", last_reported=now, last_updated=now, attributes={}
        ),
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )

    coordinator._update_normalized_session_state()

    assert coordinator.data["session"]["normalized_state"] == "charging"
    assert coordinator.data["session"]["ended_at"] is None
