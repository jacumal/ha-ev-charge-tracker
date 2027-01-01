"""Config-entry lifecycle cleanup tests."""

import asyncio
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from custom_components.ev_charge_tracker import DOMAIN
import custom_components.ev_charge_tracker as integration
from custom_components.ev_charge_tracker import coordinator as coordinator_module
from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator


class ConfigEntryLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.entry = SimpleNamespace(
            entry_id="profile-1",
            data={},
            options={},
            add_update_listener=Mock(return_value="listener"),
            async_on_unload=Mock(),
        )
        self.hass = SimpleNamespace(
            data={},
            http=SimpleNamespace(register_view=Mock(), async_register_static_paths=AsyncMock()),
            config_entries=SimpleNamespace(
                async_entries=Mock(return_value=[]),
                async_forward_entry_setups=AsyncMock(),
                async_unload_platforms=AsyncMock(return_value=True),
                async_reload=AsyncMock(),
            ),
        )
        self.coordinator = Mock()
        self.coordinator.async_setup = AsyncMock()
        self.coordinator.async_config_entry_first_refresh = AsyncMock()
        self.coordinator.async_shutdown = AsyncMock()

    async def test_setup_serves_only_assets_used_by_the_card(self):
        with patch.object(
            integration, "async_get_integration", new_callable=AsyncMock,
            return_value=SimpleNamespace(version="0.2.52")
        ):
            await integration.async_setup(self.hass, {})
        self.hass.http.async_register_static_paths.assert_awaited_once()
        configs = self.hass.http.async_register_static_paths.await_args.args[0]
        urls = {item.url_path for item in configs}
        self.assertEqual(
            urls,
            {
                "/ev_charge_tracker/ev-charge-tracker-card.js",
                "/ev_charge_tracker/releases/v0.2.52/ev-charge-tracker-card.js",
                "/ev_charge_tracker/state-scenes",
                "/ev_charge_tracker/pixel-art",
            },
        )
        # Stable compatibility route and current versioned route serve the same
        # file. The integration owns the version; nobody edits a query manually.
        card_routes = [item for item in configs if item.url_path.endswith("ev-charge-tracker-card.js")]
        self.assertEqual(len(card_routes), 2)
        self.assertEqual(card_routes[0].path, card_routes[1].path)
        self.assertTrue(all(item.cache_headers is False for item in configs))
        frontend = Path(integration.__file__).parent / "frontend"
        self.assertFalse((frontend / "charger-images").exists())
        self.assertFalse((frontend / "state-gifs").exists())
        self.assertTrue((frontend / "state-scenes").is_dir())
        self.assertTrue((frontend / "pixel-art").is_dir())

    async def test_state_change_saves_are_scheduled_through_store_debounce(self):
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.data = {"status": "charging"}
        coordinator.store = SimpleNamespace(async_delay_save=Mock())

        coordinator._schedule_save()
        coordinator._schedule_save()

        self.assertEqual(coordinator.store.async_delay_save.call_count, 2)
        for call in coordinator.store.async_delay_save.call_args_list:
            data_func, delay = call.args
            self.assertIs(data_func(), coordinator.data)
            self.assertEqual(delay, 1.0)

    async def test_shutdown_blocks_late_state_save_scheduling(self):
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator._charge_tracker_shutdown = True
        coordinator.store = SimpleNamespace(async_delay_save=Mock())
        coordinator.data = {"status": "idle"}

        coordinator._schedule_save()

        coordinator.store.async_delay_save.assert_not_called()

    async def test_coordinator_shutdown_cancels_parent_refresh_and_is_idempotent(self):
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator._charge_tracker_shutdown = False
        first_unsub = Mock()
        second_unsub = Mock()
        coordinator._unsub = [first_unsub, second_unsub]
        coordinator._async_save = AsyncMock()

        with patch.object(
            coordinator_module.DataUpdateCoordinator,
            "async_shutdown",
            new_callable=AsyncMock,
        ) as parent_shutdown:
            await coordinator.async_shutdown()
            await coordinator.async_shutdown()

        parent_shutdown.assert_awaited_once()
        first_unsub.assert_called_once()
        second_unsub.assert_called_once()
        coordinator._async_save.assert_awaited_once()
        self.assertEqual(coordinator._unsub, [])

    async def test_first_refresh_failure_shuts_down_coordinator(self):
        self.coordinator.async_config_entry_first_refresh.side_effect = RuntimeError(
            "first refresh failed"
        )
        with patch.object(integration, "EVChargeCoordinator", return_value=self.coordinator):
            with self.assertRaisesRegex(RuntimeError, "first refresh failed"):
                await integration.async_setup_entry(self.hass, self.entry)

        self.coordinator.async_shutdown.assert_awaited_once()
        self.assertNotIn(self.entry.entry_id, self.hass.data[DOMAIN])

    async def test_platform_setup_failure_removes_profile_and_shuts_down(self):
        self.hass.config_entries.async_forward_entry_setups.side_effect = RuntimeError(
            "platform setup failed"
        )
        with patch.object(integration, "EVChargeCoordinator", return_value=self.coordinator):
            with self.assertRaisesRegex(RuntimeError, "platform setup failed"):
                await integration.async_setup_entry(self.hass, self.entry)

        self.hass.config_entries.async_unload_platforms.assert_awaited_once_with(
            self.entry, integration.PLATFORMS
        )
        self.coordinator.async_shutdown.assert_awaited_once()
        self.assertNotIn(self.entry.entry_id, self.hass.data[DOMAIN])

    async def test_platform_cleanup_failure_preserves_original_setup_error(self):
        self.hass.config_entries.async_forward_entry_setups.side_effect = RuntimeError(
            "platform setup failed"
        )
        self.hass.config_entries.async_unload_platforms.side_effect = RuntimeError(
            "platform cleanup failed"
        )
        with patch.object(integration, "EVChargeCoordinator", return_value=self.coordinator):
            with self.assertRaisesRegex(RuntimeError, "platform setup failed"):
                await integration.async_setup_entry(self.hass, self.entry)

        self.hass.config_entries.async_unload_platforms.assert_awaited_once_with(
            self.entry, integration.PLATFORMS
        )
        self.coordinator.async_shutdown.assert_awaited_once()
        self.assertNotIn(self.entry.entry_id, self.hass.data[DOMAIN])

    async def test_successful_setup_keeps_coordinator_registered(self):
        with patch.object(integration, "EVChargeCoordinator", return_value=self.coordinator):
            result = await integration.async_setup_entry(self.hass, self.entry)

        self.assertTrue(result)
        self.assertIs(self.hass.data[DOMAIN][self.entry.entry_id], self.coordinator)
        self.hass.http.register_view.assert_not_called()
        self.coordinator.async_shutdown.assert_not_awaited()
        self.entry.async_on_unload.assert_called_once()


    async def test_unload_entry_shuts_down_and_removes_profile(self):
        self.hass.data[DOMAIN] = {"profile-1": self.coordinator}
        result = await integration.async_unload_entry(self.hass, self.entry)

        self.assertTrue(result)
        self.hass.config_entries.async_unload_platforms.assert_awaited_once_with(
            self.entry, integration.PLATFORMS
        )
        self.coordinator.async_shutdown.assert_awaited_once()
        self.assertNotIn(self.entry.entry_id, self.hass.data[DOMAIN])

    async def test_failed_platform_unload_keeps_coordinator_registered(self):
        self.hass.data[DOMAIN] = {"profile-1": self.coordinator}
        self.hass.config_entries.async_unload_platforms.return_value = False

        result = await integration.async_unload_entry(self.hass, self.entry)

        self.assertFalse(result)
        self.coordinator.async_shutdown.assert_not_awaited()
        self.assertIs(self.hass.data[DOMAIN][self.entry.entry_id], self.coordinator)

    async def test_restart_restores_pending_session_and_resumes_when_charger_is_on(self):
        from datetime import datetime, timezone
        import custom_components.ev_charge_tracker.coordinator as coordinator_module
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY, CONF_ENERGY_ENTITY, CONF_FINALIZATION,
            FINALIZE_IMMEDIATE,
        )

        restored_session = {
            "started_at": "2026-11-19T08:00:00+00:00",
            "ended_at": "2026-11-19T09:00:00+00:00",
            "status": "pending_finalization",
            "energy_kwh": 12.4,
            "energy_valid": True,
            "curve_samples": [
                {"at": "2026-11-19T08:10:00+00:00", "soc_pct": 45.0, "power_kw": 7.2, "energy_kwh": 1.0}
            ],
            "energy_efficiency": {"status": "in_progress", "efficiency_pct": 90.0},
        }
        coordinator = object.__new__(coordinator_module.EVChargeCoordinator)
        coordinator.store = SimpleNamespace(async_load=AsyncMock(return_value={
            "status": "pending_finalization",
            "session": restored_session,
            "latest": None,
            "history": [{"session_id": "previous", "energy_kwh": 8.0, "energy_valid": True}],
            "vampire_drain_samples": [
                {"at": "2026-12-23T10:00:00+00:00", "soc_pct": 70.0},
                {"at": "2026-12-23T10:05:00+00:00", "soc_pct": 69.9},
                {"at": "2026-12-23T10:10:00+00:00", "soc_pct": 69.8},
                {"at": "2026-12-23T10:15:00+00:00", "soc_pct": 69.7},
            ],
            "vampire_drain": {"status": "collecting", "sample_count": 4},
            "diagnostic": "restored",
        }))
        coordinator.data = {
            "status": "idle", "session": None, "latest": None,
            "history": [], "diagnostic": "",
        }
        coordinator.config = {
            CONF_CHARGING_ENTITY: "binary_sensor.charger",
            CONF_ENERGY_ENTITY: "sensor.energy",
            CONF_FINALIZATION: FINALIZE_IMMEDIATE,
        }
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=Mock(return_value=SimpleNamespace(state="on", last_updated=coordinator_module.dt_util.utcnow())))
        )
        coordinator._unsub = []
        coordinator._async_save = AsyncMock()
        coordinator._capture_initial_tariff_prices = Mock()
        unsubscribe = Mock()
        unsubscribe_report = Mock()

        with patch.object(
            coordinator_module, "async_track_state_change_event",
            return_value=unsubscribe,
        ), patch.object(
            coordinator_module, "async_track_state_report_event",
            return_value=unsubscribe_report,
        ):
            await coordinator.async_setup()

        self.assertIs(coordinator.data["session"], restored_session)
        self.assertEqual(restored_session["ended_at"], "2026-11-19T09:00:00+00:00")
        self.assertEqual(restored_session["status"], "pending_finalization")
        self.assertEqual(coordinator.data["status"], "pending_finalization")
        self.assertEqual(coordinator.data["history"][0]["session_id"], "previous")
        self.assertEqual(restored_session["curve_samples"][0]["soc_pct"], 45.0)
        self.assertEqual(restored_session["energy_efficiency"]["efficiency_pct"], 90.0)
        self.assertEqual(coordinator.data["vampire_drain"]["sample_count"], 4)
        self.assertEqual(coordinator.data["history"][0]["energy_kwh"], 8.0)
        coordinator._async_save.assert_awaited_once()
        coordinator._capture_initial_tariff_prices.assert_called_once()
        self.assertEqual(coordinator._unsub, [unsubscribe, unsubscribe_report])

    async def test_restart_with_unknown_charger_state_preserves_restored_session(self):
        import custom_components.ev_charge_tracker.coordinator as coordinator_module
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY, CONF_ENERGY_ENTITY,
        )

        restored_session = {
            "started_at": "2026-11-19T08:00:00+00:00",
            "ended_at": None,
            "status": "charging",
        }
        coordinator = object.__new__(coordinator_module.EVChargeCoordinator)
        coordinator.store = SimpleNamespace(async_load=AsyncMock(return_value={
            "status": "charging",
            "session": restored_session,
            "latest": None,
            "history": [],
            "diagnostic": "restored",
        }))
        coordinator.data = {
            "status": "idle", "session": None, "latest": None,
            "history": [], "diagnostic": "",
        }
        coordinator.config = {
            CONF_CHARGING_ENTITY: "binary_sensor.charger",
            CONF_ENERGY_ENTITY: "sensor.energy",
        }
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=Mock(return_value=SimpleNamespace(state="unavailable")))
        )
        coordinator._unsub = []
        coordinator._async_save = AsyncMock()
        unsubscribe = Mock()
        unsubscribe_report = Mock()

        with patch.object(
            coordinator_module, "async_track_state_change_event",
            return_value=unsubscribe,
        ), patch.object(
            coordinator_module, "async_track_state_report_event",
            return_value=unsubscribe_report,
        ):
            await coordinator.async_setup()

        self.assertIs(coordinator.data["session"], restored_session)
        self.assertIsNone(restored_session["ended_at"])
        self.assertEqual(coordinator.data["status"], "charging")
        coordinator._async_save.assert_not_awaited()
        self.assertEqual(coordinator._unsub, [unsubscribe, unsubscribe_report])

    async def test_restart_off_does_not_infer_a_charger_stop_without_transition(self):
        import custom_components.ev_charge_tracker.coordinator as coordinator_module
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY, CONF_ENERGY_ENTITY, CONF_FINALIZATION,
            FINALIZE_IMMEDIATE,
        )

        restored_session = {
            "started_at": "2026-11-19T08:00:00+00:00",
            "ended_at": None,
            "status": "charging",
            "energy_valid": False,
        }
        coordinator = object.__new__(coordinator_module.EVChargeCoordinator)
        coordinator.store = SimpleNamespace(async_load=AsyncMock(return_value={
            "status": "charging",
            "session": restored_session,
            "latest": None,
            "history": [{"session_id": "older-session"}],
            "diagnostic": "restored",
        }))
        coordinator.data = {
            "status": "idle", "session": None, "latest": None,
            "history": [], "diagnostic": "",
        }
        coordinator.config = {
            CONF_CHARGING_ENTITY: "binary_sensor.charger",
            CONF_ENERGY_ENTITY: "sensor.energy",
            CONF_FINALIZATION: FINALIZE_IMMEDIATE,
        }
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=Mock(return_value=SimpleNamespace(state="off", last_updated=coordinator_module.dt_util.utcnow())))
        )
        coordinator._unsub = []
        coordinator._async_save = AsyncMock()
        coordinator._try_finalize = Mock()
        coordinator._capture_initial_tariff_prices = Mock()
        unsubscribe = Mock()
        unsubscribe_report = Mock()

        with patch.object(
            coordinator_module, "async_track_state_change_event",
            return_value=unsubscribe,
        ), patch.object(
            coordinator_module, "async_track_state_report_event",
            return_value=unsubscribe_report,
        ):
            await coordinator.async_setup()

        self.assertIsNone(restored_session["ended_at"])
        self.assertEqual(restored_session["status"], "charging")
        self.assertEqual(coordinator.data["status"], "charging")
        self.assertEqual(coordinator.data["history"][0]["session_id"], "older-session")
        coordinator._try_finalize.assert_called_once()
        coordinator._async_save.assert_awaited_once()

    async def test_delayed_energy_reading_after_stop_is_captured_before_finalization(self):
        from datetime import datetime, timedelta, timezone
        import custom_components.ev_charge_tracker.coordinator as coordinator_module
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY, CONF_ENERGY_ENTITY, CONF_FINALIZATION,
            FINALIZE_IMMEDIATE,
        )

        stopped_at = datetime.now(timezone.utc) - timedelta(minutes=2)
        coordinator = object.__new__(coordinator_module.EVChargeCoordinator)
        coordinator.config = {
            CONF_CHARGING_ENTITY: "binary_sensor.charger",
            CONF_ENERGY_ENTITY: "sensor.energy",
            CONF_FINALIZATION: FINALIZE_IMMEDIATE,
        }
        coordinator.data = {
            "status": "pending_finalization",
            "session": {
                "started_at": (stopped_at - timedelta(hours=1)).isoformat(),
                "ended_at": stopped_at.isoformat(),
                "energy_kwh": 0.0,
                "energy_valid": False,
                "last_energy_sample_kwh": 20.0,
                "last_energy_sample_at": (stopped_at - timedelta(minutes=1)).isoformat(),
                "cost_complete": False,
                "tariff_breakdown": {},
            },
            "latest": None,
            "history": [],
            "diagnostic": "",
        }
        energy_state = SimpleNamespace(
            state="22.5",
            attributes={"unit_of_measurement": "kWh"},
            last_updated=datetime.now(timezone.utc),
        )
        charger_state = SimpleNamespace(state="off", last_updated=datetime.now(timezone.utc))
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: (
                charger_state if entity_id == "binary_sensor.charger" else energy_state
            )),
            async_create_task=lambda coroutine: asyncio.create_task(coroutine),
        )
        coordinator.async_set_updated_data = Mock()
        coordinator._async_save = AsyncMock()
        coordinator.store = SimpleNamespace(async_delay_save=Mock())
        coordinator._capture_measurements = Mock(
            side_effect=lambda entity_id, value: coordinator.data["session"].update({
                "energy_kwh": 2.5, "energy_valid": True,
                "last_energy_sample_kwh": 22.5,
            })
        )
        coordinator._try_finalize = Mock()

        coordinator._handle_state_change(SimpleNamespace(data={
            "entity_id": "sensor.energy",
            "new_state": energy_state,
        }))
        # Let the task scheduled by Home Assistant's async_create_task run;
        # otherwise the AsyncMock coroutine is created but never awaited.
        await asyncio.sleep(0)

        coordinator._capture_measurements.assert_called_once_with("sensor.energy", "22.5")
        coordinator._try_finalize.assert_called_once()
        coordinator.async_set_updated_data.assert_called_once()
        coordinator.store.async_delay_save.assert_called_once()
        coordinator._async_save.assert_not_awaited()
        self.assertEqual(coordinator.data["session"]["energy_kwh"], 2.5)
        self.assertTrue(coordinator.data["session"]["energy_valid"])

    async def test_coordinator_shutdown_ignores_already_removed_listener(self):
        from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator

        coordinator = object.__new__(EVChargeCoordinator)
        already_removed = Mock(side_effect=ValueError("listener already removed"))
        remaining_listener = Mock()
        coordinator._unsub = [already_removed, remaining_listener]
        coordinator._async_save = AsyncMock()

        with patch.object(
            coordinator_module.DataUpdateCoordinator,
            "async_shutdown",
            new_callable=AsyncMock,
        ):
            await coordinator.async_shutdown()

        already_removed.assert_called_once()
        remaining_listener.assert_called_once()
        coordinator._async_save.assert_awaited_once()
        self.assertEqual(coordinator._unsub, [])

    async def test_coordinator_shutdown_unsubscribes_only_once(self):
        from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator

        coordinator = object.__new__(EVChargeCoordinator)
        unsubscribe = Mock()
        coordinator._unsub = [unsubscribe]
        coordinator._async_save = AsyncMock()

        with patch.object(
            coordinator_module.DataUpdateCoordinator,
            "async_shutdown",
            new_callable=AsyncMock,
        ):
            await coordinator.async_shutdown()
            await coordinator.async_shutdown()

        unsubscribe.assert_called_once()
        self.assertEqual(coordinator._unsub, [])
        self.assertEqual(coordinator._async_save.await_count, 1)




    async def test_restart_restores_public_session_without_resetting_energy_or_duplicating_history(self):
        import json
        from datetime import datetime, timezone
        import custom_components.ev_charge_tracker.coordinator as coordinator_module
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY, CONF_ENERGY_ENTITY, CONF_PLUGGED_ENTITY,
            CONF_PUBLIC_CHARGING_ENTITY, CONF_PUBLIC_POWER_ENTITY,
            CONF_PUBLIC_AC_CABLE_ENTITY, CONF_PUBLIC_DC_CABLE_ENTITY,
            CONF_PUBLIC_SOC_ENTITY, CONF_PUBLIC_VOLTAGE_ENTITY,
            CONF_PUBLIC_CURRENT_ENTITY,
        )

        now = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)
        old_stop_candidate = "2026-12-24T14:59:00+00:00"
        restored_session = {
            "started_at": "2026-12-24T14:00:00+00:00",
            "ended_at": None,
            "status": "charging",
            "location_type": "public",
            "charging_type": "dc",
            "public_energy_kwh": 3.25,
            "public_covered_seconds": 900.0,
            "public_measurement_gaps": [{"at": "2026-12-24T14:20:00+00:00", "duration_seconds": 700}],
            "public_last_power_kw": 50.0,
            "public_last_power_at": "2026-12-24T14:45:00+00:00",
            "public_soc_start": 40.0,
            "public_soc_last": 55.0,
            "public_stop_candidate_at": old_stop_candidate,
        }
        previous_record = {"session_id": "older", "location_type": "public", "energy_kwh": 1.1}
        coordinator = object.__new__(coordinator_module.EVChargeCoordinator)
        coordinator.store = SimpleNamespace(async_load=AsyncMock(return_value={
            "status": "charging",
            "session": restored_session,
            "latest": previous_record,
            "history": [previous_record],
            "diagnostic": "Carga pública detectada",
        }))
        coordinator.data = {
            "status": "idle", "session": None, "latest": None,
            "history": [], "diagnostic": "",
        }
        coordinator.config = {
            CONF_CHARGING_ENTITY: "binary_sensor.v2c_charging",
            CONF_ENERGY_ENTITY: "sensor.v2c_energy",
            CONF_PLUGGED_ENTITY: "binary_sensor.v2c_cable",
            CONF_PUBLIC_CHARGING_ENTITY: "binary_sensor.car_charging",
            CONF_PUBLIC_POWER_ENTITY: "sensor.car_power",
            CONF_PUBLIC_AC_CABLE_ENTITY: "sensor.car_ac_cable",
            CONF_PUBLIC_DC_CABLE_ENTITY: "sensor.car_dc_cable",
            CONF_PUBLIC_SOC_ENTITY: "sensor.car_soc",
            CONF_PUBLIC_VOLTAGE_ENTITY: "sensor.car_voltage",
            CONF_PUBLIC_CURRENT_ENTITY: "sensor.car_current",
        }
        states = {
            "binary_sensor.v2c_charging": SimpleNamespace(state="off", last_reported=now, last_updated=now),
            "binary_sensor.v2c_cable": SimpleNamespace(state="off", last_reported=now, last_updated=now),
            "binary_sensor.car_charging": SimpleNamespace(state="on", last_reported=now, last_updated=now),
            "sensor.car_power": SimpleNamespace(state="50000", attributes={"unit_of_measurement": "W"}, last_reported=now, last_updated=now),
            "sensor.car_ac_cable": SimpleNamespace(state="Desconectado", last_reported=now, last_updated=now),
            "sensor.car_dc_cable": SimpleNamespace(state="Conectado", last_reported=now, last_updated=now),
            "sensor.car_soc": SimpleNamespace(state="55", attributes={"unit_of_measurement": "%"}, last_reported=now, last_updated=now),
            "sensor.car_voltage": SimpleNamespace(state="400", last_reported=now, last_updated=now),
            "sensor.car_current": SimpleNamespace(state="125", last_reported=now, last_updated=now),
        }
        coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: states.get(entity_id)))
        coordinator._unsub = []
        coordinator._async_save = AsyncMock()
        coordinator._refresh_battery_health = Mock()
        coordinator._refresh_vampire_drain = Mock()
        coordinator._try_finalize = Mock()
        unsubscribe_change = Mock()
        unsubscribe_report = Mock()

        with patch.object(coordinator_module, "async_track_state_change_event", return_value=unsubscribe_change), patch.object(
            coordinator_module, "async_track_state_report_event", return_value=unsubscribe_report
        ), patch.object(coordinator_module.dt_util, "utcnow", return_value=now):
            await coordinator.async_setup()

        self.assertIs(coordinator.data["session"], restored_session)
        self.assertEqual(coordinator.data["status"], "charging")
        self.assertEqual(restored_session["location_type"], "public")
        self.assertEqual(restored_session["charging_type"], "dc")
        self.assertEqual(restored_session["public_energy_kwh"], 3.25)
        self.assertEqual(restored_session["public_covered_seconds"], 900.0)
        self.assertEqual(restored_session["public_measurement_gaps"], [
            {"at": "2026-12-24T14:20:00+00:00", "duration_seconds": 700},
            {"from": "2026-12-24T14:45:00+00:00", "to": "2026-12-24T15:00:00+00:00", "duration_seconds": 900.0},
        ])
        self.assertNotIn("public_last_power_kw", restored_session)
        self.assertNotIn("public_last_power_at", restored_session)
        self.assertNotIn("public_stop_candidate_at", restored_session)
        self.assertEqual(coordinator.data["history"], [previous_record])
        self.assertIs(coordinator.data["latest"], previous_record)
        self.assertEqual(coordinator._unsub, [unsubscribe_change, unsubscribe_report])
        coordinator._async_save.assert_awaited_once()
        # The persisted payload must remain JSON-serializable by Home Assistant Store.
        json.dumps(coordinator.data)

    async def test_restart_detects_public_session_from_explicit_fresh_vehicle_and_v2c_signals(self):
        from datetime import datetime, timezone
        import custom_components.ev_charge_tracker.coordinator as coordinator_module
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY, CONF_ENERGY_ENTITY, CONF_PLUGGED_ENTITY,
            CONF_PUBLIC_CHARGING_ENTITY, CONF_PUBLIC_POWER_ENTITY,
            CONF_PUBLIC_AC_CABLE_ENTITY, CONF_PUBLIC_DC_CABLE_ENTITY,
            CONF_PUBLIC_SOC_ENTITY, CONF_PUBLIC_VOLTAGE_ENTITY,
            CONF_PUBLIC_CURRENT_ENTITY,
        )

        now = datetime(2026, 12, 24, 16, 0, tzinfo=timezone.utc)
        coordinator = object.__new__(coordinator_module.EVChargeCoordinator)
        coordinator.store = SimpleNamespace(async_load=AsyncMock(return_value={
            "status": "idle", "session": None, "latest": None,
            "history": [{"session_id": "older"}], "diagnostic": "Esperando una nueva carga",
        }))
        coordinator.data = {
            "status": "idle", "session": None, "latest": None,
            "history": [], "diagnostic": "",
        }
        coordinator.config = {
            CONF_CHARGING_ENTITY: "binary_sensor.v2c_charging",
            CONF_ENERGY_ENTITY: "sensor.v2c_energy",
            CONF_PLUGGED_ENTITY: "binary_sensor.v2c_cable",
            CONF_PUBLIC_CHARGING_ENTITY: "binary_sensor.car_charging",
            CONF_PUBLIC_POWER_ENTITY: "sensor.car_power",
            CONF_PUBLIC_AC_CABLE_ENTITY: "sensor.car_ac_cable",
            CONF_PUBLIC_DC_CABLE_ENTITY: "sensor.car_dc_cable",
            CONF_PUBLIC_SOC_ENTITY: "sensor.car_soc",
            CONF_PUBLIC_VOLTAGE_ENTITY: "sensor.car_voltage",
            CONF_PUBLIC_CURRENT_ENTITY: "sensor.car_current",
        }
        states = {
            "binary_sensor.v2c_charging": SimpleNamespace(state="off", last_reported=now, last_updated=now),
            "binary_sensor.v2c_cable": SimpleNamespace(state="off", last_reported=now, last_updated=now),
            "binary_sensor.car_charging": SimpleNamespace(state="on", last_reported=now, last_updated=now),
            "sensor.car_power": SimpleNamespace(state="0", attributes={"unit_of_measurement": "kW"}, last_reported=now, last_updated=now),
            "sensor.car_ac_cable": SimpleNamespace(state="Desconectado", last_reported=now, last_updated=now),
            "sensor.car_dc_cable": SimpleNamespace(state="Conectado", last_reported=now, last_updated=now),
            "sensor.car_soc": SimpleNamespace(state="62", attributes={"unit_of_measurement": "%"}, last_reported=now, last_updated=now),
            "sensor.car_voltage": SimpleNamespace(state="400", last_reported=now, last_updated=now),
            "sensor.car_current": SimpleNamespace(state="0", last_reported=now, last_updated=now),
        }
        coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: states.get(entity_id)))
        coordinator._unsub = []
        coordinator._async_save = AsyncMock()
        coordinator._refresh_battery_health = Mock()
        coordinator._refresh_vampire_drain = Mock()
        coordinator._try_finalize = Mock()
        unsubscribe_change = Mock()
        unsubscribe_report = Mock()

        with patch.object(coordinator_module, "async_track_state_change_event", return_value=unsubscribe_change), patch.object(
            coordinator_module, "async_track_state_report_event", return_value=unsubscribe_report
        ), patch.object(coordinator_module.dt_util, "utcnow", return_value=now):
            await coordinator.async_setup()

        session = coordinator.data["session"]
        self.assertIsNotNone(session)
        self.assertEqual(session["location_type"], "public")
        self.assertEqual(session["charging_type"], "dc")
        self.assertEqual(session["soc_start"], 62.0)
        self.assertEqual(session["public_energy_kwh"], 0.0)
        self.assertEqual(coordinator.data["status"], "charging")
        self.assertEqual(coordinator.data["history"], [{"session_id": "older"}])
        coordinator._async_save.assert_awaited_once()

if __name__ == "__main__":
    unittest.main()
