"""Public charge curves use independently configured, timestamped vehicle observations."""
from datetime import datetime, timedelta, timezone
from copy import deepcopy
import pytest
from test_public_coordinator_lifecycle import _coordinator, _state
from custom_components.ev_charge_tracker.const import CONF_SOC_ENTITY, CONF_POWER_ENTITY, CONF_RANGE_ENTITY
from custom_components.ev_charge_tracker.sensor import EVChargeSocIncreaseSensor, EVChargeSocRateSensor, EVChargeRangeRateSensor


def _sensor(cls, coordinator):
    sensor = object.__new__(cls)
    sensor.coordinator = coordinator
    return sensor


def _publish(c, now, observations, trigger):
    for entity, value, unit in observations:
        c._test_states[entity] = _state(value, now[0], unit)
    return c._handle_public_state_change(trigger, c._test_states[trigger])


@pytest.mark.parametrize("dc,power,socs,ranges", [
    (False, 9.6, (20, 21, 22), (100, 105, 110)),
    (True, 128.4, (20, 32, 44), (100, 160, 220)),
])
def test_public_ac_dc_curve_live_rate_and_final_history(monkeypatch, dc, power, socs, ranges):
    now = [datetime(2026, 12, 27, 10, 58, 38, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    c.config.update({CONF_SOC_ENTITY: "sensor.home_soc", CONF_POWER_ENTITY: "sensor.home_power", CONF_RANGE_ENTITY: "sensor.home_range"})
    c._test_states.update({"sensor.home_soc": _state("99", now[0], "%"), "sensor.home_power": _state("4.5", now[0], "kW"), "sensor.home_range": _state("999", now[0], "km")})
    # The general cable remains ON for both AC and DC, as for a real public charge.
    observations = [("sensor.car_ac_cable", "on", None), ("sensor.car_dc_cable", "on" if dc else "off", None),
                    ("sensor.car_power", power * 1000, "W"), ("sensor.car_soc", socs[0], "%"),
                    ("sensor.car_range", ranges[0], "km"), ("sensor.car_cltc", 150, "km")]
    assert _publish(c, now, observations, "binary_sensor.car_charging")
    session = c.data["session"]
    first = session["curve_samples"][0]
    assert first["soc_pct"] == socs[0]
    assert first["power_kw"] == pytest.approx(power)
    assert first["range_km"] == ranges[0]
    assert first["range_cltc_km"] == 150
    assert "energy_kwh" not in first  # power baseline is not a measured interval
    for n in (1, 2):
        now[0] += timedelta(minutes=5)
        report = [("sensor.car_power", power * 1000, "W"), ("sensor.car_soc", socs[n], "%"),
                  ("sensor.car_range", ranges[n], "km"), ("sensor.car_cltc", 150 + 5*n, "km"),
                  ("binary_sensor.car_charging", "on", None), ("sensor.car_ac_cable", "on", None),
                  ("sensor.car_dc_cable", "on" if dc else "off", None)]
        assert _publish(c, now, report, "sensor.car_power")
    assert len(session["curve_samples"]) == 3
    assert all(sample["power_kw"] == pytest.approx(power) for sample in session["curve_samples"])
    last = session["curve_samples"][-1]
    assert last["energy_kwh"] == pytest.approx(power / 6, abs=.0001)
    assert last["soc_pct"] == socs[2]
    assert last["soc_at"] == now[0].isoformat()
    assert last["power_at"] == now[0].isoformat()
    assert last["energy_at"] == now[0].isoformat()
    assert session["soc_start"] == socs[0]
    assert session["soc_end"] is None
    assert _sensor(EVChargeSocIncreaseSensor,c).native_value == pytest.approx(socs[2]-socs[0])
    assert _sensor(EVChargeSocRateSensor,c).native_value == pytest.approx((socs[2]-socs[0])*6)
    assert _sensor(EVChargeRangeRateSensor,c).native_value == pytest.approx((ranges[2]-ranges[0])*6)
    # Disconnect and consolidate once, preserving the curve and final SOC.
    now[0] += timedelta(minutes=1)
    assert _publish(c, now, [("binary_sensor.car_charging","off",None),("sensor.car_ac_cable","off",None),
        ("sensor.car_dc_cable","off",None),("sensor.car_power",0,"kW"),("sensor.car_soc",socs[2]+1,"%")], "binary_sensor.car_charging")
    now[0] += timedelta(seconds=31)
    assert c._check_public_stop_timeout()
    record = c.data["latest"]
    assert record["charging_type"] == ("dc" if dc else "ac")
    assert record["soc_end"] == socs[2]+1
    assert record["curve_samples"][0]["soc_pct"] == socs[0]
    assert record["curve_samples"][-1]["soc_pct"] == socs[2]+1
    assert len(c.data["history"]) == 1
    assert c.data["history"][0]["curve_samples"] == record["curve_samples"]


def test_public_curves_do_not_duplicate_reports_or_substitute_invalid_telemetry(monkeypatch):
    now = [datetime(2026, 12, 28, 17, 51, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    assert c._handle_public_state_change("binary_sensor.car_charging",c._test_states["binary_sensor.car_charging"])
    session = c.data["session"]
    original = deepcopy(session["curve_samples"])
    now[0] += timedelta(minutes=2)
    c._refresh_public_live_telemetry(session)
    assert not c._capture_public_curve_sample(session)
    assert session["curve_samples"] == original
    now[0] += timedelta(minutes=10)
    c._test_states["sensor.car_soc"] = _state("unknown",now[0],"%")
    c._test_states["sensor.car_power"] = _state("unavailable",now[0],"kW")
    c._test_states["sensor.car_range"] = _state("99",now[0],"invalid")
    c._refresh_public_live_telemetry(session)
    assert c._capture_public_curve_sample(session)
    assert session["curve_samples"][-1].get("gap") is True
    assert session["public_live_soc_pct"] is None
    assert session["public_live_power_kw"] is None
    assert session["public_live_range_km"] is None
    assert _sensor(EVChargeSocIncreaseSensor,c).native_value is None
    assert _sensor(EVChargeSocRateSensor,c).native_value is None
    assert session["soc_start"] == 40


def test_public_resume_and_restart_preserve_old_curve_but_reset_rate_window(monkeypatch):
    now = [datetime(2026, 12, 28, 17, 51, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    assert c._handle_public_state_change("binary_sensor.car_charging", c._test_states["binary_sensor.car_charging"])
    session = c.data["session"]
    for n in (1,2):
        now[0] += timedelta(minutes=5)
        assert _publish(c,now,[("sensor.car_soc",40+n*2,"%"),("sensor.car_power",12,"kW"),("binary_sensor.car_charging","on",None)],"sensor.car_soc")
    assert _sensor(EVChargeSocRateSensor,c).native_value == 24
    now[0] += timedelta(minutes=1)
    assert _publish(c,now,[("binary_sensor.car_charging","off",None),("sensor.car_power",0,"kW")],"binary_sensor.car_charging")
    assert session["status"] == "paused"
    assert _sensor(EVChargeSocRateSensor,c).native_value is None
    now[0] += timedelta(minutes=2)
    assert _publish(c,now,[("binary_sensor.car_charging","on",None),("sensor.car_power",12,"kW")],"binary_sensor.car_charging")
    assert session["public_curve_segment"] == 1
    assert _sensor(EVChargeSocRateSensor,c).native_value is None
    assert session["curve_samples"][0]["soc_pct"] == 40
    assert "soc_pct" not in session["curve_samples"][-1]  # old report belongs to prior segment
    before = len(session["curve_samples"])
    c._advance_public_curve_segment(session)
    assert session["public_curve_segment"] == 2
    c._refresh_public_live_telemetry(session)
    assert c._capture_public_curve_sample(session)
    assert len(session["curve_samples"]) == before+1
    assert _sensor(EVChargeSocRateSensor,c).native_value is None


def test_public_range_conversion_and_bounded_curve(monkeypatch):
    now = [datetime(2026, 12, 28, 17, 51, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    c._test_states["sensor.car_range"] = _state("100",now[0],"mi")
    assert c._handle_public_state_change("binary_sensor.car_charging",c._test_states["binary_sensor.car_charging"])
    session = c.data["session"]
    assert session["curve_samples"][0]["range_km"] == pytest.approx(160.93)
    session["curve_samples"] *= 1500
    now[0] += timedelta(minutes=1)
    assert _publish(c,now,[("sensor.car_soc",41,"%")],"sensor.car_soc")
    assert len(session["curve_samples"]) == 1500
    assert session["curve_samples"][-1]["soc_pct"] == 41


def test_old_public_values_are_display_only_and_invalid_values_are_cleared(monkeypatch):
    now = [datetime(2026, 12, 28, 17, 51, tzinfo=timezone.utc)]
    c = _coordinator(monkeypatch, now)
    c._test_states["sensor.car_soc"] = _state("40", now[0], "%")
    c._test_states["sensor.car_range"] = _state("160", now[0], "km")
    assert c._handle_public_state_change("binary_sensor.car_charging", c._test_states["binary_sensor.car_charging"])
    session = c.data["session"]
    observed = now[0].isoformat()
    now[0] += timedelta(minutes=45)
    c._refresh_public_live_telemetry(session)
    assert session["public_live_soc_pct"] is None
    assert session["public_live_range_km"] is None
    assert session["public_display_soc_pct"] == 40
    assert session["public_display_soc_at"] == observed
    assert session["public_display_range_km"] == 160
    assert session["public_display_range_at"] == observed
    assert _sensor(EVChargeSocIncreaseSensor, c).native_value is None
    c._capture_public_curve_sample(session)
    assert "soc_pct" not in session["curve_samples"][-1]
    assert "range_km" not in session["curve_samples"][-1]
    assert session["soc_start"] == 40 and session["soc_end"] is None
    c._test_states["sensor.car_soc"] = _state("unavailable", now[0], "%")
    c._test_states["sensor.car_range"] = _state("unknown", now[0], "km")
    c._refresh_public_live_telemetry(session)
    assert session["public_display_soc_pct"] is None
    assert session["public_display_range_km"] is None
