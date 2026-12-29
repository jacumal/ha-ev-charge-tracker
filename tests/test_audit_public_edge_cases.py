from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
import pytest
from test_public_coordinator_lifecycle import _coordinator, _state

@pytest.mark.asyncio
async def test_public_start_retries_when_previous_domestic_session_finishes(monkeypatch):
    now = [datetime(2026, 12, 27, 11, 0, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    record = {"location_type": "domestic", "started_at": (now[0] - timedelta(hours=5)).isoformat(), "ended_at": (now[0] - timedelta(hours=1)).isoformat(), "status": "pending_finalization", "energy_kwh": 20}
    c.data["session"] = record
    assert not c._handle_public_state_change("binary_sensor.car_charging", c._test_states["binary_sensor.car_charging"])
    # The outgoing domestic session is finalized, without another vehicle event.
    def finalize():
        c.data["history"] = [record]
        c.data["latest"] = record
        c.data["session"] = None
        c.data["status"] = "idle"
    c._try_finalize = finalize
    for name in ("_capture_soc_observation", "_capture_curve_sample", "_capture_vampire_drain_observation", "_reconcile_source_diagnostics", "_update_normalized_session_state"):
        setattr(c, name, lambda: False)
    c._refresh_energy_efficiency = lambda: None
    c._async_check_vampire_drain_alert = AsyncMock(return_value=False)
    c._async_save = AsyncMock()
    await c._async_update_data()
    assert c.data["session"] is not None
    assert c.data["session"]["location_type"] == "public"
    assert len(c.data["history"]) == 1
    assert c.data["history"][0] is record


def test_first_fresh_power_report_is_not_lost_before_charge_flag(monkeypatch):
    now = [datetime(2026, 12, 27, 10, 58, 38, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    # As in a single OTA batch, power can arrive before the charging flag.
    c._test_states["binary_sensor.car_charging"] = _state("off", now[0])
    c._test_states["sensor.car_dc_cable"] = _state("on", now[0])
    power = _state("128.4", now[0], "kW")
    c._test_states["sensor.car_power"] = power
    assert not c._handle_public_state_change("sensor.car_power", power)
    charging = _state("on", now[0])
    c._test_states["binary_sensor.car_charging"] = charging
    assert c._handle_public_state_change("binary_sensor.car_charging", charging)
    session = c.data["session"]
    now[0] += timedelta(minutes=5)
    next_power = _state("128.4", now[0], "kW")
    c._test_states["sensor.car_power"] = next_power
    assert c._handle_public_state_change("sensor.car_power", next_power)
    assert session["public_energy_kwh"] == pytest.approx(10.7)



def test_stale_initial_power_is_not_used_as_start_baseline(monkeypatch):
    now = [datetime(2026, 12, 27, 10, 58, 38, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    c._test_states["sensor.car_power"] = _state("128.4", now[0] - timedelta(minutes=2), "kW")
    assert c._handle_public_state_change("binary_sensor.car_charging", c._test_states["binary_sensor.car_charging"])
    session = c.data["session"]
    assert "public_last_power_at" not in session
    assert session["energy_valid"] is False
    assert session["public_energy_kwh"] == 0


@pytest.mark.asyncio
async def test_public_periodic_reconciliation_never_replaces_pending_domestic(monkeypatch):
    now = [datetime(2026, 12, 28, 17, 51, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    record = {"location_type": "domestic", "started_at": (now[0] - timedelta(hours=5)).isoformat(), "ended_at": (now[0] - timedelta(hours=1)).isoformat(), "status": "pending_finalization", "energy_kwh": 20}
    c.data["session"] = record
    assert not c._reconcile_public_start()
    assert c.data["session"] is record
    assert c.data["history"] == []


@pytest.mark.asyncio
async def test_idle_public_start_is_reconciled_without_domestic_path(monkeypatch):
    now = [datetime(2026, 12, 28, 17, 51, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    c._async_save = AsyncMock()
    def fail():
        raise AssertionError("Domestic measurement path must not run after public start")
    c._capture_soc_observation = fail
    c._capture_curve_sample = fail
    c._capture_vampire_drain_observation = fail
    c._try_finalize = fail
    c._refresh_energy_efficiency = fail
    c._async_check_vampire_drain_alert = fail
    await c._async_update_data()
    assert c.data["session"]["location_type"] == "public"
    c._async_save.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["manual", "immediate", "odometer"])
async def test_restart_prefers_explicit_public_snapshot_over_domestic_secondary_flag(monkeypatch, strategy):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from custom_components.ev_charge_tracker import coordinator as module
    from custom_components.ev_charge_tracker.const import CONF_CHARGING_CONFIRM_ENTITY, CONF_ENERGY_ENTITY, CONF_FINALIZATION
    now = [datetime(2026, 12, 28, 17, 51, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    c.config.update({CONF_FINALIZATION: strategy, CONF_CHARGING_CONFIRM_ENTITY: "binary_sensor.car_charging", CONF_ENERGY_ENTITY: "sensor.wallbox_energy"})
    c._test_states["sensor.wallbox_energy"] = _state("0", now[0], "kWh")
    c.store = SimpleNamespace(async_load=AsyncMock(return_value={"status": "idle", "session": None, "latest": None, "history": [], "diagnostic": ""}))
    c._unsub = []
    c._async_save = AsyncMock()
    c._refresh_battery_health = Mock()
    c._refresh_vampire_drain = Mock()
    c._try_finalize = Mock()
    monkeypatch.setattr(module, "async_track_state_change_event", lambda *a: lambda: None)
    monkeypatch.setattr(module, "async_track_state_report_event", lambda *a: lambda: None)
    await c.async_setup()
    assert c.data["session"]["location_type"] == "public"
    assert c.data["session"]["charging_type"] == "ac"
    assert c.data["status"] == "charging"


def test_public_energy_sensor_is_unknown_until_a_measured_interval():
    from types import SimpleNamespace
    from custom_components.ev_charge_tracker.sensor import EVChargeEnergySensor
    sensor = object.__new__(EVChargeEnergySensor)
    sensor._unit = "kWh"
    session = {"location_type": "public", "energy_kwh": 0.0, "energy_valid": False}
    sensor.coordinator = SimpleNamespace(data={"session": session, "latest": None})
    assert sensor.native_value is None
    session.update(energy_valid=True, energy_kwh=10.7)
    assert sensor.native_value == pytest.approx(10.7)
    session.update(location_type="domestic", energy_valid=False, energy_kwh=0)
    assert sensor.native_value == 0


def test_restored_public_ota_accumulator_repopulates_generic_energy_without_double_count(monkeypatch):
    now = [datetime(2026, 12, 28, 17, 51, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    session = {"location_type": "public", "energy_kwh": 0, "energy_valid": False, "public_energy_kwh": 10.7, "public_covered_seconds": 300}
    assert c._refresh_public_live_telemetry(session)
    assert session["energy_kwh"] == pytest.approx(10.7)
    assert session["energy_valid"] is True
    assert session["public_energy_kwh"] == pytest.approx(10.7)
    assert not c._refresh_public_live_telemetry(session)
