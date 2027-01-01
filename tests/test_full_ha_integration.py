"""Full HA Core config entry simulation with synthetic vehicle and charger sources."""

import json
import socket
import shutil
import subprocess
import pytest
from pathlib import Path
from datetime import datetime, timedelta, timezone
from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, patch
from homeassistant import bootstrap, loader, config_entries
from homeassistant.setup import async_setup_component
from homeassistant.components import http as http_component
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from custom_components.ev_charge_tracker import const as C

now = [datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc)]
R = {
    "home_charging": "binary_sensor.sim_home_charging",
    "home_cable": "binary_sensor.sim_home_cable",
    "home_power": "sensor.sim_home_power",
    "home_energy": "sensor.sim_home_energy",
    "car_charging": "binary_sensor.sim_car_charging",
    "car_cable": "binary_sensor.sim_car_cable",
    "dc_cable": "binary_sensor.sim_dc_cable",
    "car_power": "sensor.sim_car_power",
    "soc": "sensor.sim_soc",
    "range": "sensor.sim_range",
    "cltc": "sensor.sim_cltc",
    "odo": "sensor.sim_odometer",
    "voltage": "sensor.sim_voltage",
    "current": "sensor.sim_current",
    "target": "sensor.sim_target",
}
units = {
    "home_power": "kW",
    "home_energy": "kWh",
    "car_power": "kW",
    "soc": "%",
    "range": "km",
    "cltc": "km",
    "odo": "km",
    "voltage": "V",
    "current": "A",
    "target": "%",
}
config = {
    C.CONF_VEHICLE_NAME: "Isolated EV",
    C.CONF_CHARGER_NAME: "Isolated wallbox",
    C.CONF_CHARGING_ENTITY: R["home_charging"],
    C.CONF_PLUGGED_ENTITY: R["home_cable"],
    C.CONF_ENERGY_ENTITY: R["home_energy"],
    C.CONF_POWER_ENTITY: R["home_power"],
    C.CONF_ENERGY_MODE: C.ENERGY_MODE_SESSION,
    C.CONF_SOC_ENTITY: R["soc"],
    C.CONF_RANGE_ENTITY: R["range"],
    C.CONF_RANGE_CLTC_ENTITY: R["cltc"],
    C.CONF_ODOMETER_ENTITY: R["odo"],
    C.CONF_ODOMETER_UNIT: "km",
    C.CONF_SOC_TARGET_ENTITY: R["target"],
    C.CONF_PUBLIC_CHARGING_ENTITY: R["car_charging"],
    C.CONF_PUBLIC_AC_CABLE_ENTITY: R["car_cable"],
    C.CONF_PUBLIC_DC_CABLE_ENTITY: R["dc_cable"],
    C.CONF_PUBLIC_POWER_ENTITY: R["car_power"],
    C.CONF_PUBLIC_SOC_ENTITY: R["soc"],
    C.CONF_PUBLIC_RANGE_ENTITY: R["range"],
    C.CONF_PUBLIC_RANGE_CLTC_ENTITY: R["cltc"],
    C.CONF_PUBLIC_VOLTAGE_ENTITY: R["voltage"],
    C.CONF_PUBLIC_CURRENT_ENTITY: R["current"],
    C.CONF_FINALIZATION: C.FINALIZE_ODOMETER,
    C.CONF_PRICE_MODE: C.PRICE_MODE_MANUAL,
    C.CONF_PRICE: 0.11,
    C.CONF_CURRENCY: "EUR",
    C.CONF_BATTERY_REFERENCE_CAPACITY_KWH: 81.9,
}
initial = {
    "home_charging": "off",
    "home_cable": "off",
    "home_power": 0,
    "home_energy": 0,
    "car_charging": "off",
    "car_cable": "off",
    "dc_cable": "off",
    "car_power": 0,
    "soc": 30,
    "range": 120,
    "cltc": 150,
    "odo": 10000,
    "voltage": 0,
    "current": 0,
    "target": 90,
}
ROOT = Path(__file__).resolve().parents[1]
VERSION = json.loads(
    (ROOT / "custom_components/ev_charge_tracker/manifest.json").read_text()
)["version"]


