"""Functional HA Core state-bus simulations: public DC, public AC and home AC.

Use deliberately unrelated entity naming schemes, units and optional sources so no
vehicle or charger model can be required by the runtime. No real device is accessed.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path
from datetime import datetime, timedelta, timezone
from types import MappingProxyType

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.ev_charge_tracker import const as C
from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.sensor import (
    EVChargeEnergySensor, EVChargeStatusSensor, EVChargeSocStartSensor,
    EVChargeSocEndSensor, EVChargeSocIncreaseSensor, EVChargeHistorySensor,
    EVChargeDurationSensor, EVChargeCostSensor, EVChargeSocRateSensor,
    EVChargeRangeRateSensor,
)


def _mapping(other=False):
    roles = ("charging", "cable", "energy", "power", "car_charging", "car_cable", "car_dc_cable", "car_power", "soc", "range", "cltc", "odometer", "voltage", "current", "parked", "target")
    domains = ("binary_sensor", "binary_sensor", "sensor", "sensor", "binary_sensor", "binary_sensor", "binary_sensor", "sensor", "sensor", "sensor", "sensor", "sensor", "sensor", "sensor", "binary_sensor", "sensor")
    if other:
        return {role: f"{domain}.source_{index:02d}_unrelated" for index,(role,domain) in enumerate(zip(roles,domains,strict=True))}
    return {role: f"{domain}.simulated_{role}" for role,domain in zip(roles,domains,strict=True)}


async def _make_hass(tmp_path, monkeypatch, other, public_meter=False, bms=False):
    now = [datetime(2026, 12, 27, 11, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(dt_util, "utcnow", lambda: now[0])
    hass = HomeAssistant(str(tmp_path))
    m = _mapping(other)
    m["bms"] = "sensor.test_bms_health_unrelated"
    m["public_meter"] = "sensor.optional_external_meter" if other else "sensor.public_charger_counter"
    config = {
        C.CONF_VEHICLE_NAME: "Different vehicle" if other else "Reference EV",
        C.CONF_CHARGER_NAME: "Other charger" if other else "Reference wallbox",
        C.CONF_CHARGING_ENTITY:m["charging"], C.CONF_PLUGGED_ENTITY:m["cable"],
        C.CONF_ENERGY_ENTITY:m["energy"], C.CONF_POWER_ENTITY:m["power"],
        C.CONF_ENERGY_MODE:C.ENERGY_MODE_CUMULATIVE if other else C.ENERGY_MODE_SESSION,
        C.CONF_SOC_ENTITY:m["soc"], C.CONF_RANGE_ENTITY:m["range"], C.CONF_RANGE_CLTC_ENTITY:m["cltc"],
        C.CONF_ODOMETER_ENTITY:m["odometer"], C.CONF_ODOMETER_UNIT:"km",
        C.CONF_SOC_TARGET_ENTITY:m["target"], C.CONF_PARKED_ENTITY:m["parked"],
        C.CONF_PUBLIC_CHARGING_ENTITY:m["car_charging"], C.CONF_PUBLIC_AC_CABLE_ENTITY:m["car_cable"],
        C.CONF_PUBLIC_DC_CABLE_ENTITY:m["car_dc_cable"], C.CONF_PUBLIC_POWER_ENTITY:m["car_power"],
        C.CONF_PUBLIC_SOC_ENTITY:m["soc"], C.CONF_PUBLIC_RANGE_ENTITY:m["range"], C.CONF_PUBLIC_RANGE_CLTC_ENTITY:m["cltc"],
        C.CONF_PUBLIC_VOLTAGE_ENTITY:m["voltage"], C.CONF_PUBLIC_CURRENT_ENTITY:m["current"],
        C.CONF_FINALIZATION:C.FINALIZE_ODOMETER, C.CONF_PRICE_MODE:C.PRICE_MODE_MANUAL,
        C.CONF_PRICE:0.11, C.CONF_CURRENCY:"EUR", C.CONF_BATTERY_REFERENCE_CAPACITY_KWH:81.9,
    }
    if public_meter:
        config.update({C.CONF_PUBLIC_ENERGY_ENTITY:m["public_meter"], C.CONF_PUBLIC_ENERGY_MODE:C.ENERGY_MODE_CUMULATIVE})
    if bms:
        config[C.CONF_BMS_SOH_ENTITY] = m["bms"]
    entry = ConfigEntry(domain=C.DOMAIN, title="Simulation", data=config, options={}, source="user", version=1, minor_version=1, unique_id=None, discovery_keys=MappingProxyType({}), subentries_data=None)
    def set_state(role, value, unit=None):
        if other and unit == "kW": value, unit = float(value)*1000,"W"
        if other and unit == "kWh": value, unit = float(value)*1000,"Wh"
        if other and unit == "km": value, unit = float(value)/1.609344,"mi"
        if other and unit == "V": value, unit = float(value)*1000,"mV"
        if other and unit == "A": value, unit = float(value)*1000,"mA"
        attrs = {"unit_of_measurement":unit} if unit else {}
        hass.states.async_set(m[role],str(value),attrs,timestamp=now[0].timestamp())
    async def report(observations, seconds=0):
        now[0] += timedelta(seconds=seconds)
        for role, value, unit in observations: set_state(role,value,unit)
        await hass.async_block_till_done()
    await report([
        ("charging","off",None),("cable","off",None),("energy",100 if other else 0,"kWh"),("power",0,"kW"),
        ("car_charging","off",None),("car_cable","off",None),("car_dc_cable","off",None),("car_power",0,"kW"),
        ("soc",20,"%"),("range",100,"km"),("cltc",150,"km"),("odometer",10000,"km"),("voltage",0,"V"),("current",0,"A"),("parked","on",None),("target",80,"%"),
    ])
    if public_meter:
        await report([("public_meter",50,"kWh")])
    if bms:
        await report([("bms",97,"%")])
    coordinator = EVChargeCoordinator(hass,entry)
    await coordinator.async_setup()
    assert coordinator.data["session"] is None
    return hass,coordinator,entry,report,now


def _sensors(c,entry):
    return {cls.__name__:cls(c,entry) for cls in (EVChargeEnergySensor, EVChargeStatusSensor, EVChargeSocStartSensor, EVChargeSocEndSensor, EVChargeSocIncreaseSensor, EVChargeHistorySensor, EVChargeDurationSensor, EVChargeCostSensor, EVChargeSocRateSensor, EVChargeRangeRateSensor)}


@pytest.mark.asyncio
@pytest.mark.parametrize("other",[False,True],ids=["reference-roles","unrelated-names-units"])
@pytest.mark.parametrize("kind",["public_dc","public_ac","domestic_ac"])
async def test_real_ha_events_charge_matrix(tmp_path,monkeypatch,other,kind):
    hass,c,entry,report,now = await _make_hass(tmp_path,monkeypatch,other)
    sensors = _sensors(c,entry)
    def value(cls): return sensors[cls.__name__].native_value
    def snapshot(phase):
        # Feed the exact integration-published HA state and attributes to the card.
        # Python-only installs can still run the backend test; CI also has Node.
        if shutil.which("node") is None:
            return
        roles = {"charging":"charging","plugged":"cable","power":"power","current_soc":"soc","range":"range","odometer":"odometer","soc_target":"target","parked":"parked"}
        mapping = _mapping(other)
        entities = {key:mapping[role] for key,role in roles.items()}
        # Simulate both a legacy manually mapped card and an explicitly bound card.
        if other:
            entities.update({"profile_entry_id":entry.entry_id})
        states = {st.entity_id:st.as_dict() for st in hass.states.async_all()}
        for name,obj in sensors.items():
            key={"EVChargeEnergySensor":"energy","EVChargeStatusSensor":"status","EVChargeSocStartSensor":"soc_start","EVChargeSocEndSensor":"soc_end","EVChargeSocIncreaseSensor":"soc_increase","EVChargeHistorySensor":"history","EVChargeDurationSensor":"duration","EVChargeCostSensor":"cost","EVChargeSocRateSensor":"soc_rate","EVChargeRangeRateSensor":"range_rate"}[name]
            eid="sensor.ct_"+key
            entities[key]=eid
            attrs=dict(obj.extra_state_attributes or {})
            if key == "history":
                assert attrs["profile_entry_id"] == entry.entry_id
            if obj.native_unit_of_measurement: attrs["unit_of_measurement"]=obj.native_unit_of_measurement
            v=obj.native_value
            states[eid]={"state":str(v) if v is not None else "unknown","attributes":attrs}
        payload = json.dumps({"now":now[0].isoformat(),"kind":kind,"phase":phase,"entities":entities,"states":states},default=str)
        snapshot_dir = os.environ.get("CHARGETRACK_CARD_SNAPSHOTS")
        if snapshot_dir:
            destination = Path(snapshot_dir)
            destination.mkdir(parents=True, exist_ok=True)
            (destination / f"{kind}-{other}-{phase}.json").write_text(payload, encoding="utf-8")
        process = subprocess.run(
            ["node", str(Path(__file__).with_name("assert_functional_card.mjs"))],
            input=payload, text=True, capture_output=True, timeout=15, check=False,
        )
        assert process.returncode == 0, process.stdout + process.stderr

    async def tick():
        # The real coordinator refreshes every 15 seconds. Advance its clock
        # between OTA batches so coalesced curve observations see all reports.
        now[0] += timedelta(seconds=15)
        await c._async_update_data()
    try:
        if kind.startswith("public"):
            dc = kind.endswith("dc")
            power = 128.4 if dc else 9.6
            # Simulate V2C OFF held stable; unrelated charger charging/power/energy never used.
            now[0] += timedelta(hours=25)
            await report([("car_power",power,"kW"),("car_cable","on",None),("car_dc_cable","on" if dc else "off",None),
                          ("soc",20,"%"),("range",100,"km"),("cltc",150,"km"),("voltage",800 if dc else 230,"V"),("current",160.5 if dc else 41.7,"A"),("car_charging","on",None)])
            session = c.data["session"]
            assert session and session["location_type"] == "public"
            assert session["charging_type"] == ("dc" if dc else "ac")
            assert value(EVChargeStatusSensor) == "charging"
            assert value(EVChargeSocStartSensor)==20
            assert value(EVChargeSocEndSensor) is None
            assert value(EVChargeEnergySensor) is None
            snapshot("start")
            # Repeated identical power reports go through real HA EVENT_STATE_REPORTED.
            await tick()
            for i in (1,2):
                delta = (12 if dc else 0.8)*i
                await report([("car_power",power,"kW"),("car_charging","on",None),("car_cable","on",None),
                              ("car_dc_cable","on" if dc else "off",None),("soc",20+delta,"%"),
                              ("range",100+delta*5,"km"),("cltc",150+delta*7,"km"),
                              ("voltage",800 if dc else 230,"V"),("current",160.5 if dc else 41.7,"A")],285)
                await tick()
            assert value(EVChargeEnergySensor)==pytest.approx(power/6)
            assert value(EVChargeSocIncreaseSensor)==pytest.approx(24 if dc else 1.6)
            assert value(EVChargeSocRateSensor)==pytest.approx(144 if dc else 9.6)
            assert value(EVChargeRangeRateSensor)==pytest.approx(720 if dc else 48)
            assert session["public_live_power_kw"]==pytest.approx(power)
            assert session["public_live_range_km"]==pytest.approx(100+(24 if dc else 1.6)*5)
            assert session["public_live_range_cltc_km"]==pytest.approx(150+(24 if dc else 1.6)*7)
            assert session["public_live_soc_pct"]==pytest.approx(20+(24 if dc else 1.6))
            assert session["public_voltage_v"]==pytest.approx(800 if dc else 230)
            assert session["public_current_a"]==pytest.approx(160.5 if dc else 41.7)
            # User's public charger has no measured charger-side energy meter; cost/efficiency must not be invented.
            assert value(EVChargeCostSensor) is None
            snapshot("active")
            # Confirm a pause and resume with the same session identity.
            await report([("car_charging","off",None),("car_power",0,"kW")],60)
            await c._async_update_data()
            assert c.data["session"] is session
            assert session["public_vehicle_cable_connected"] is True
            now[0]+=timedelta(seconds=31)
            await c._async_update_data()
            assert c.data["status"]=="paused"
            snapshot("pause")
            await report([("car_charging","on",None),("car_power",power,"kW")],30)
            assert c.data["session"] is session
            await tick()
            snapshot("resume")
            # Unplug and consolidate after the stability window.
            final_soc=45 if dc else 21.8
            await report([("car_charging","off",None),("car_cable","off",None),("car_dc_cable","off",None),
                          ("car_power",0,"kW"),("soc",final_soc,"%"),("voltage",0,"V"),("current",0,"A")],60)
            now[0]+=timedelta(seconds=31)
            await c._async_update_data()
            assert c.data["session"] is None
            record=c.data["latest"]
            assert record["location_type"]=="public"
            assert record["charging_type"]==("dc" if dc else "ac")
            assert record["soc_start"]==20 and record["soc_end"]==final_soc
            assert record["energy_valid"] is True
            assert record["energy_source"] == "vehicle_ota_power_integration"
            assert value(EVChargeHistorySensor)==1
            assert value(EVChargeSocEndSensor)==final_soc
            assert record["curve_samples"][0]["soc_pct"]==20
            assert record["curve_samples"][-1]["soc_pct"]==final_soc
            assert record["categorized_energy_efficiency"]["status"]!="available"
            assert await c.async_set_public_session_cost(record["session_id"],4.25)
            assert c.data["latest"]["public_cost_eur"]==4.25
            snapshot("completed")
        else:
            baseline = 100 if other else 0
            # Home cable connected first, allowing classification even when both vehicle/DC general observers report.
            await report([("cable","on",None),("car_cable","on",None),("car_dc_cable","off",None),("energy",baseline,"kWh"),("power",4.5,"kW"),("car_power",4.2,"kW"),("car_charging","on",None),("charging","on",None)],60)
            session=c.data["session"]
            assert session and session["location_type"]=="domestic" and session["charging_type"]=="ac"
            assert value(EVChargeSocStartSensor)==20
            snapshot("start")
            await tick()
            for i in (1,2):
                await report([("energy",baseline+0.375*i,"kWh"),("power",4.5,"kW"),("soc",20+0.4*i,"%"),("range",100+5*i,"km"),("cltc",150+7*i,"km"),("car_power",4.2,"kW"),("charging","on",None),("cable","on",None),("car_charging","on",None),("car_cable","on",None)],285)
                await tick()
            assert value(EVChargeEnergySensor)==pytest.approx(.75)
            assert session["curve_samples"][-1]["power_kw"]==pytest.approx(4.5)
            assert value(EVChargeSocIncreaseSensor)==pytest.approx(0.8)
            snapshot("active")
            # Domestic physical disconnect + odometer increase consolidate the existing workflow.
            await report([("charging","off",None),("power",0,"kW"),("car_charging","off",None),("car_power",0,"kW"),("car_cable","off",None),("cable","off",None),("energy",baseline+.75,"kWh")],60)
            assert c.data["session"] is session
            await report([("odometer",10001,"km"),("parked","off",None)],60)
            assert c.data["session"] is None
            record=c.data["latest"]
            assert record["location_type"]=="domestic" and record["charging_type"]=="ac"
            assert record["energy_kwh"]==pytest.approx(.75)
            assert record["soc_start"]==20 and record["soc_end"]==pytest.approx(20.8)
            assert value(EVChargeHistorySensor)==1
            assert value(EVChargeSocEndSensor)==pytest.approx(20.8)
            assert value(EVChargeCostSensor)==pytest.approx(.08,abs=.01)
            assert record["energy_input_method"]==("domestic_charger_cumulative_counter" if other else "domestic_charger_session_counter")
            assert record["categorized_energy_efficiency"]["status"]=="available"
            assert record["categorized_energy_efficiency"]["efficiency_pct"]==pytest.approx(87.36, abs=.05)
            snapshot("completed")
        # All three paths must survive storage; no double session on later identical OFF report.
        await c.async_shutdown()
        persisted=await c.store.async_load()
        assert len(persisted["history"])==1
        assert persisted["latest"]["session_id"]==record["session_id"]
        assert persisted["session"] is None
        print(f"{kind} alternate={other}: energy={record['energy_kwh']:.4f} kWh, SOC={record['soc_start']}→{record['soc_end']}, samples={len(record.get('curve_samples',[]))}, history=1")
    finally:
        await c.async_shutdown()
        await hass.async_stop(force=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("dc", [False, True], ids=["ac-meter", "dc-meter"])
async def test_optional_public_charger_meter_is_independent_from_vehicle_energy(tmp_path, monkeypatch, dc):
    hass,c,entry,report,now = await _make_hass(tmp_path,monkeypatch,True,public_meter=True)
    try:
        power=128.4 if dc else 9.6
        measured=22.0 if dc else 1.8
        final_soc=45 if dc else 22
        now[0]+=timedelta(hours=1)
        await report([("public_meter",50,"kWh"),("car_power",power,"kW"),("car_charging","on",None),("car_cable","on",None),("car_dc_cable","on" if dc else "off",None),("soc",20,"%")])
        assert c.data["session"]["location_type"]=="public"
        await report([("public_meter",50+measured/2,"kWh"),("car_power",power,"kW"),("car_charging","on",None),("soc",(20+final_soc)/2,"%"),("car_cable","on",None),("car_dc_cable","on" if dc else "off",None)],300)
        await report([("public_meter",50+measured,"kWh"),("car_power",power,"kW"),("car_charging","on",None),("soc",final_soc,"%"),("car_cable","on",None),("car_dc_cable","on" if dc else "off",None)],300)
        await report([("public_meter",50+measured,"kWh"),("car_charging","off",None),("car_cable","off",None),("car_dc_cable","off",None),("car_power",0,"kW")],60)
        now[0]+=timedelta(seconds=31)
        await c._async_update_data()
        record=c.data["latest"]
        assert record["energy_kwh"]==pytest.approx(power/6)
        assert record["energy_input_kwh"]==pytest.approx(measured)
        assert record["energy_measurement_point"]==("public_dc_output" if dc else "public_ac_output")
        assert record["categorized_energy_efficiency"]["status"]=="available"
        assert record["categorized_energy_efficiency"]["efficiency_pct"]==pytest.approx(81.9*(final_soc-20)/measured,abs=.05)
        assert await c.async_set_public_session_cost(record["session_id"],4.25)
        analytics=EVChargeHistorySensor(c,entry).extra_state_attributes["charging_analytics"]["charging_breakdown"]["public"]
        assert analytics["average_cost_per_kwh_eur"]==pytest.approx(4.25/measured,abs=.001)
    finally:
        await c.async_shutdown()
        await hass.async_stop(force=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("delay,expected",[(0,20),(15,None)],ids=["same-ota-batch","too-late-to-infer-start"])
async def test_public_initial_soc_only_repaired_during_same_ota_batch(tmp_path,monkeypatch,delay,expected):
    hass,c,entry,report,now = await _make_hass(tmp_path,monkeypatch,False)
    try:
        now[0]+=timedelta(hours=1)
        await report([("car_power",128.4,"kW"),("car_charging","on",None),("car_cable","on",None),("car_dc_cable","on",None)])
        session=c.data["session"]
        assert session["soc_start"] is None
        # Same numeric SOC means EVENT_STATE_REPORTED, not state_changed.
        await report([("soc",20,"%")],delay)
        assert session["soc_start"]==expected
        assert session["public_soc_start"]==expected
        assert session["public_soc_last"]==20
        await report([("soc",30,"%")],300)
        assert session["soc_start"]==expected  # immutable after the starting batch
    finally:
        await c.async_shutdown()
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_optional_public_refresh_uses_one_stale_sensor_and_existing_coordinator_tick(tmp_path, monkeypatch):
    hass,c,entry,report,now = await _make_hass(tmp_path,monkeypatch,False)
    from types import SimpleNamespace
    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    # The lightweight event-bus fixture does not initialize device registries.
    monkeypatch.setattr(coordinator_module.er,"async_get",lambda _hass: SimpleNamespace(async_get=lambda _entity:None))
    mapping = _mapping()
    import asyncio
    calls = []
    started=asyncio.Event()
    release=asyncio.Event()
    async def refresh(service_call):
        calls.append(service_call.data["entity_id"])
        started.set()
        await release.wait()
        # A provider may update its shared coordinator from one request.
        hass.states.async_set(mapping["soc"],"83",{"unit_of_measurement":"%"},timestamp=now[0].timestamp())
        hass.states.async_set(mapping["car_power"],"33.27",{"unit_of_measurement":"kW"},timestamp=now[0].timestamp())
    hass.services.async_register("homeassistant","update_entity",refresh)
    try:
        # Even with stale sources the default does not request anything.
        await report([("soc",73,"%"),("car_power",43.57,"kW"),("car_charging","on",None),("car_cable","on",None),("car_dc_cable","on",None)])
        now[0]+=timedelta(minutes=4)
        await c._async_update_data()
        assert calls == []
        c.config[C.CONF_PUBLIC_REFRESH_ENABLED] = True
        c.config[C.CONF_PUBLIC_REFRESH_INTERVAL_MIN] = 3
        await c._async_update_data()
        task = c._public_refresh_task
        assert task is not None
        await asyncio.wait_for(started.wait(),5)
        await c._async_update_data()
        assert c._public_refresh_task is task and len(calls)==1
        release.set()
        await task
        await hass.async_block_till_done()
        assert calls == [mapping["car_power"]]
        assert c.data["session"]["public_live_soc_pct"] == 83
        assert c.data["session"]["public_live_power_kw"] == 33.27
        # A second tick and more state events cannot multiply a request.
        await c._async_update_data()
        now[0]+=timedelta(seconds=30)
        await c._async_update_data()
        assert len(calls)==1
        await report([("car_charging","off",None),("car_cable","off",None),("car_dc_cable","off",None),("car_power",0,"kW")])
        now[0]+=timedelta(seconds=31)
        await c._async_update_data()
        assert c.data["session"] is None
        now[0]+=timedelta(minutes=10)
        await c._async_update_data()
        assert len(calls)==1
    finally:
        await c.async_shutdown()
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_public_refresh_no_response_backs_off_and_stops_after_three_attempts(tmp_path,monkeypatch):
    hass,c,entry,report,now=await _make_hass(tmp_path,monkeypatch,False)
    from types import SimpleNamespace
    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    # The lightweight event-bus fixture does not initialize device registries.
    monkeypatch.setattr(coordinator_module.er,"async_get",lambda _hass: SimpleNamespace(async_get=lambda _entity:None))
    mapping=_mapping()
    calls=[]
    async def refresh(service_call):
        calls.append(service_call.data["entity_id"])
        # The provider accepts the request but publishes no new data.
    hass.services.async_register("homeassistant","update_entity",refresh)
    try:
        await report([("soc",73,"%"),("car_power",43.57,"kW"),("car_charging","on",None),("car_cable","on",None),("car_dc_cable","on",None)])
        c.config[C.CONF_PUBLIC_REFRESH_ENABLED]=True
        c.config[C.CONF_PUBLIC_REFRESH_INTERVAL_MIN]=3
        for elapsed in (3,6,12):
            now[0]+=timedelta(minutes=elapsed,seconds=1)
            await c._async_update_data()
            await c._public_refresh_task
        assert len(calls)==3
        assert calls[0]!=calls[1]  # alternate stale configured sensors
        assert c._public_refresh_failures==3
        now[0]+=timedelta(minutes=25)
        await c._async_update_data()
        assert len(calls)==3
        assert c.data["session"]["public_display_power_kw"]==43.57
        assert c.data["session"]["public_live_power_kw"] is None
        await report([("car_charging","on",None),("car_cable","on",None),("car_dc_cable","on",None),("soc",84,"%"),("car_power",30,"kW")])
        await c._async_update_data()
        assert c._public_refresh_failures==0
        assert len(calls)==3  # fresh native data needs no extra call
    finally:
        await c.async_shutdown()
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_public_delayed_disconnect_refresh_uses_observed_end_and_preserves_soc(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    hass,c,entry,report,now = await _make_hass(tmp_path,monkeypatch,False)
    monkeypatch.setattr(coordinator_module.er,"async_get",lambda _hass: SimpleNamespace(async_get=lambda _entity:None))
    m=_mapping()
    calls=[]
    async def refresh(service_call):
        calls.append(service_call.data["entity_id"])
        # Cloud finally reports the unplug and a later driving SOC, not
        # the SOC from the end of energy transfer.
        for role, value, attrs in (("car_charging","off",{}),("car_cable","off",{}),
                                   ("car_dc_cable","off",{}),("soc","78",{"unit_of_measurement":"%"})):
            hass.states.async_set(m[role],value,attrs,timestamp=now[0].timestamp())
    hass.services.async_register("homeassistant","update_entity",refresh)
    try:
        await report([("soc",54,"%"),("car_power",130,"kW"),("car_charging","on",None),("car_cable","on",None),("car_dc_cable","on",None)])
        start=now[0]
        for _ in range(23):
            now[0] += timedelta(seconds=15)
            await c._async_update_data()
        await report([("soc",70,"%"),("car_power",100,"kW"),("car_charging","on",None),("car_cable","on",None),("car_dc_cable","on",None)],seconds=15)
        for _ in range(27):
            now[0] += timedelta(seconds=15)
            await c._async_update_data()
        await report([("soc",80,"%"),("car_power",0,"kW"),("car_charging","on",None),("car_cable","on",None),("car_dc_cable","on",None)],seconds=15)
        observed_end=now[0]
        active=c.data["session"]
        assert active["public_end_observed_at"] == observed_end.isoformat()
        assert active["public_end_soc"] == 80
        assert active["soc_end"] is None
        assert c.data["history"] == []
        measured=active["public_energy_kwh"]
        c.config[C.CONF_PUBLIC_REFRESH_ENABLED]=True
        c.config[C.CONF_PUBLIC_REFRESH_INTERVAL_MIN]=3
        await report([("car_power",0,"kW")],seconds=120)
        await c._async_update_data()
        assert not calls
        assert c.data["session"]["public_energy_kwh"] == measured
        now[0]+=timedelta(minutes=1,seconds=1)
        await c._async_update_data()
        await c._public_refresh_task
        await hass.async_block_till_done()
        assert len(calls)==1 and calls[0] in (m["car_charging"],m["car_cable"],m["car_dc_cable"])
        assert c.data["session"] is not None  # stability window, not immediate close
        now[0]+=timedelta(seconds=31)
        await c._async_update_data()
        assert c.data["session"] is None
        record=c.data["latest"]
        assert record["ended_at"] == observed_end.isoformat()
        assert record["completed_at"] == now[0].isoformat()
        assert record["soc_end"] == 80
        assert record["public_energy_kwh"] == measured
        assert record["public_consolidation_delay_seconds"] == 212
        duration = EVChargeDurationSensor(c,entry)
        assert duration.native_value == 13
        assert duration.extra_state_attributes["tiempo_total_min"] > 13
        assert duration.extra_state_attributes["duration_basis"] == "effective"
        assert record["energy_elapsed_seconds"] == (observed_end-start).total_seconds()
        assert all(sample.get("soc_pct") != 78 for sample in record["curve_samples"])
        assert len(c.data["history"])==1
        await c._async_update_data()
        assert len(c.data["history"])==1 and len(calls)==1
    finally:
        await c.async_shutdown()
        await hass.async_stop(force=True)


@pytest.mark.asyncio
async def test_public_genuine_pause_has_bounded_refresh_and_resume_clears_end(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import custom_components.ev_charge_tracker.coordinator as coordinator_module
    hass,c,entry,report,now=await _make_hass(tmp_path,monkeypatch,True)
    monkeypatch.setattr(coordinator_module.er,"async_get",lambda _hass: SimpleNamespace(async_get=lambda _entity:None))
    m=_mapping(True)
    calls=[]
    async def refresh(service_call):
        calls.append(service_call.data["entity_id"])
        # Valid reports repeat the cable-present pause, never fake a disconnect.
        for role,val in (("car_charging","off"),("car_cable","on"),("car_dc_cable","off")):
            hass.states.async_set(m[role],val,timestamp=now[0].timestamp())
    hass.services.async_register("homeassistant","update_entity",refresh)
    try:
        await report([("soc",40,"%"),("car_power",9.6,"kW"),("car_charging","on",None),("car_cable","on",None),("car_dc_cable","off",None)])
        await report([("soc",41,"%"),("car_power",0,"kW"),("car_charging","off",None),("car_cable","on",None),("car_dc_cable","off",None)],seconds=300)
        end=now[0]
        c.config[C.CONF_PUBLIC_REFRESH_ENABLED]=True
        c.config[C.CONF_PUBLIC_REFRESH_INTERVAL_MIN]=3
        for _ in range(3):
            now[0]+=timedelta(minutes=3,seconds=1)
            await c._async_update_data()
            await c._public_refresh_task
            await hass.async_block_till_done()
        assert len(calls)==3
        assert c.data["session"]["public_finish_refresh_attempts"]==3
        assert c.data["session"]["public_end_observed_at"]==end.isoformat()
        now[0]+=timedelta(minutes=15)
        await c._async_update_data()
        assert len(calls)==3 and c.data["history"]==[]
        await report([("car_charging","on",None),("car_cable","on",None),("car_dc_cable","off",None),("car_power",9.6,"kW"),("soc",42,"%")])
        assert c.data["session"].get("public_end_observed_at") is None
        assert c.data["session"].get("public_finish_refresh_attempts") is None
        await report([("car_charging","off",None),("car_cable","off",None),("car_dc_cable","off",None),("car_power",0,"kW"),("soc",43,"%")],seconds=300)
        second_end=now[0]
        now[0]+=timedelta(seconds=31)
        await c._async_update_data()
        assert c.data["latest"]["ended_at"]==second_end.isoformat()
        assert c.data["latest"]["soc_end"]==43
        assert len(c.data["history"])==1
    finally:
        await c.async_shutdown()
        await hass.async_stop(force=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("other", [False, True])
async def test_domestic_delayed_soc_endpoints_keep_one_session(tmp_path, monkeypatch, other):
    hass, c, entry, report, now = await _make_hass(tmp_path, monkeypatch, other)
    baseline = 100 if other else 0
    try:
        await report([("soc", 31, "%")])
        await report([("cable", "on", None), ("energy", baseline, "kWh"),
                      ("power", 4.5, "kW"), ("charging", "on", None)], 1200)
        session = c.data["session"]
        assert session["soc_start"] == 31
        assert session["soc_start_quality"] == "provisional"
        await report([("energy", baseline + .60, "kWh"), ("power", 4.5, "kW")], 480)
        await report([("soc", 25, "%")])
        assert session["soc_start"] == 25
        assert session["soc_start_original"] == 31
        assert session["soc_start_quality"] == "early_observation"
        assert session["soc_start_energy_at_observation_kwh"] == pytest.approx(.60)
        await report([("soc", 70, "%"), ("energy", baseline + 40, "kWh"), ("power", 4.5, "kW")], 9 * 3600)
        await report([("power", 0, "kW"), ("energy", baseline + 40.5, "kWh")], 300)
        assert c.data["session"] is session  # a connected pause is not a new session
        await report([("power", 4.5, "kW"), ("energy", baseline + 41.16, "kWh")], 480)
        await report([("power", 0, "kW"), ("charging", "off", None), ("cable", "off", None)], 60)
        await report([("odometer", 10001, "km")], 1)
        assert c.data["session"] is None
        record = c.data["latest"]
        assert record["soc_end"] == 70
        assert record["soc_end_quality"] == "provisional"
        assert record["categorized_energy_efficiency"]["status"] == "provisional_soc"
        ended_at = record["ended_at"]
        await report([("soc", 71, "%")], 88)
        assert c.data["session"] is None
        assert len(c.data["history"]) == 1
        assert record["soc_end"] == 71
        assert record["soc_end_original"] == 70
        assert record["soc_end_quality"] == "late_observation"
        assert record["ended_at"] == ended_at
        assert record["energy_kwh"] == pytest.approx(41.16)
        assert record["categorized_energy_efficiency"]["efficiency_pct"] == pytest.approx(91.53, abs=.05)
        assert record["curve_samples"][-1]["soc_pct"] == 71
        await report([("odometer", 10002, "km"), ("soc", 69, "%")], 60)
        assert record["soc_end"] == 71
        await c.async_shutdown()
        persisted = await c.store.async_load()
        assert persisted["history"][0]["soc_end"] == 71
    finally:
        await c.async_shutdown()
        await hass.async_stop(force=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["domestic_ac", "public_ac", "public_dc"])
async def test_effective_clock_pause_stop_resume_and_commit(tmp_path, monkeypatch, kind):
    """Use actual HA events and the regular 15s coordinator, not wall-clock jumps."""
    hass,c,entry,report,now = await _make_hass(tmp_path,monkeypatch,True)
    is_public = kind.startswith("public")
    dc = kind == "public_dc"
    power = 90 if dc else 7.2 if is_public else 4.5
    power_role = "car_power" if is_public else "power"
    charge_role = "car_charging" if is_public else "charging"
    cable_role = "car_cable" if is_public else "cable"
    sensor = EVChargeDurationSensor(c,entry)
    async def ticks(seconds):
        for _ in range(seconds // 15):
            now[0] += timedelta(seconds=15)
            await c._async_update_data()
    try:
        cable_reports = [(cable_role,"on",None)]
        if is_public:
            cable_reports += [("car_dc_cable","on" if dc else "off",None)]
        await report(cable_reports + [(power_role,power,"kW"),(charge_role,"on",None)])
        session = c.data["session"]
        assert session and session["location_type"] == ("public" if is_public else "domestic")
        await ticks(120)
        assert sensor.native_value == 2.0
        await report([(power_role,0,"kW"),(charge_role,"off",None)])
        await ticks(30)
        assert c.data["status"] == "paused"
        assert sensor.native_value == 2.0
        for _ in range(10):
            await ticks(60)
            await report(cable_reports+[(power_role,0,"kW"),(charge_role,"off",None)])
        assert c.data["status"] == "stop"
        assert sensor.native_value == 2.0
        assert sensor.extra_state_attributes["tiempo_total_min"] == 12.5
        assert c.data["session"] is session and len(c.data["history"])==0
        await report(cable_reports+[(power_role,power,"kW"),(charge_role,"on",None)])
        await ticks(90)
        assert c.data["status"] == "charging"
        assert sensor.native_value == 3.5
        assert c.data["session"] is session
        if is_public:
            await report([(power_role,0,"kW"),(charge_role,"off",None),("car_cable","off",None),("car_dc_cable","off",None),("soc",21,"%")])
            await ticks(45)
        else:
            await report([("energy",100.25,"kWh"),("soc",20.2,"%"),(power_role,0,"kW"),
                          (charge_role,"off",None),(cable_role,"off",None)])
            await report([("odometer",10001,"km")],60)
        assert c.data["session"] is None
        assert len(c.data["history"]) == 1
        assert sensor.native_value == 3.5
        attrs = EVChargeHistorySensor(c,entry).extra_state_attributes
        assert attrs["sessions"][0]["duration_seconds"] == 210
        assert attrs["sessions"][0]["duration_basis"] == "effective"
        assert attrs["sessions"][0]["session_elapsed_seconds"] >= 840
        assert attrs["charging_analytics"]["session_comparisons"][0]["duration_seconds"] == 210
        await c.async_shutdown()
        saved=await c.store.async_load()
        assert saved["latest"]["state_durations_seconds"]["charging"] == 210
        assert len(saved["history"])==1
    finally:
        await c.async_shutdown()
        await hass.async_stop(force=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("other", [False, True])
async def test_domestic_target_reached_then_unplugged_ten_hours_later(tmp_path, monkeypatch, other):
    """Regression: 52→90%, 34.53 kWh, charging stopped at 07:17; unplugged at 17:48."""
    from copy import deepcopy
    hass, c, entry, report, now = await _make_hass(tmp_path, monkeypatch, other)
    now[0] = datetime(2026, 12, 30, 22, 37, tzinfo=timezone.utc)
    baseline = 100 if other else 0
    try:
        await report([("soc",52,"%"),("target",90,"%"),("energy",baseline,"kWh"),
                      ("cable","on",None),("power",4.5,"kW"),("charging","on",None)])
        session = c.data["session"]
        assert session["soc_start"] == 52
        await report([("soc",89,"%"),("energy",baseline+34.53,"kWh"),("power",4.5,"kW")], 7*3600+39*60)
        await report([("power",0,"kW"),("charging","off",None),("cable","on",None)],60)
        stop=now[0]
        now[0] += timedelta(seconds=31)
        await c._async_update_data()
        await report([("soc",90,"%"),("power",0,"kW"),("cable","on",None),("charging","off",None)], 11*60-31)
        observed=now[0]
        assert c.data["session"] is session
        assert session["soc_max"] == 90
        await report([("power",0,"kW"),("charging","off",None),("cable","off",None),
                      ("energy",0 if not other else baseline+34.53,"kWh")], 10*3600+20*60)
        disconnected=now[0]
        await report([("odometer",10001,"km")], 5*60)
        assert c.data["session"] is None
        record=c.data["latest"]
        assert len(c.data["history"])==1
        assert record["soc_end"]==90
        assert record["soc_end_quality"]=="confirmed"
        assert record["soc_end_confirmation_basis"]=="observed_transfer_end"
        assert record["soc_end_observed_at"]==observed.isoformat()
        assert abs((datetime.fromisoformat(record["domestic_transfer_end_at"])-stop).total_seconds())<=31
        assert record["ended_at"]==disconnected.isoformat()
        assert record["energy_kwh"]==pytest.approx(34.53)
        assert record["categorized_energy_efficiency"]["efficiency_pct"]==pytest.approx(90.13,abs=.03)
        # Reproduce a stored v0.2.46 record: upgrade quality on startup without
        # creating a new record or changing measurements/cost/timestamps.
        legacy=deepcopy(record)
        legacy["soc_end_quality"]="provisional"
        legacy["soc_end_observed_at"]=disconnected.isoformat()
        legacy.pop("soc_end_confirmation_basis")
        legacy.pop("domestic_transfer_end_at")
        legacy["categorized_energy_efficiency"]={"status":"provisional_soc"}
        legacy["energy_efficiency"]={"status":"provisional_soc"}
        c.data["latest"]=deepcopy(legacy)
        c.data["history"]=[deepcopy(legacy)]
        assert c._repair_domestic_end_soc_quality()
        assert not c._repair_domestic_end_soc_quality()
        assert c.data["latest"]["soc_end_quality"]=="confirmed"
        assert c.data["history"][0]["soc_end_quality"]=="confirmed"
        for key in ("soc_start","soc_end","energy_kwh","cost","ended_at","completed_at","session_id"):
            assert c.data["latest"][key]==legacy[key]
            assert c.data["history"][0][key]==legacy[key]
        assert c.data["categorized_energy_efficiency"]["efficiency_pct"]==pytest.approx(90.13, abs=.03)
        assert len(c.data["history"])==1
    finally:
        await c.async_shutdown()
        await hass.async_stop(force=True)

@pytest.mark.asyncio
async def test_bms_health_event_is_optional_and_never_starts_a_charge(tmp_path, monkeypatch):
    hass, c, entry, report, now = await _make_hass(tmp_path, monkeypatch, True, bms=True)
    try:
        assert c.data["battery_health"]["method"] == "bms_reported"
        assert c.data["battery_health"]["soh"] == 97
        await report([("bms",96,"%")], 1800)
        assert c.data["battery_health"]["soh"] == 96
        assert c.data["session"] is None
        await report([("bms","unavailable","%")], 120)
        assert c.data["battery_health"]["soh"] is None
        assert c.data["battery_health"]["confidence"] == "insufficient"
        assert c.data["session"] is None
    finally:
        await c.async_shutdown()
        await hass.async_stop()
