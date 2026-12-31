"""Regression coverage for persisted normalized session timelines."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.const import (
    CONF_CHARGING_ENTITY,
    CONF_PLUGGED_ENTITY,
    CONF_POWER_ENTITY,
)


def _coordinator(now, *, power="6.6", charging="on", cable="on", session=None):
    states = {
        "sensor.power": SimpleNamespace(
            state=power,
            last_reported=now,
            last_updated=now,
            attributes={"unit_of_measurement": "kW"},
        ),
        "binary_sensor.charging": SimpleNamespace(
            state=charging,
            last_reported=now,
            last_updated=now,
            attributes={},
        ),
        "binary_sensor.cable": SimpleNamespace(
            state=cable,
            last_reported=now,
            last_updated=now,
            attributes={},
        ),
    }
    coordinator = object.__new__(EVChargeCoordinator)
    coordinator.config = {
        CONF_POWER_ENTITY: "sensor.power",
        CONF_CHARGING_ENTITY: "binary_sensor.charging",
        CONF_PLUGGED_ENTITY: "binary_sensor.cable",
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
    )
    coordinator.data = {
        "status": "charging",
        "session": session or {
            "started_at": (now - timedelta(minutes=20)).isoformat(),
            "ended_at": None,
            "status": "charging",
            "normalized_state": "charging",
            "state_last_accounted_at": (now - timedelta(seconds=60)).isoformat(),
            "state_durations_seconds": {
                "charging": 0.0, "paused": 0.0, "stop": 0.0,
            },
            "state_transitions": [],
        },
    }
    return coordinator


def test_normalized_timeline_accounts_each_state_before_transition(monkeypatch):
    import custom_components.ev_charge_tracker.coordinator as module

    start = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    now = start + timedelta(seconds=60)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)
    coordinator = _coordinator(now, power="0", charging="on")

    assert coordinator._update_normalized_session_state()
    session = coordinator.data["session"]
    assert session["normalized_state"] == "charging"
    assert session["pause_started_at"] == now.isoformat()
    assert session["state_durations_seconds"]["charging"] == 60.0

    now = start + timedelta(seconds=90)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)
    # Refresh the observation timestamps without changing the zero-power signal.
    states = {
        "sensor.power": SimpleNamespace(state="0", last_reported=now, last_updated=now, attributes={"unit_of_measurement": "kW"}),
        "binary_sensor.charging": SimpleNamespace(state="on", last_reported=now, last_updated=now, attributes={}),
        "binary_sensor.cable": SimpleNamespace(state="on", last_reported=now, last_updated=now, attributes={}),
    }
    coordinator.hass.states.get = lambda entity_id: states.get(entity_id)
    assert coordinator._update_normalized_session_state()
    assert session["normalized_state"] == "paused"
    assert session["state_durations_seconds"]["charging"] == 60.0
    assert session["state_durations_seconds"]["paused"] == 30.0

    now = start + timedelta(seconds=690)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)
    states = {
        "sensor.power": SimpleNamespace(state="0", last_reported=now, last_updated=now, attributes={"unit_of_measurement": "kW"}),
        "binary_sensor.charging": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
        "binary_sensor.cable": SimpleNamespace(state="on", last_reported=now, last_updated=now, attributes={}),
    }
    coordinator.hass.states.get = lambda entity_id: states.get(entity_id)
    assert coordinator._update_normalized_session_state()
    assert session["normalized_state"] == "stop"
    assert session["state_durations_seconds"]["paused"] == 150.0  # 30s confirmed pause + 120s bounded catch-up.
    assert session["ended_at"] is None
    assert coordinator.data["status"] == "stop"

    now = start + timedelta(seconds=750)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)
    states["sensor.power"] = SimpleNamespace(state="2.4", last_reported=now, last_updated=now, attributes={"unit_of_measurement": "kW"})
    states["binary_sensor.charging"] = SimpleNamespace(state="on", last_reported=now, last_updated=now, attributes={})
    assert coordinator._update_normalized_session_state()
    assert session["normalized_state"] == "charging"
    assert session["pause_started_at"] is None
    assert session["state_durations_seconds"]["stop"] == 60.0
    assert session["ended_at"] is None
    assert [item["to"] for item in session["state_transitions"]] == ["paused", "stop", "charging"]


def test_restart_recovery_preserves_accounting_anchor_and_bounds_outage_catchup(monkeypatch):
    import custom_components.ev_charge_tracker.coordinator as module

    before_restart = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    session = {
        "started_at": (before_restart - timedelta(hours=1)).isoformat(),
        "ended_at": None,
        "status": "paused",
        "normalized_state": "paused",
        "pause_started_at": (before_restart - timedelta(minutes=2)).isoformat(),
        "state_last_accounted_at": (before_restart - timedelta(seconds=30)).isoformat(),
        "state_durations_seconds": {
            "charging": 1800.0, "paused": 90.0, "stop": 0.0,
        },
        "state_transitions": [{"at": before_restart.isoformat(), "from": "charging", "to": "paused", "reason": "zero_power_or_charging_off"}],
    }
    after_restart = before_restart + timedelta(hours=2)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: after_restart)
    coordinator = _coordinator(
        after_restart, power="unavailable", charging="unavailable",
        cable="on", session=session,
    )

    assert coordinator._update_normalized_session_state()
    restored = coordinator.data["session"]
    assert restored["normalized_state"] == "paused"
    assert restored["state_durations_seconds"]["paused"] == 210.0
    assert restored["state_durations_seconds"]["charging"] == 1800.0
    assert restored["state_last_accounted_at"] == after_restart.isoformat()
    assert restored["ended_at"] is None
    assert len(restored["state_transitions"]) == 1


def test_missing_or_invalid_accounting_anchor_is_repaired_and_persisted(monkeypatch):
    import custom_components.ev_charge_tracker.coordinator as module

    now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)

    for invalid_anchor in (
        None,
        "not-a-timestamp",
        (now + timedelta(seconds=30)).isoformat(),
    ):
        session = {
            "started_at": (now - timedelta(minutes=5)).isoformat(),
            "ended_at": None,
            "status": "charging",
            "normalized_state": "charging",
            "state_last_accounted_at": invalid_anchor,
            "state_durations_seconds": {
                "charging": 0.0, "paused": 0.0, "stop": 0.0,
            },
            "state_transitions": [],
        }
        coordinator = _coordinator(now, session=session)

        assert coordinator._update_normalized_session_state()
        assert session["state_last_accounted_at"] == now.isoformat()


def test_unavailable_power_and_charging_never_create_zero_power_pause(monkeypatch):
    import custom_components.ev_charge_tracker.coordinator as module

    now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)
    coordinator = _coordinator(now, power="unavailable", charging="unavailable", cable="on")
    session = coordinator.data["session"]
    session["state_last_accounted_at"] = (now - timedelta(seconds=45)).isoformat()

    assert coordinator._update_normalized_session_state()
    assert session["normalized_state"] == "charging"
    assert session.get("pause_started_at") is None
    assert session["state_durations_seconds"]["charging"] == 45.0
    assert session["ended_at"] is None


def test_stop_session_flushes_last_interval_and_records_reason(monkeypatch):
    import custom_components.ev_charge_tracker.coordinator as module

    now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)
    coordinator = _coordinator(now)
    session = coordinator.data["session"]

    coordinator._stop_session(reason="cable_disconnected")

    assert session["status"] == "pending_finalization"
    assert session["normalized_state"] == "pending_finalization"
    assert session["ended_at"] == now.isoformat()
    assert session["state_durations_seconds"]["charging"] == 60.0
    assert session["state_last_accounted_at"] == now.isoformat()
    assert session["state_transitions"][-1] == {
        "at": now.isoformat(),
        "from": "charging",
        "to": "pending_finalization",
        "reason": "cable_disconnected",
    }
    assert coordinator.data["status"] == "pending_finalization"

def test_pause_that_recovers_before_confirmation_is_counted_as_charging(monkeypatch):
    import custom_components.ev_charge_tracker.coordinator as module

    start = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    now = start + timedelta(seconds=60)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)
    coordinator = _coordinator(now, power="0", charging="on")
    session = coordinator.data["session"]

    assert coordinator._update_normalized_session_state()
    assert session["normalized_state"] == "charging"
    assert session["pause_started_at"] == now.isoformat()

    now = start + timedelta(seconds=75)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)
    states = {
        "sensor.power": SimpleNamespace(state="2.4", last_reported=now, last_updated=now, attributes={"unit_of_measurement": "kW"}),
        "binary_sensor.charging": SimpleNamespace(state="on", last_reported=now, last_updated=now, attributes={}),
        "binary_sensor.cable": SimpleNamespace(state="on", last_reported=now, last_updated=now, attributes={}),
    }
    coordinator.hass.states.get = lambda entity_id: states.get(entity_id)

    assert coordinator._update_normalized_session_state()
    assert session["normalized_state"] == "charging"
    assert session["pause_started_at"] is None
    assert session["pause_pending_seconds"] == 0.0
    assert session["state_durations_seconds"]["charging"] == 75.0
    assert session["state_durations_seconds"]["paused"] == 0.0

def test_stop_flushes_unconfirmed_pause_into_paused_duration(monkeypatch):
    import custom_components.ev_charge_tracker.coordinator as module

    now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)
    coordinator = _coordinator(now)
    session = coordinator.data["session"]
    session["pause_started_at"] = (now - timedelta(seconds=15)).isoformat()
    session["pause_pending_seconds"] = 15.0

    coordinator._stop_session(reason="cable_disconnected")

    assert session["state_durations_seconds"]["charging"] == 0.0
    assert session["state_durations_seconds"]["paused"] == 75.0
    assert session["pause_pending_seconds"] == 0.0
    assert session["normalized_state"] == "pending_finalization"


def test_restart_during_provisional_pause_preserves_and_flushes_pending_time_once(monkeypatch):
    import custom_components.ev_charge_tracker.coordinator as module

    before_restart = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    session = {
        "started_at": (before_restart - timedelta(minutes=20)).isoformat(),
        "ended_at": None,
        "status": "charging",
        "normalized_state": "charging",
        "pause_started_at": (before_restart - timedelta(seconds=15)).isoformat(),
        "pause_pending_seconds": 15.0,
        "state_last_accounted_at": (before_restart - timedelta(seconds=5)).isoformat(),
        "state_durations_seconds": {
            "charging": 1200.0, "paused": 0.0, "stop": 0.0,
        },
        "state_transitions": [],
    }
    after_restart = before_restart + timedelta(hours=2)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: after_restart)
    coordinator = _coordinator(
        after_restart, power="unavailable", charging="unavailable",
        cable="on", session=session,
    )

    # Missing telemetry after restart must preserve the provisional pause
    # rather than converting unknown values into a confirmed pause or charging.
    assert coordinator._update_normalized_session_state()
    restored = coordinator.data["session"]
    assert restored["normalized_state"] == "charging"
    assert restored["pause_pending_seconds"] == 135.0  # 15s saved + 120s bounded catch-up.
    assert restored["state_durations_seconds"] == {
        "charging": 1200.0, "paused": 0.0, "stop": 0.0,
    }
    assert restored["ended_at"] is None

    # A subsequent valid zero-power/off observation confirms the long pause as STOP
    # and transfers the provisional duration into the paused bucket exactly once.
    confirmation_at = after_restart + timedelta(seconds=10)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: confirmation_at)
    states = {
        "sensor.power": SimpleNamespace(
            state="0", last_reported=confirmation_at, last_updated=confirmation_at,
            attributes={"unit_of_measurement": "kW"},
        ),
        "binary_sensor.charging": SimpleNamespace(
            state="off", last_reported=confirmation_at, last_updated=confirmation_at,
            attributes={},
        ),
        "binary_sensor.cable": SimpleNamespace(
            state="on", last_reported=confirmation_at, last_updated=confirmation_at,
            attributes={},
        ),
    }
    coordinator.hass.states.get = lambda entity_id: states.get(entity_id)

    assert coordinator._update_normalized_session_state()
    assert restored["normalized_state"] == "stop"
    assert restored["pause_pending_seconds"] == 0.0
    assert restored["state_durations_seconds"]["paused"] == 145.0
    assert restored["state_durations_seconds"]["charging"] == 1200.0

    # Repeated coordinator refreshes cannot account the same pending interval twice.
    assert not coordinator._update_normalized_session_state()
    assert restored["state_durations_seconds"]["paused"] == 145.0



def test_persisted_session_payload_keeps_provisional_pause_fields(monkeypatch):
    """The Store writes the complete coordinator payload, including pause recovery anchors."""
    import asyncio
    import json
    from unittest.mock import AsyncMock

    now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    session = {
        "started_at": (now - timedelta(minutes=20)).isoformat(),
        "ended_at": None,
        "status": "charging",
        "normalized_state": "charging",
        "pause_started_at": (now - timedelta(seconds=15)).isoformat(),
        "pause_pending_seconds": 15.0,
        "state_last_accounted_at": (now - timedelta(seconds=5)).isoformat(),
        "state_durations_seconds": {
            "charging": 1200.0, "paused": 0.0, "stop": 0.0,
        },
        "state_transitions": [],
    }
    coordinator = object.__new__(EVChargeCoordinator)
    coordinator.data = {"status": "charging", "session": session, "history": []}
    coordinator.store = SimpleNamespace(async_save=AsyncMock())

    asyncio.run(coordinator._async_save())

    coordinator.store.async_save.assert_awaited_once()
    saved_payload = coordinator.store.async_save.await_args.args[0]
    # Home Assistant Store persists this whole dict as JSON. Round-tripping
    # verifies that the provisional timer and accounting anchor survive.
    restored_payload = json.loads(json.dumps(saved_payload))
    restored = restored_payload["session"]
    assert restored["pause_started_at"] == session["pause_started_at"]
    assert restored["pause_pending_seconds"] == 15.0
    assert restored["state_last_accounted_at"] == session["state_last_accounted_at"]
    assert restored["state_durations_seconds"] == {
        "charging": 1200.0, "paused": 0.0, "stop": 0.0,
    }
    assert restored["normalized_state"] == "charging"
    assert restored["ended_at"] is None


@pytest.mark.asyncio
async def test_async_setup_restores_provisional_pause_from_store_without_losing_fields(monkeypatch):
    """A real coordinator startup must load and retain the provisional pause payload."""
    import custom_components.ev_charge_tracker.coordinator as module

    now = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    started = now - timedelta(minutes=25)
    pause_started = now - timedelta(seconds=20)
    last_accounted = now - timedelta(seconds=5)
    session = {
        "started_at": started.isoformat(),
        "ended_at": None,
        "status": "charging",
        "normalized_state": "charging",
        "pause_started_at": pause_started.isoformat(),
        "pause_pending_seconds": 15.0,
        "state_last_accounted_at": last_accounted.isoformat(),
        "state_durations_seconds": {
            "charging": 1200.0,
            "paused": 0.0,
            "stop": 0.0,
        },
        "state_transitions": [],
        "location_type": "domestic",
    }
    payload = {
        "status": "charging",
        "session": session,
        "latest": None,
        "history": [],
        "diagnostic": "",
    }

    coordinator = object.__new__(EVChargeCoordinator)
    coordinator.config = {
        CONF_CHARGING_ENTITY: "binary_sensor.charging",
        "energy_entity": "sensor.energy",
        "finalization": "manual",
    }
    coordinator.data = {
        "status": "idle",
        "session": None,
        "latest": None,
        "history": [],
        "diagnostic": "",
    }
    coordinator.store = SimpleNamespace(
        async_load=AsyncMock(return_value=payload),
        async_save=AsyncMock(),
    )
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(
            get=lambda entity_id: SimpleNamespace(
                state="on" if entity_id == "binary_sensor.charging" else "10",
                attributes={"unit_of_measurement": "kWh"},
                last_updated=now,
                last_reported=now,
            )
        )
    )
    coordinator._unsub = []
    coordinator.entry = SimpleNamespace(entry_id="restore-test")

    monkeypatch.setattr(module, "dt_util", SimpleNamespace(utcnow=lambda: now))
    monkeypatch.setattr(module, "async_track_state_change_event", lambda *args: lambda: None)
    monkeypatch.setattr(module, "async_track_state_report_event", lambda *args: lambda: None)

    with (
        patch.object(coordinator, "_refresh_battery_health"),
        patch.object(coordinator, "_refresh_vampire_drain"),
        patch.object(coordinator, "_reconcile_source_diagnostics", return_value=False),
        patch.object(coordinator, "_reconcile_charging_state"),
        patch.object(coordinator, "_charging_observations", return_value=["on"]),
        patch.object(coordinator, "_try_finalize"),
        patch.object(coordinator, "_refresh_source_diagnostic"),
        patch.object(coordinator, "_capture_initial_tariff_prices"),
    ):
        await coordinator.async_setup()

    restored = coordinator.data["session"]
    assert restored is not None
    assert restored["normalized_state"] == "charging"
    assert restored["pause_started_at"] == pause_started.isoformat()
    assert restored["pause_pending_seconds"] == 15.0
    assert restored["state_last_accounted_at"] == last_accounted.isoformat()
    assert restored["state_durations_seconds"] == {
        "charging": 1200.0,
        "paused": 0.0,
        "stop": 0.0,
    }
    assert restored["ended_at"] is None


@pytest.mark.parametrize(
    "stale_entity",
    ["binary_sensor.charging", "binary_sensor.cable"],
)
def test_stale_domestic_off_flags_are_unknown_not_pause_or_stop(
    monkeypatch, stale_entity
):
    """An old OFF report must not create a false pause or STOP transition."""
    import custom_components.ev_charge_tracker.coordinator as module

    now = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)
    coordinator = _coordinator(now, power="unavailable")
    session = coordinator.data["session"]
    session["state_last_accounted_at"] = (now - timedelta(seconds=10)).isoformat()

    stale = SimpleNamespace(
        state="off",
        last_reported=now - timedelta(seconds=181),
        last_updated=now - timedelta(seconds=181),
        attributes={},
    )
    fresh = SimpleNamespace(
        state="on", last_reported=now, last_updated=now, attributes={}
    )
    states = {
        "sensor.power": SimpleNamespace(
            state="unavailable", last_reported=now, last_updated=now,
            attributes={"unit_of_measurement": "kW"},
        ),
        "binary_sensor.charging": fresh if stale_entity != "binary_sensor.charging" else stale,
        "binary_sensor.cable": fresh if stale_entity != "binary_sensor.cable" else stale,
    }
    coordinator.hass.states.get = lambda entity_id: states.get(entity_id)

    assert coordinator._update_normalized_session_state()
    assert session["normalized_state"] == "charging"
    assert session.get("pause_started_at") is None
    assert session["ended_at"] is None
    assert not session["state_transitions"]


def test_stale_public_off_flags_are_unknown_in_normalized_timeline(monkeypatch):
    """Public charging and cable OFF reports older than 180s cannot alter state."""
    import custom_components.ev_charge_tracker.coordinator as module
    from custom_components.ev_charge_tracker.const import (
        CONF_PUBLIC_CHARGING_ENTITY,
        CONF_PUBLIC_AC_CABLE_ENTITY,
        CONF_PUBLIC_DC_CABLE_ENTITY,
        CONF_PUBLIC_POWER_ENTITY,
    )

    now = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: now)
    coordinator = _coordinator(now, power="unavailable")
    coordinator.config.update({
        CONF_PUBLIC_CHARGING_ENTITY: "binary_sensor.public_charging",
        CONF_PUBLIC_AC_CABLE_ENTITY: "sensor.public_ac_cable",
        CONF_PUBLIC_DC_CABLE_ENTITY: "sensor.public_dc_cable",
        CONF_PUBLIC_POWER_ENTITY: "sensor.public_power",
    })
    session = coordinator.data["session"]
    session["location_type"] = "public"
    session["state_last_accounted_at"] = (now - timedelta(seconds=10)).isoformat()

    stale_off = lambda: SimpleNamespace(
        state="off",
        last_reported=now - timedelta(seconds=181),
        last_updated=now - timedelta(seconds=181),
        attributes={},
    )
    states = {
        "sensor.public_power": SimpleNamespace(
            state="unavailable", last_reported=now, last_updated=now,
            attributes={"unit_of_measurement": "kW"},
        ),
        "binary_sensor.public_charging": stale_off(),
        "sensor.public_ac_cable": stale_off(),
        "sensor.public_dc_cable": stale_off(),
    }
    coordinator.hass.states.get = lambda entity_id: states.get(entity_id)

    assert coordinator._update_normalized_session_state()
    assert session["normalized_state"] == "charging"
    assert session.get("pause_started_at") is None
    assert session["ended_at"] is None
    assert not session["state_transitions"]


def test_binary_only_charger_can_resume_without_counting_a_confirmed_pause(monkeypatch):
    from custom_components.ev_charge_tracker.sensor import _duration_minutes
    import custom_components.ev_charge_tracker.coordinator as module

    start = datetime(2026, 12, 31, 7, 0, tzinfo=timezone.utc)
    now = start + timedelta(seconds=60)
    c = _coordinator(now, power="unavailable", charging="off")
    c.config.pop(CONF_POWER_ENTITY)
    session = c.data["session"]
    session["started_at"] = start.isoformat()
    def observe(at, charging):
        monkeypatch.setattr(module.dt_util,"utcnow",lambda:at)
        states = {
            "binary_sensor.charging":SimpleNamespace(state=charging,last_reported=at,last_updated=at,attributes={}),
            "binary_sensor.cable":SimpleNamespace(state="on",last_reported=at,last_updated=at,attributes={}),
        }
        c.hass.states.get=states.get
        c._update_normalized_session_state()
    observe(now,"off")
    observe(now+timedelta(seconds=30),"off")
    assert session["normalized_state"] == "paused"
    assert _duration_minutes(session,now+timedelta(seconds=30)) == 1
    observe(now+timedelta(seconds=60),"on")
    assert session["normalized_state"] == "charging"
    assert session["pause_started_at"] is None
    observe(now+timedelta(seconds=120),"on")
    assert _duration_minutes(session,now+timedelta(seconds=120)) == 2
    assert session["state_durations_seconds"]["paused"] == 60