class Sim:
    def __init__(self, path):
        self.path = path
        self.hass = None
        self.entry_id = None
        self.raw = initial.copy()
        self.trace = []
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]

    async def boot(self):
        hass = HomeAssistant(str(self.path))
        self.hass = hass
        loader.async_setup(hass)
        hass.config.skip_pip = True
        conf = {
            "homeassistant": {
                "name": "ChargeTrack isolated simulation",
                "latitude": 0,
                "longitude": 0,
                "elevation": 0,
                "unit_system": "metric",
                "time_zone": "UTC",
                "country": "ES",
            },
            "http": {"server_host": "127.0.0.1", "server_port": self.port},
        }
        hass.config_entries = config_entries.ConfigEntries(hass, conf)
        await loader.async_get_custom_components(hass)
        assert await bootstrap.async_load_base_functionality(hass)
        assert await async_setup_component(hass, "homeassistant", conf)
        await bootstrap.async_process_ha_core_config(hass, conf["homeassistant"])
        # Substitute only source IP discovery; sandbox has no host network adapter access.
        # HA HTTP, websocket API, registries and platforms otherwise run normally.
        with patch.object(
            http_component,
            "async_get_source_ip",
            new_callable=AsyncMock,
            return_value="127.0.0.1",
        ):
            assert await async_setup_component(hass, "http", conf)
        assert await async_setup_component(hass, "websocket_api", conf)
        for k, v in self.raw.items():
            self.set(k, v)
        assert await async_setup_component(hass, C.DOMAIN, conf)
        await hass.async_start()
        await hass.async_block_till_done()
        if not self.entry_id:
            entry = ConfigEntry(
                domain=C.DOMAIN,
                title="Simulated vehicle",
                data=config,
                options={},
                source="user",
                version=1,
                minor_version=1,
                unique_id=None,
                discovery_keys=MappingProxyType({}),
                subentries_data=None,
            )
            self.entry_id = entry.entry_id
            await hass.config_entries.async_add(entry)
        else:
            entry = hass.config_entries.async_get_entry(self.entry_id)
            assert entry, "config entry must survive boot"
            if entry.state.value != "loaded":
                await hass.config_entries.async_setup(self.entry_id)
        await hass.async_block_till_done()
        assert entry.state.value == "loaded", entry.state
        self.registry = er.async_get(hass)
        print(
            "booted HA and loaded actual config entry",
            self.entry_id,
            "version",
            VERSION,
            flush=True,
        )

    def set(self, k, v):
        self.raw[k] = v
        self.hass.states.async_set(
            R[k],
            str(v),
            {"unit_of_measurement": units[k]} if k in units else {},
            timestamp=now[0].timestamp(),
        )

    async def report(self, seconds=0, **changes):
        now[0] += timedelta(seconds=seconds)
        for k, v in changes.items():
            self.set(k, v)
        await self.hass.async_block_till_done()
        await self.coordinator.async_refresh()
        await self.hass.async_block_till_done()

    @property
    def coordinator(self):
        return self.hass.data[C.DOMAIN][self.entry_id]

    def state(self, key):
        eid = self.registry.async_get_entity_id(
            "sensor", C.DOMAIN, f"{self.entry_id}_{key}"
        )
        assert eid, key
        return self.hass.states.get(eid)

    def history(self):
        return self.state("history")

    def record(self):
        return self.history().attributes.get(
            "current_session"
        ) or self.history().attributes.get("latest_session")

    def checkpoint(self, label):
        r = self.record() or {}
        info = {
            "step": label,
            "state": self.state("status").state,
            "history_count": int(self.history().state),
            "type": r.get("location_type"),
            "connector": r.get("charging_type"),
            "energy": self.state("energy").state,
            "soc_start": self.state("soc_start").state,
            "soc_end": self.state("soc_end").state,
            "samples": len(r.get("curve_samples", [])),
            "cost": self.state("cost").state,
            "segments": len(
                {x.get("public_curve_segment") for x in r.get("curve_samples", [])}
            ),
        }
        self.trace.append(info)
        print(json.dumps(info, default=str), flush=True)
        return r

    async def restart(self):
        # Normal HA config entry unload invokes integration cleanup and stores session.
        assert await self.hass.config_entries.async_unload(self.entry_id)
        await self.hass.async_stop(force=True)
        self.hass = None
        now[0] += timedelta(seconds=45)
        await self.boot()

    async def close(self):
        if self.hass:
            if (
                self.hass.config_entries.async_get_entry(self.entry_id) is not None
                and self.hass.config_entries.async_get_entry(self.entry_id).state.value
                == "loaded"
            ):
                await self.hass.config_entries.async_unload(self.entry_id)
            await self.hass.async_stop(force=True)
            self.hass = None


@pytest.mark.asyncio
async def test_full_home_assistant_three_charge_cycles(tmp_path, monkeypatch):
    now[0] = datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(dt_util, "utcnow", lambda: now[0])
    path = tmp_path
    (path / "custom_components").symlink_to(
        ROOT / "custom_components", target_is_directory=True
    )
    s = Sim(path)
    try:
        await s.boot()
        assert s.state("status").state == "idle" and s.history().state == "0"
        # DC: domestic connector off over a day, asynchronous arrival AC cable before DC.
        await s.report(25 * 3600, car_power=120, car_charging="on", soc=30)
        assert s.history().attributes["current_session"] is None
        await s.report(2, car_cable="on", soc=30, range=120, cltc=150)
        first = s.checkpoint("DC provisional before dedicated cable")
        assert first["location_type"] == "public"
        await s.report(
            2, dc_cable="on", car_power=120, soc=30, voltage=750, current=160
        )
        rec = s.checkpoint("DC dedicated connector arrives")
        assert rec["charging_type"] == "dc" and rec["soc_start"] == 30
        started = rec["started_at"]
        await s.report(
            300,
            car_power=120,
            car_charging="on",
            car_cable="on",
            dc_cable="on",
            soc=42,
            range=180,
            cltc=220,
            voltage=750,
            current=160,
        )
        before = s.checkpoint("DC initial OTA energy")
        before_kwh = float(before["energy_kwh"])
        assert 9.9 <= before_kwh <= 10.1
        await s.restart()
        r = s.checkpoint("DC Home Assistant full restart")
        assert r["started_at"] == started and int(s.history().state) == 0
        # New power baseline must not invent energy for time offline.
        await s.report(
            1,
            car_power=120,
            car_charging="on",
            car_cable="on",
            dc_cable="on",
            soc=42,
            range=180,
            cltc=220,
            voltage=750,
            current=160,
        )
        s.checkpoint("DC first report after reboot")
        assert abs(float(s.record()["energy_kwh"]) - before_kwh) < 0.05
        await s.report(
            300,
            car_power=120,
            car_charging="on",
            car_cable="on",
            dc_cable="on",
            soc=54,
            range=240,
            cltc=290,
        )
        r = s.checkpoint("DC continues after restart")
        assert 19.9 <= float(r["energy_kwh"]) <= 20.1
        await s.report(1, car_charging="off", car_power=0)
        await s.report(31)
        assert s.state("status").state == "paused"
        s.checkpoint("DC paused with cable connected")
        await s.report(
            60, car_charging="on", car_power=120, car_cable="on", dc_cable="on"
        )
        assert s.state("status").state == "charging"
        await s.report(
            300,
            car_power=120,
            car_charging="on",
            car_cable="on",
            dc_cable="on",
            soc=65,
            range=300,
            cltc=355,
        )
        s.checkpoint("DC resumed")
        await s.report(
            1,
            car_charging="off",
            car_power=0,
            car_cable="off",
            dc_cable="off",
            soc=65,
            voltage=0,
            current=0,
        )
        await s.report(31)
        dc = s.checkpoint("DC committed")
        assert (
            s.history().state == "1"
            and dc["charging_type"] == "dc"
            and dc["soc_end"] == 65
        )
        assert 29.8 <= float(dc["energy_kwh"]) <= 30.3
        assert dc["categorized_energy_efficiency"]["status"] != "available"
        assert await s.coordinator.async_set_public_session_cost(dc["session_id"], 9.75)
        assert await s.coordinator.async_set_public_session_receipt_energy(dc["session_id"], 32)
        assert s.record()["categorized_energy_efficiency"]["input_energy_method"] == "manual_public_charger_receipt"
        assert s.record()["categorized_energy_efficiency"]["status"] == "available"
        assert s.record()["energy_kwh"] == dc["energy_kwh"]
        await s.hass.async_block_till_done()
        assert float(s.state("energy").state) == 32
        assert s.state("energy").attributes["reported_energy_source"] == "charger_receipt"
        assert s.history().attributes["charging_analytics"]["charging_breakdown"]["public"]["energy_kwh"] == 32
        assert await s.coordinator.async_set_public_session_receipt_energy(dc["session_id"], None)
        await s.hass.async_block_till_done()
        assert float(s.state("energy").state) == pytest.approx(dc["energy_kwh"], abs=0.01)
        assert await s.coordinator.async_set_public_session_receipt_energy(dc["session_id"], 32)
        # AC: new charge, stale/unavailable vehicle read during the session.
        await s.report(
            3600,
            car_charging="on",
            car_cable="on",
            dc_cable="off",
            car_power=9.6,
            soc=65,
            range=300,
            cltc=355,
            voltage=230,
            current=41.7,
        )
        ac = s.checkpoint("AC start")
        assert ac["charging_type"] == "ac" and ac["soc_start"] == 65
        await s.report(
            300,
            car_charging="on",
            car_cable="on",
            dc_cable="off",
            car_power=9.6,
            soc=66,
            range=305,
            cltc=360,
        )
        pre = float(s.record()["energy_kwh"])
        await s.report(
            60, car_power="unavailable", soc="unavailable", car_cable="unknown"
        )
        await s.report(120)
        ac = s.checkpoint("AC short telemetry outage, no false close")
        assert (
            s.history().state == "1"
            and s.history().attributes["current_session"] is not None
        )
        assert abs(float(ac["energy_kwh"]) - pre) < 0.001
        await s.report(
            1,
            car_charging="on",
            car_cable="on",
            dc_cable="off",
            car_power=9.6,
            soc=67,
            range=310,
            cltc=370,
        )
        await s.report(
            300,
            car_charging="on",
            car_cable="on",
            dc_cable="off",
            car_power=9.6,
            soc=68,
            range=315,
            cltc=375,
        )
        await s.report(
            1,
            car_charging="off",
            car_cable="off",
            dc_cable="off",
            car_power=0,
            soc=68,
            voltage=0,
            current=0,
        )
        await s.report(31)
        ac = s.checkpoint("AC committed after outage")
        assert (
            s.history().state == "2"
            and ac["soc_start"] == 65
            and ac["soc_end"] == 68
            and ac["charging_type"] == "ac"
        )
        assert 1.55 <= float(ac["energy_kwh"]) <= 1.8
        assert await s.coordinator.async_set_public_session_cost(ac["session_id"], 3.25)
        assert await s.coordinator.async_set_public_session_receipt_energy(ac["session_id"], 3)
        assert s.record()["categorized_energy_efficiency"]["input_energy_method"] == "manual_public_charger_receipt"
        assert s.record()["categorized_energy_efficiency"]["status"] == "available"
        # Domestic: wallbox meter, vehicle-side power differs, pause/reload and odometer closure.
        await s.report(
            3600,
            home_cable="on",
            home_charging="on",
            home_power=4.5,
            home_energy=0,
            car_cable="on",
            car_charging="on",
            car_power=4.2,
            soc=68,
            range=315,
            cltc=375,
        )
        h = s.checkpoint("home AC starts")
        assert h["location_type"] == "domestic"
        await s.report(
            300,
            home_charging="on",
            home_cable="on",
            home_power=4.5,
            home_energy=0.375,
            soc=68.4,
            car_power=4.2,
            car_charging="on",
            car_cable="on",
        )
        await s.report(
            1, home_charging="off", home_power=0, car_charging="off", car_power=0
        )
        await s.report(31)
        h = s.checkpoint("home AC paused")
        assert float(h["energy_kwh"]) == pytest.approx(0.375)
        assert s.history().state == "2" and s.history().attributes["current_session"]
        await s.report(
            60,
            home_charging="on",
            home_power=4.5,
            home_cable="on",
            car_charging="on",
            car_power=4.2,
            car_cable="on",
        )
        await s.report(
            300,
            home_energy=0.75,
            home_power=4.5,
            home_charging="on",
            home_cable="on",
            soc=68.8,
            car_power=4.2,
        )
        await s.restart()
        s.checkpoint("home HA restart preserves session")
        assert s.history().state == "2"
        # Let startup recovery settle with all valid signals.
        await s.report(
            330,
            home_charging="on",
            home_cable="on",
            home_power=4.5,
            home_energy=1.1625,
            soc=69.25,
            car_charging="on",
            car_cable="on",
            car_power=4.2,
        )
        await s.report(
            1,
            home_charging="off",
            home_cable="off",
            home_power=0,
            car_charging="off",
            car_cable="off",
            car_power=0,
            soc=69.25,
        )
        await s.report(31)
        assert s.history().state == "2", "odometer closure must wait for movement"
        await s.report(60, odo=10001)
        h = s.checkpoint("home committed after odometer movement")
        assert (
            s.history().state == "3"
            and h["location_type"] == "domestic"
            and h["charging_type"] == "ac"
        )
        assert abs(float(h["energy_kwh"]) - 1.1625) < 0.001
        assert h["soc_start"] == 68 and h["soc_end"] == 69.25
        assert h["categorized_energy_efficiency"]["status"] == "available"
        await s.report(
            120,
            home_charging="off",
            home_cable="off",
            home_power=0,
            car_charging="off",
            car_cable="off",
            dc_cable="off",
            car_power=0,
        )
        await s.restart()
        assert (
            s.history().state == "3"
            and s.history().attributes["current_session"] is None
        )
        assert [r["charging_type"] for r in s.history().attributes["sessions"]] == [
            "ac",
            "ac",
            "dc",
        ]
        assert s.history().attributes["profile_entry_id"] == s.entry_id
        assert [
            r.get("public_cost_eur") for r in s.history().attributes["sessions"][1:]
        ] == [3.25, 9.75]
        assert [r["public_receipt_energy_kwh"] for r in s.history().attributes["sessions"][1:]] == [3,32]
        assert s.history().attributes["charging_analytics"]["charging_breakdown"]["public"]["energy_kwh"] == 35
        assert all(r["categorized_energy_efficiency"]["measurement_quality"] == "user_reported" for r in s.history().attributes["sessions"][1:])
        if shutil.which("node"):
            # The card receives the real HA entity platform's published state payload,
            # not values reconstructed by the test. The legacy config has no profile id.
            entities = {
                key: s.state(key).entity_id
                for key in (
                    "status",
                    "history",
                    "energy",
                    "cost",
                    "soc_start",
                    "soc_end",
                    "soc_increase",
                    "duration",
                    "soc_rate",
                    "range_rate",
                )
            }
            entities.update(
                {
                    "current_soc": R["soc"],
                    "range": R["range"],
                    "odometer": R["odo"],
                    "power": R["home_power"],
                    "plugged": R["home_cable"],
                    "soc_target": R["target"],
                }
            )
            payload = json.dumps(
                {
                    "now": now[0].isoformat(),
                    "entities": entities,
                    "states": {
                        state.entity_id: state.as_dict()
                        for state in s.hass.states.async_all()
                    },
                },
                default=str,
            )
            result = subprocess.run(
                ["node", str(Path(__file__).with_name("assert_full_ha_card.mjs"))],
                input=payload,
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
            )
            assert result.returncode == 0, result.stdout + result.stderr
        # Exercise the actual HA options manager rather than calling a
        # hand-built schema. Every menu item must open its own form.
        from homeassistant.data_entry_flow import FlowResultType
        from custom_components.ev_charge_tracker.websocket import websocket_get_profiles
        from unittest.mock import Mock

        manager = s.hass.config_entries.options
        menu = await manager.async_init(s.entry_id)
        assert menu["type"] is FlowResultType.MENU
        assert set(menu["menu_options"]) == {
            "charge_detection", "public_sensors", "battery_forecast", "range_analytics",
            "consumption_analytics", "battery_health", "vampire_drain", "tariffs", "units",
        }
        form = await manager.async_configure(menu["flow_id"], {"next_step_id": "range_analytics"})
        assert form["type"] is FlowResultType.FORM
        assert {key.schema for key in form["data_schema"].schema} == {"range_entity", "range_cltc_entity"}
        s.hass.states.async_set("sensor.sim_new_range", "260", {"unit_of_measurement": "km"})
        done = await manager.async_configure(form["flow_id"], {
            "range_entity": "sensor.sim_new_range", "range_cltc_entity": None,
        })
        assert done["type"] is FlowResultType.CREATE_ENTRY
        await s.hass.async_block_till_done()
        entry = s.hass.config_entries.async_get_entry(s.entry_id)
        assert entry.options["range_entity"] == "sensor.sim_new_range"
        assert entry.options["range_cltc_entity"] is None
        assert entry.data[C.CONF_PUBLIC_CHARGING_ENTITY] == R["car_charging"]
        assert entry.data[C.CONF_SOC_ENTITY] == R["soc"]
        assert int(s.history().state) == 3, "options reload must preserve persisted sessions"
        conn = Mock()
        conn.user = SimpleNamespace(is_active=True, permissions=SimpleNamespace(check_entity=lambda entity, policy: True))
        await websocket_get_profiles.__wrapped__(s.hass, conn, {"id": 42})
        profile = conn.send_result.call_args.args[1]["profiles"][0]
        assert profile["entry_id"] == s.entry_id
        assert profile["entities"]["range"] == "sensor.sim_new_range"
        assert profile["entities"]["range_cltc"] is None
        assert profile["entities"]["range_cltc_estimated"] is None
        assert profile["entities"]["current_soc"] == R["soc"]
        for key in ("soc_rate", "range_rate", "vampire_drain",
                    "categorized_energy_efficiency", "categorized_input_energy"):
            assert profile["entities"][key] == s.state(key).entity_id

        print(
            "PASS 3 cycles, full HA restarts, registered entities, public costs and persistent history",
            flush=True,
        )
    finally:
        await s.close()


@pytest.mark.asyncio
async def test_public_history_state_snapshots_are_immutable_between_updates(tmp_path, monkeypatch):
    """The websocket computes attribute diffs using the old and new HA States."""
    from homeassistant.helpers.event import async_track_state_change_event
    now[0] = datetime(2026, 12, 29, 19, 32, tzinfo=timezone.utc)
    monkeypatch.setattr(dt_util, "utcnow", lambda: now[0])
    (tmp_path / "custom_components").symlink_to(ROOT / "custom_components", target_is_directory=True)
    s = Sim(tmp_path)
    unsubscribe = None
    try:
        await s.boot()
        await s.report(soc=73, range=282)
        await s.report(1, car_charging="on", car_cable="on", dc_cable="on", car_power=43.57, soc=73, range=282)
        old_state = s.history()
        assert old_state.attributes["current_session"]["public_live_soc_pct"] == 73
        assert old_state.attributes["current_session"]["public_live_power_kw"] == 43.57
        changes = []
        unsubscribe = async_track_state_change_event(s.hass, [old_state.entity_id], lambda event: changes.append(event))
        await s.report(11*60, car_charging="on", car_cable="on", dc_cable="on", car_power=33.27, soc=83, range=320)
        new_state = s.history()
        assert new_state.attributes["current_session"]["public_live_soc_pct"] == 83
        assert old_state.attributes["current_session"]["public_live_soc_pct"] == 73
        assert old_state.attributes["current_session"]["public_live_power_kw"] == 43.57
        assert new_state.attributes["current_session"]["public_live_power_kw"] == 33.27
        assert any(event.data["old_state"].attributes["current_session"]["public_live_soc_pct"] != event.data["new_state"].attributes["current_session"]["public_live_soc_pct"] for event in changes)
        assert old_state.attributes["current_session"]["curve_samples"][-1]["soc_pct"] == 73
        # The bounded curve sampler may coalesce the separate reports in a
        # single OTA batch; the next normal coordinator tick captures it.
        await s.report(15)
        assert s.history().attributes["current_session"]["curve_samples"][-1]["soc_pct"] == 83
        assert old_state.attributes["current_session"]["curve_samples"][-1]["soc_pct"] == 73
    finally:
        if unsubscribe: unsubscribe()
        await s.close()


@pytest.mark.asyncio
async def test_current_card_module_has_unique_release_route_and_legacy_route(tmp_path):
    """Boot the actual integration and verify both HTTP routes serve the current JS."""
    from aiohttp import ClientSession
    from custom_components.ev_charge_tracker import CARD_URL, _versioned_card_url

    (tmp_path / "custom_components").symlink_to(ROOT / "custom_components", target_is_directory=True)
    s = Sim(tmp_path)
    try:
        await s.boot()
        base = f"http://127.0.0.1:{s.port}"
        async with ClientSession() as session:
            async with session.get(base + CARD_URL + "?v=0.2.48") as response:
                assert response.status == 200
                legacy = await response.text()
            async with session.get(base + _versioned_card_url(VERSION)) as response:
                assert response.status == 200
                current = await response.text()
        assert current == legacy
        assert f'const CARD_VERSION = "{VERSION}";' in current
        assert s.state("status").state == "idle"
    finally:
        await s.close()
