"""Session finalization regression tests."""

import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.charging_analytics import build_charging_analytics


class SessionFinalizationTests(unittest.TestCase):
    def make_coordinator(self, session):
        coordinator = object.__new__(EVChargeCoordinator)
        from custom_components.ev_charge_tracker.const import CONF_FINALIZATION, FINALIZE_IMMEDIATE
        coordinator.config = {CONF_FINALIZATION: FINALIZE_IMMEDIATE}
        coordinator.data = {
            "status": "pending_finalization",
            "session": session,
            "latest": None,
            "history": [],
            "diagnostic": "Carga pendiente",
        }
        return coordinator

    def test_confirmed_v2c_domestic_session_is_classified_as_ac_without_vehicle_cable_sensors(self):
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY, CONF_ENERGY_ENTITY, CONF_ENERGY_MODE,
            CONF_PLUGGED_ENTITY,
        )
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {
            CONF_CHARGING_ENTITY: "binary_sensor.v2c_charging",
            CONF_PLUGGED_ENTITY: "binary_sensor.v2c_plugged",
            CONF_ENERGY_ENTITY: "sensor.v2c_energy",
            CONF_ENERGY_MODE: "cumulative",
        }
        coordinator._public_entity_value_from_id = lambda entity_id: True
        coordinator._public_entity_value = lambda config_key: None

        metadata = coordinator._domestic_efficiency_metadata()

        self.assertEqual(metadata["location_type"], "domestic")
        self.assertEqual(metadata["charging_type"], "ac")
        self.assertEqual(metadata["energy_measurement_point"], "domestic_ac_meter")
        self.assertTrue(metadata["energy_measurement_point_verified"])

    def test_finalize_persists_categorized_domestic_ac_efficiency_end_to_end(self):
        from custom_components.ev_charge_tracker.const import CONF_BATTERY_REFERENCE_CAPACITY_KWH

        session = {
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T11:00:00+00:00",
            "status": "pending_finalization",
            "location_type": "domestic",
            "charging_type": "ac",
            "energy_measurement_point": "domestic_ac_meter",
            "energy_measurement_point_verified": True,
            "energy_kwh": 20.0,
            "energy_valid": True,
            "soc_start": 40.0,
            "soc_last": 60.0,
            "soc_last_at": "2026-11-19T10:59:00+00:00",
            "soc_max": 60.0,
            "soc_max_at": "2026-11-19T10:59:00+00:00",
            "price_per_kwh": 0.2,
            "cost_complete": True,
            "tariff_breakdown": {},
            "power_samples": [],
            "learning_power_samples": [],
            "price_samples": [],
        }
        coordinator = self.make_coordinator(session)
        coordinator.config[CONF_BATTERY_REFERENCE_CAPACITY_KWH] = 80.0
        coordinator._read_energy_kwh = Mock(return_value=20.0)
        coordinator._refresh_battery_health = Mock()

        coordinator._finalize()

        result = coordinator.data["latest"]["categorized_energy_efficiency"]
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["category"], "domestic_ac")
        self.assertEqual(result["measurement_point"], "domestic_ac_meter")
        self.assertEqual(result["input_energy_kwh"], 20.0)
        self.assertEqual(result["battery_energy_kwh"], 16.0)
        self.assertEqual(result["losses_kwh"], 4.0)
        self.assertEqual(result["efficiency_pct"], 80.0)
        self.assertEqual(coordinator.data["history"][0]["categorized_energy_efficiency"], result)
        self.assertIsNone(coordinator.data["session"])

    def test_finalize_adds_one_history_record_and_clears_active_session(self):
        session = {
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T11:00:00+00:00",
            "status": "pending_finalization",
            "energy_kwh": 12.5,
            "energy_valid": True,
            "price_per_kwh": 0.2,
            "cost_complete": True,
            "tariff_breakdown": {},
            "soc_max": 80.0,
            "soc_last": 77.0,
            "soc_last_at": "2026-11-19T10:59:00+00:00",
            "soc_end": None,
        }
        coordinator = self.make_coordinator(session)
        from custom_components.ev_charge_tracker.const import CONF_FINALIZATION, FINALIZE_ODOMETER
        coordinator.config[CONF_FINALIZATION] = FINALIZE_ODOMETER

        coordinator._finalize()

        self.assertIsNone(coordinator.data["session"])
        self.assertEqual(coordinator.data["status"], "idle")
        self.assertEqual(len(coordinator.data["history"]), 1)
        self.assertEqual(coordinator.data["latest"]["energy_kwh"], 12.5)
        self.assertEqual(coordinator.data["latest"]["cost"], 2.5)
        self.assertEqual(coordinator.data["latest"]["soc_end"], 77.0)
        self.assertEqual(
            coordinator.data["latest"]["session_id"],
            "2026-11-19T10:00:00+00:00",
        )

    def test_odometer_workflow_uses_recent_maximum_when_latest_soc_is_stale(self):
        coordinator = self.make_coordinator({
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T11:00:00+00:00",
            "energy_kwh": 8.0,
            "energy_valid": True,
            "price_per_kwh": 0.2,
            "cost_complete": True,
            "tariff_breakdown": {},
            "soc_max": 91.5,
            "soc_max_at": "2026-11-19T10:59:00+00:00",
            "soc_last": 84.0,
            "soc_last_at": "2026-11-19T10:20:00+00:00",
        })

        from custom_components.ev_charge_tracker.const import CONF_FINALIZATION, FINALIZE_ODOMETER
        coordinator.config[CONF_FINALIZATION] = FINALIZE_ODOMETER
        coordinator._finalize()

        self.assertEqual(coordinator.data["latest"]["soc_end"], 91.5)

    def test_cable_disconnect_finalization_preserves_session_maximum_soc(self):
        coordinator = self.make_coordinator({
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T11:00:00+00:00",
            "finalization_reason": "cable_disconnected",
            "energy_kwh": 8.0,
            "energy_valid": True,
            "price_per_kwh": 0.2,
            "cost_complete": True,
            "tariff_breakdown": {},
            "soc_max": 91.5,
            "soc_max_at": "2026-11-19T10:20:00+00:00",
            "soc_last": 84.0,
            "soc_last_at": "2026-11-19T10:20:00+00:00",
        })

        coordinator._finalize()

        self.assertEqual(coordinator.data["latest"]["soc_end"], 91.5)

    def test_soc_reported_during_finalization_grace_is_saved(self):
        coordinator = self.make_coordinator({
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T11:00:00+00:00",
            "energy_kwh": 3.0,
            "energy_valid": True,
            "price_per_kwh": 0.1,
            "cost_complete": True,
            "tariff_breakdown": {},
            "soc_last": 85.0,
            "soc_last_at": "2026-11-19T11:02:00+00:00",
        })

        coordinator._finalize()

        self.assertEqual(coordinator.data["latest"]["soc_end"], 85.0)

    def test_unchanged_soc_last_reported_is_captured_during_the_session(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.const import CONF_SOC_ENTITY
        from custom_components.ev_charge_tracker import coordinator as coordinator_module

        now = datetime(2026, 11, 19, 10, 30, tzinfo=timezone.utc)
        session = {
            "started_at": "2026-11-19T10:00:00+00:00",
            "soc_start": 90.0,
            "soc_max": 90.0,
            "soc_last": None,
            "soc_last_at": None,
        }
        coordinator = self.make_coordinator(session)
        coordinator.config[CONF_SOC_ENTITY] = "sensor.soc"
        coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: SimpleNamespace(
            state="90",
            last_updated=now - timedelta(minutes=20),
            last_reported=now,
            attributes={"unit_of_measurement": "%"},
        )))
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=now):
            coordinator._capture_soc_observation()
        self.assertEqual(session["soc_last"], 90.0)
        self.assertEqual(session["soc_last_at"], now.isoformat())
        self.assertEqual(session["soc_max_at"], now.isoformat())

    def test_unchanged_soc_report_does_not_mutate_session_or_request_persistence(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.const import CONF_SOC_ENTITY
        from custom_components.ev_charge_tracker import coordinator as coordinator_module

        now = datetime(2026, 11, 19, 10, 30, tzinfo=timezone.utc)
        old = now - timedelta(minutes=2)
        session = {
            "started_at": "2026-11-19T10:00:00+00:00",
            "soc_start": 90.0,
            "soc_max": 90.0,
            "soc_max_at": old.isoformat(),
            "soc_last": 90.0,
            "soc_last_at": old.isoformat(),
        }
        coordinator = self.make_coordinator(session)
        coordinator.config[CONF_SOC_ENTITY] = "sensor.soc"
        coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: SimpleNamespace(
            state="90",
            last_updated=old,
            last_reported=now,
            attributes={"unit_of_measurement": "%"},
        )))
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=now):
            persisted_change = coordinator._capture_soc_observation()

        self.assertFalse(persisted_change)
        self.assertEqual(session["soc_last_at"], old.isoformat())
        self.assertEqual(session["soc_max_at"], old.isoformat())

    def test_finalize_uses_fresh_unchanged_soc_report_as_end_soc(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.const import CONF_SOC_ENTITY
        from custom_components.ev_charge_tracker import coordinator as coordinator_module

        started = datetime(2026, 11, 19, 10, 0, tzinfo=timezone.utc)
        observed = datetime(2026, 11, 19, 10, 59, tzinfo=timezone.utc)
        ended = datetime(2026, 11, 19, 11, 0, tzinfo=timezone.utc)
        session = {
            "started_at": started.isoformat(),
            "ended_at": ended.isoformat(),
            "energy_kwh": 12.5,
            "energy_valid": True,
            "price_per_kwh": 0.2,
            "cost_complete": True,
            "tariff_breakdown": {},
            "soc_start": 90.0,
            "soc_max": 90.0,
            "soc_max_at": (started + timedelta(minutes=1)).isoformat(),
            "soc_last": 90.0,
            "soc_last_at": (started + timedelta(minutes=1)).isoformat(),
        }
        coordinator = self.make_coordinator(session)
        coordinator.config[CONF_SOC_ENTITY] = "sensor.soc"
        coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: SimpleNamespace(
            state="90",
            last_updated=started + timedelta(minutes=1),
            last_reported=observed,
            attributes={"unit_of_measurement": "%"},
        )))
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=ended):
            coordinator._finalize()

        self.assertEqual(coordinator.data["latest"]["soc_end"], 90.0)
        self.assertEqual(coordinator.data["latest"]["soc_last_at"], observed.isoformat())

    def test_start_soc_is_not_reused_as_end_soc_without_a_post_start_report(self):
        coordinator = self.make_coordinator({
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T11:00:00+00:00",
            "energy_kwh": 32.5,
            "energy_valid": True,
            "price_per_kwh": 0.2,
            "cost_complete": True,
            "tariff_breakdown": {},
            "soc_start": 90.0,
            "soc_max": 90.0,
            "soc_last": None,
            "soc_last_at": None,
        })

        coordinator._finalize()

        self.assertEqual(coordinator.data["latest"]["soc_start"], 90.0)
        self.assertIsNone(coordinator.data["latest"]["soc_end"])

    def test_stale_final_soc_is_not_saved(self):
        coordinator = self.make_coordinator({
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T11:00:00+00:00",
            "energy_kwh": 3.0,
            "energy_valid": True,
            "price_per_kwh": 0.1,
            "cost_complete": True,
            "tariff_breakdown": {},
            "soc_last": 84.0,
            "soc_last_at": "2026-11-19T10:40:00+00:00",
        })

        coordinator._finalize()

        self.assertIsNone(coordinator.data["latest"]["soc_end"])

    def test_repeated_finalize_does_not_duplicate_history(self):
        coordinator = self.make_coordinator({
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T11:00:00+00:00",
            "energy_kwh": 3.0,
            "energy_valid": True,
            "price_per_kwh": 0.1,
            "cost_complete": True,
            "tariff_breakdown": {},
        })

        coordinator._finalize()
        first_record = coordinator.data["latest"]
        coordinator._finalize()

        self.assertEqual(len(coordinator.data["history"]), 1)
        self.assertIs(coordinator.data["latest"], first_record)

    def test_finalize_replaces_existing_history_record_for_restored_active_session(self):
        started_at = "2026-11-19T10:00:00+00:00"
        previous_record = {
            "session_id": started_at,
            "started_at": started_at,
            "ended_at": "2026-11-19T11:00:00+00:00",
            "energy_kwh": 2.0,
            "energy_valid": True,
            "status": "completed",
        }
        coordinator = self.make_coordinator({
            "started_at": started_at,
            "ended_at": "2026-11-19T11:00:00+00:00",
            "energy_kwh": 3.0,
            "energy_valid": True,
            "price_per_kwh": 0.1,
            "cost_complete": True,
            "tariff_breakdown": {},
        })
        coordinator.data["history"] = [previous_record, {"session_id": "older-session"}]

        coordinator._finalize()

        matching = [
            item for item in coordinator.data["history"]
            if item.get("session_id") == started_at
        ]
        self.assertEqual(len(matching), 1)
        self.assertEqual(matching[0]["energy_kwh"], 3.0)
        self.assertEqual(coordinator.data["history"][1]["session_id"], "older-session")

    def test_repeated_finalization_contributes_exactly_one_analytics_session(self):
        coordinator = self.make_coordinator({
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T11:00:00+00:00",
            "duration_seconds": 3600,
            "energy_kwh": 12.0,
            "energy_valid": True,
            "price_per_kwh": 0.2,
            "known_cost": 2.4,
            "priced_energy_kwh": 12.0,
            "cost_complete": True,
            "currency": "EUR",
            "tariff_breakdown": {},
            "soc_start": 40.0,
            "soc_end": 55.0,
        })

        coordinator._finalize()
        coordinator._finalize()
        analytics = build_charging_analytics(coordinator.data["history"])

        self.assertEqual(len(coordinator.data["history"]), 1)
        self.assertEqual(analytics["session_count"], 1)
        self.assertEqual(analytics["monthly"]["2026-11"]["sessions"], 1)
        self.assertEqual(analytics["monthly"]["2026-11"]["energy_kwh"], 12.0)
        self.assertEqual(analytics["monthly"]["2026-11"]["known_cost"], 2.4)

    def test_partial_cost_keeps_known_amount_without_claiming_full_total(self):
        coordinator = self.make_coordinator({
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T11:00:00+00:00",
            "energy_kwh": 10.0,
            "energy_valid": True,
            "price_per_kwh": None,
            "cost_complete": False,
            "priced_energy_kwh": 5.0,
            "unpriced_energy_kwh": 5.0,
            "tariff_breakdown": {
                "Known period": {
                    "energy_kwh": 5.0,
                    "cost": 0.5,
                    "price_per_kwh": 0.1,
                }
            },
            "currency": "EUR",
        })

        coordinator._finalize()

        record = coordinator.data["latest"]
        self.assertIsNone(record["cost"])
        self.assertEqual(record["known_cost"], 0.5)
        self.assertEqual(record["cost_status"], "partial")
        self.assertEqual(record["priced_energy_kwh"], 5.0)
        self.assertEqual(record["unpriced_energy_kwh"], 5.0)
        self.assertEqual(record["currency"], "EUR")



    def test_learned_power_uses_independent_samples_and_zero_power_breaks_pauses(self):
        from datetime import datetime, timezone

        start = datetime(2026, 11, 19, 10, 0, tzinfo=timezone.utc)
        samples = [
            {"at": (start + timedelta(minutes=0)).isoformat(), "power_kw": 7.0},
            {"at": (start + timedelta(minutes=1)).isoformat(), "power_kw": 7.2},
            {"at": (start + timedelta(minutes=2)).isoformat(), "power_kw": 0.0},
            {"at": (start + timedelta(minutes=3)).isoformat(), "power_kw": 0.0},
            {"at": (start + timedelta(minutes=4)).isoformat(), "power_kw": 7.4},
            {"at": (start + timedelta(minutes=5)).isoformat(), "power_kw": 7.6},
            {"at": (start + timedelta(minutes=6)).isoformat(), "power_kw": 7.8},
        ]
        coordinator = self.make_coordinator({
            "started_at": start.isoformat(),
            "ended_at": (start + timedelta(minutes=7)).isoformat(),
            "energy_kwh": 3.0,
            "energy_valid": True,
            "price_per_kwh": 0.2,
            "cost_complete": True,
            "tariff_breakdown": {},
            # Tariff allocation may consume this rolling window independently.
            "power_samples": [{"at": samples[-1]["at"], "power_kw": 7.8}],
            "learning_power_samples": samples,
        })

        coordinator._finalize()

        record = coordinator.data["latest"]
        self.assertAlmostEqual(record["average_power_kw"], 7.433, places=2)
        self.assertNotIn("learning_power_samples", record)

    def test_missing_energy_is_not_fabricated_as_zero(self):
        coordinator = self.make_coordinator({
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T11:00:00+00:00",
            "energy_kwh": 0.0,
            "energy_valid": False,
            "price_per_kwh": 0.2,
            "cost_complete": True,
            "tariff_breakdown": {},
        })

        coordinator._finalize()

        record = coordinator.data["latest"]
        self.assertIsNone(record["cost"])
        self.assertFalse(record["energy_valid"])
        self.assertEqual(record["energy_kwh"], 0.0)
        self.assertEqual(len(coordinator.data["history"]), 1)


class FinalizationStrategyTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker import coordinator as coordinator_module
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY, CONF_FINALIZATION, CONF_ODOMETER_ENTITY,
            FINALIZE_IMMEDIATE, FINALIZE_MANUAL, FINALIZE_ODOMETER,
        )
        self.module = coordinator_module
        self.Mock = Mock
        self.now = coordinator_module.dt_util.utcnow()
        self.stopped_at = self.now - timedelta(minutes=2)
        self.config_keys = (CONF_CHARGING_ENTITY, CONF_FINALIZATION, CONF_ODOMETER_ENTITY)
        self.strategies = (FINALIZE_IMMEDIATE, FINALIZE_MANUAL, FINALIZE_ODOMETER)
        self.coordinator = object.__new__(EVChargeCoordinator)
        self.coordinator.config = {
            CONF_CHARGING_ENTITY: "binary_sensor.charger",
            CONF_ODOMETER_ENTITY: "sensor.odometer",
            CONF_FINALIZATION: FINALIZE_IMMEDIATE,
        }
        self.coordinator.data = {
            "session": {
                "started_at": (self.stopped_at - timedelta(hours=2)).isoformat(),
                "ended_at": self.stopped_at.isoformat(),
                "energy_valid": True,
                "odometer_start_km": 100.0,
                "soc_max": 85.0,
                "last_energy_sample_at": (self.stopped_at - timedelta(minutes=3)).isoformat(),
            },
            "diagnostic": "",
        }
        self.coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: (
                SimpleNamespace(state="off", last_updated=self.stopped_at)
                if entity_id == "binary_sensor.charger"
                else SimpleNamespace(state="off")
            ))
        )
        self.coordinator._finalize = Mock()
        self.coordinator._read_odometer = Mock(return_value=101.0)
        self.coordinator._energy_is_fresh = Mock(return_value=True)

    def test_immediate_strategy_waits_for_post_stop_grace_period(self):
        from datetime import timedelta
        self.coordinator.data["session"]["finalization_reason"] = "charger_stopped"
        with patch.object(self.module.dt_util, "utcnow", return_value=self.stopped_at + timedelta(seconds=30)):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertIn("validando estabilidad", self.coordinator.data["diagnostic"])

    def test_immediate_strategy_finalizes_after_grace_with_valid_energy(self):
        self.coordinator.data["session"]["finalization_reason"] = "charger_stopped"
        with patch.object(self.module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_called_once()

    def test_manual_strategy_never_auto_finalizes(self):
        from custom_components.ev_charge_tracker.const import CONF_FINALIZATION, FINALIZE_MANUAL
        self.coordinator.config[CONF_FINALIZATION] = FINALIZE_MANUAL
        self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertEqual(self.coordinator.data["diagnostic"], "Carga pendiente de confirmación manual")

    def test_odometer_strategy_accepts_increment_reported_before_stop(self):
        from datetime import timedelta
        from custom_components.ev_charge_tracker.const import CONF_FINALIZATION, FINALIZE_ODOMETER
        self.coordinator.config[CONF_FINALIZATION] = FINALIZE_ODOMETER
        old_state = SimpleNamespace(last_updated=self.stopped_at - timedelta(seconds=1))
        self.coordinator.hass.states.get = lambda entity_id: (SimpleNamespace(state="off", last_updated=self.now) if entity_id == "binary_sensor.charger" else old_state)
        self.coordinator._try_finalize()
        self.coordinator._finalize.assert_called_once()

    def test_odometer_strategy_finalizes_with_increased_fresh_reading_and_valid_soc(self):
        from datetime import timedelta
        from custom_components.ev_charge_tracker.const import CONF_FINALIZATION, FINALIZE_ODOMETER
        self.coordinator.config[CONF_FINALIZATION] = FINALIZE_ODOMETER
        fresh_state = SimpleNamespace(state="101", last_updated=self.stopped_at + timedelta(seconds=1), last_changed=self.stopped_at + timedelta(seconds=1), attributes={"unit_of_measurement": "km"})
        self.coordinator.hass.states.get = lambda entity_id: (SimpleNamespace(state="off", last_updated=self.now) if entity_id == "binary_sensor.charger" else fresh_state)
        self.coordinator._try_finalize()
        self.coordinator._finalize.assert_called_once()

    def test_odometer_strategy_accepts_zero_percent_soc(self):
        from datetime import timedelta
        from custom_components.ev_charge_tracker.const import CONF_FINALIZATION, FINALIZE_ODOMETER
        self.coordinator.config[CONF_FINALIZATION] = FINALIZE_ODOMETER
        self.coordinator.data["session"]["soc_max"] = 0
        fresh_state = SimpleNamespace(state="101", last_updated=self.stopped_at + timedelta(seconds=1), last_changed=self.stopped_at + timedelta(seconds=1), attributes={"unit_of_measurement": "km"})
        self.coordinator.hass.states.get = lambda entity_id: (
            SimpleNamespace(state="off", last_updated=self.now)
            if entity_id == "binary_sensor.charger"
            else fresh_state
        )
        self.coordinator._try_finalize()
        self.coordinator._finalize.assert_called_once()


if __name__ == "__main__":
    unittest.main()

class ManualFinalizeSafetyTests(unittest.IsolatedAsyncioTestCase):
    def make_coordinator(self, observations, safe=True):
        from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
        from custom_components.ev_charge_tracker.const import CONF_CHARGING_ENTITY

        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.data = {
            "session": {"ended_at": "2026-12-13T20:00:00+00:00"},
            "diagnostic": "",
        }
        coordinator.config = {CONF_CHARGING_ENTITY: "binary_sensor.charging"}
        coordinator._charging_entity_ids = Mock(return_value=["binary_sensor.charging"])
        coordinator._charging_observations = Mock(return_value=observations)
        coordinator._manual_finalization_safe = Mock(return_value=safe)
        coordinator._finalize = Mock()
        coordinator.async_set_updated_data = Mock()
        coordinator._schedule_save = Mock()
        coordinator._async_save = AsyncMock()
        return coordinator

    def make_safety_coordinator(self, charging_state, power_state=None, power_kw=None):
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
        from custom_components.ev_charge_tracker.const import CONF_CHARGING_ENTITY, CONF_POWER_ENTITY

        now = datetime.now(timezone.utc)
        states = {"binary_sensor.charging": SimpleNamespace(
            state=charging_state, last_reported=now, last_updated=now,
        )}
        config = {CONF_CHARGING_ENTITY: "binary_sensor.charging"}
        if power_state is not None:
            config[CONF_POWER_ENTITY] = "sensor.power"
            states["sensor.power"] = SimpleNamespace(
                state=power_state, last_reported=now, last_updated=now,
                attributes={"unit_of_measurement": "W"},
            )
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = config
        coordinator.hass = SimpleNamespace(states=SimpleNamespace(states=states, get=lambda entity_id: states.get(entity_id)))
        coordinator._read_power_kw = Mock(return_value=power_kw)
        return coordinator

    def test_shared_safety_gate_accepts_explicit_off_and_fresh_zero_power(self):
        coordinator = self.make_safety_coordinator("off", "0", 0.0)
        self.assertTrue(coordinator._manual_finalization_safe())

    def test_shared_safety_gate_rejects_unknown_or_unavailable_charging_signal(self):
        for state in ("unknown", "unavailable"):
            with self.subTest(state=state):
                coordinator = self.make_safety_coordinator(state, "0", 0.0)
                self.assertFalse(coordinator._manual_finalization_safe())

    def test_shared_safety_gate_rejects_missing_stale_or_invalid_power(self):
        from custom_components.ev_charge_tracker.const import CONF_POWER_ENTITY
        coordinator = self.make_safety_coordinator("off", "unavailable", None)
        self.assertFalse(coordinator._manual_finalization_safe())

        coordinator = self.make_safety_coordinator("off", "0", None)
        self.assertFalse(coordinator._manual_finalization_safe())

    def test_shared_safety_gate_rejects_power_above_50_w(self):
        coordinator = self.make_safety_coordinator("off", "75", 0.075)
        self.assertFalse(coordinator._manual_finalization_safe())

    async def test_manual_confirmation_is_blocked_if_charging_source_is_on(self):
        coordinator = self.make_coordinator(["on"], False)

        result = await coordinator.async_manual_finalize()

        self.assertFalse(result)
        coordinator._finalize.assert_not_called()
        coordinator._async_save.assert_not_awaited()
        coordinator._manual_finalization_safe.assert_called_once()

    async def test_manual_confirmation_is_blocked_if_power_is_active(self):
        coordinator = self.make_coordinator(["off"], False)

        result = await coordinator.async_manual_finalize()

        self.assertFalse(result)
        coordinator._finalize.assert_not_called()
        coordinator._async_save.assert_not_awaited()

    async def test_manual_confirmation_is_blocked_when_a_configured_signal_is_unavailable(self):
        coordinator = self.make_coordinator([], False)

        result = await coordinator.async_manual_finalize()

        self.assertFalse(result)
        coordinator._finalize.assert_not_called()
        coordinator._async_save.assert_not_awaited()

    async def test_manual_confirmation_commits_when_shared_safety_gate_passes(self):
        coordinator = self.make_coordinator(["off"], True)

        result = await coordinator.async_manual_finalize()

        self.assertTrue(result)
        coordinator._manual_finalization_safe.assert_called_once()
        coordinator._finalize.assert_called_once()
        coordinator._async_save.assert_awaited_once()



    def test_learned_power_normalizes_mixed_legacy_timezones(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator

        start = datetime(2026, 11, 19, 10, 0, tzinfo=timezone.utc)
        samples = [
            {"at": "2026-11-19T10:00:00", "power_kw": 7.0},
            {"at": "2026-11-19T10:01:00+00:00", "power_kw": 7.2},
            {"at": "malformed-timestamp", "power_kw": 7.4},
            {"at": "2026-11-19T10:03:00", "power_kw": 7.6},
        ]
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {}
        coordinator.data = {
            "status": "pending_finalization",
            "session": {
                "started_at": start.isoformat(),
                "ended_at": (start + timedelta(minutes=4)).isoformat(),
                "energy_kwh": 3.0,
                "energy_valid": True,
                "price_per_kwh": 0.2,
                "cost_complete": True,
                "tariff_breakdown": {},
                "learning_power_samples": samples,
            },
            "latest": None,
            "history": [],
        }

        coordinator._finalize()

        self.assertIn("average_power_kw", coordinator.data["latest"])
        self.assertGreater(coordinator.data["latest"]["average_power_kw"], 0)

    def test_stop_session_adds_learning_boundary_for_pause(self):
        from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator

        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.data = {
            "status": "charging",
            "session": {
                "started_at": "2026-11-19T10:00:00+00:00",
                "energy_kwh": 1.0,
                "energy_valid": True,
                # Legacy persisted sessions may not have the independent stream yet.
                "power_samples": [
                    {"at": "2026-11-19T10:00:00+00:00", "power_kw": 7.0},
                    {"at": "2026-11-19T10:01:00+00:00", "power_kw": 7.2},
                ],
            },
        }

        coordinator._stop_session()

        learning_samples = coordinator.data["session"]["learning_power_samples"]
        self.assertEqual([sample["power_kw"] for sample in learning_samples], [7.0, 7.2, 0.0])


class PowerSampleThrottlingTests(unittest.TestCase):
    def make_coordinator(self, session):
        from custom_components.ev_charge_tracker.const import CONF_FINALIZATION, FINALIZE_IMMEDIATE

        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {CONF_FINALIZATION: FINALIZE_IMMEDIATE}
        coordinator.data = {
            "status": "pending_finalization",
            "session": session,
            "latest": None,
            "history": [],
            "diagnostic": "",
        }
        return coordinator

    def test_routine_power_reports_are_limited_to_one_per_ten_seconds(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.coordinator import _should_capture_power_sample

        start = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
        samples = [{"at": start.isoformat(), "power_kw": 7.0}]
        self.assertFalse(_should_capture_power_sample(samples, 7.1, start + timedelta(seconds=5)))
        self.assertTrue(_should_capture_power_sample(samples, 7.1, start + timedelta(seconds=10)))

    def test_power_transition_to_zero_is_kept_immediately(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.coordinator import _should_capture_power_sample

        start = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
        samples = [{"at": start.isoformat(), "power_kw": 7.0}]
        self.assertTrue(_should_capture_power_sample(samples, 0.0, start + timedelta(seconds=2)))

    def test_power_transition_from_zero_to_charging_is_kept_immediately(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.coordinator import _should_capture_power_sample

        start = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
        samples = [{"at": start.isoformat(), "power_kw": 0.0}]
        self.assertTrue(_should_capture_power_sample(samples, 7.0, start + timedelta(seconds=2)))

    def test_repeated_zero_power_reports_are_throttled(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.coordinator import _should_capture_power_sample

        start = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
        samples = [{"at": start.isoformat(), "power_kw": 0.0}]
        self.assertFalse(_should_capture_power_sample(samples, 0.0, start + timedelta(seconds=5)))
        self.assertTrue(_should_capture_power_sample(samples, 0.0, start + timedelta(seconds=10)))

    def test_legacy_naive_sample_timestamp_is_supported(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.coordinator import _should_capture_power_sample

        start = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
        samples = [{"at": "2026-12-15T10:00:00", "power_kw": 7.0}]
        self.assertTrue(_should_capture_power_sample(samples, 7.0, start + timedelta(seconds=10)))

    def test_automatic_power_learning_estimates_energy_over_effective_duration(self):
        session = {
            "started_at": "2026-12-30T23:37:00+00:00",
            "ended_at": "2026-12-31T17:48:00+00:00",
            "status": "pending_finalization",
            "energy_kwh": 34.53,
            "energy_valid": True,
            "energy_meter_complete": True,
            "state_durations_seconds": {"charging": 27600, "paused": 37860, "stop": 0},
            "state_last_accounted_at": "2026-12-31T17:48:00+00:00",
            "price_per_kwh": 0.2,
            "cost_complete": True,
            "tariff_breakdown": {},
            "soc_max": 80.0,
        }
        coordinator = self.make_coordinator(session)
        from custom_components.ev_charge_tracker.const import CONF_POWER_SOURCE_MODE, POWER_SOURCE_AUTOMATIC
        coordinator.config[CONF_POWER_SOURCE_MODE] = POWER_SOURCE_AUTOMATIC

        coordinator._finalize()

        self.assertAlmostEqual(coordinator.data["latest"]["average_power_kw"], 4.504, places=3)
        self.assertEqual(coordinator.data["latest"]["average_power_source"], "energy_effective_time_estimate")
        self.assertEqual(coordinator.data["latest"]["energy_kwh"], 34.53)

    def test_automatic_power_learning_rejects_unproven_effective_time_and_partial_meter(self):
        for extra in (
            {"energy_meter_complete": True},
            {"energy_meter_complete": False, "state_durations_seconds": {"charging": 1800, "paused": 1800, "stop": 0},
             "state_last_accounted_at": "2026-11-19T11:00:00+00:00"},
        ):
            with self.subTest(extra=extra):
                session = {"started_at": "2026-11-19T10:00:00+00:00",
                    "ended_at": "2026-11-19T11:00:00+00:00",
                    "energy_kwh": 5.0, "energy_valid": True, **extra}
                coordinator = self.make_coordinator(session)
                coordinator._finalize()
                self.assertNotIn("average_power_kw", coordinator.data["latest"])

    def test_automatic_power_learning_rejects_implausible_average(self):
        session = {
            "started_at": "2026-11-19T10:00:00+00:00",
            "ended_at": "2026-11-19T10:30:00+00:00",
            "status": "pending_finalization",
            "energy_kwh": 588.46,
            "energy_valid": True,
            "energy_meter_complete": True,
            "state_durations_seconds": {"charging": 1800, "paused": 0, "stop": 0},
            "state_last_accounted_at": "2026-11-19T10:30:00+00:00",
            "price_per_kwh": 0.2,
            "cost_complete": True,
            "tariff_breakdown": {},
            "soc_max": 80.0,
        }
        coordinator = self.make_coordinator(session)
        from custom_components.ev_charge_tracker.const import CONF_POWER_SOURCE_MODE, POWER_SOURCE_AUTOMATIC
        coordinator.config[CONF_POWER_SOURCE_MODE] = POWER_SOURCE_AUTOMATIC

        coordinator._finalize()

        self.assertNotIn("average_power_kw", coordinator.data["latest"])


class CategorizedEfficiencyRefreshTests(unittest.TestCase):
    def test_domestic_efficiency_refreshes_while_session_is_active(self):
        from custom_components.ev_charge_tracker.const import CONF_BATTERY_REFERENCE_CAPACITY_KWH

        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0}
        coordinator.data = {
            "session": {
                "status": "charging",
                "location_type": "domestic",
                "charging_type": "ac",
                "energy_measurement_point": "domestic_ac_meter",
                "energy_measurement_point_verified": True,
                "energy_kwh": 10.0,
                "energy_valid": True,
                "soc_start": 40.0,
                "soc_last": 50.0,
            },
            "latest": None,
        }
        coordinator._read_energy_kwh = Mock(return_value=10.0)
        coordinator._read_soc = Mock(return_value=50.0)

        coordinator._refresh_categorized_energy_efficiency()

        result = coordinator.data["categorized_energy_efficiency"]
        self.assertEqual(result["status"], "in_progress")
        self.assertEqual(result["category"], "domestic_ac")
        self.assertEqual(result["input_energy_kwh"], 10.0)
        self.assertEqual(result["battery_energy_kwh"], 8.0)
        self.assertEqual(result["efficiency_pct"], 80.0)
        self.assertEqual(coordinator.data["session"]["categorized_energy_efficiency"], result)

    def test_public_efficiency_refreshes_from_fresh_charger_meter_and_vehicle_soc(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.const import (
            CONF_BATTERY_REFERENCE_CAPACITY_KWH,
            CONF_PUBLIC_ENERGY_ENTITY,
            CONF_PUBLIC_SOC_ENTITY,
        )

        now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
        meter = SimpleNamespace(
            state="10.0",
            last_reported=now,
            last_updated=now,
            attributes={"unit_of_measurement": "kWh"},
        )
        soc = SimpleNamespace(
            state="50",
            last_reported=now,
            last_updated=now,
            attributes={"unit_of_measurement": "%"},
        )
        states = {
            "sensor.public_meter": meter,
            "sensor.public_soc": soc,
        }
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0,
            CONF_PUBLIC_ENERGY_ENTITY: "sensor.public_meter",
            CONF_PUBLIC_SOC_ENTITY: "sensor.public_soc",
        }
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
        )
        coordinator.data = {
            "session": {
                "status": "charging",
                "location_type": "public",
                "charging_type": "dc",
                "energy_measurement_point": "public_dc_output",
                "energy_measurement_point_verified": True,
                "energy_input_kwh": 10.0,
                "energy_input_valid": True,
                "public_energy_valid": True,
                "measurement_quality": "validated",
                "soc_start": 40.0,
            },
            "latest": None,
        }

        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now):
            coordinator._refresh_categorized_energy_efficiency()

        result = coordinator.data["categorized_energy_efficiency"]
        self.assertEqual(result["status"], "in_progress")
        self.assertEqual(result["category"], "public_dc")
        self.assertEqual(result["input_energy_kwh"], 10.0)
        self.assertEqual(result["battery_energy_kwh"], 8.0)
        self.assertEqual(result["efficiency_pct"], 80.0)

    def test_public_efficiency_withholds_stale_meter_or_soc_during_active_session(self):
        from datetime import datetime, timedelta, timezone
        from custom_components.ev_charge_tracker.const import (
            CONF_BATTERY_REFERENCE_CAPACITY_KWH,
            CONF_PUBLIC_ENERGY_ENTITY,
            CONF_PUBLIC_SOC_ENTITY,
        )

        now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
        stale = now - timedelta(minutes=15)
        states = {
            "sensor.public_meter": SimpleNamespace(
                state="10.0", last_reported=stale, last_updated=stale,
                attributes={"unit_of_measurement": "kWh"},
            ),
            "sensor.public_soc": SimpleNamespace(
                state="50", last_reported=stale, last_updated=stale,
                attributes={"unit_of_measurement": "%"},
            ),
        }
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0,
            CONF_PUBLIC_ENERGY_ENTITY: "sensor.public_meter",
            CONF_PUBLIC_SOC_ENTITY: "sensor.public_soc",
        }
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
        )
        coordinator.data = {
            "session": {
                "status": "charging",
                "location_type": "public",
                "charging_type": "ac",
                "energy_measurement_point": "public_ac_output",
                "energy_measurement_point_verified": True,
                "energy_input_kwh": 10.0,
                "energy_input_valid": True,
                "public_energy_valid": True,
                "measurement_quality": "validated",
                "soc_start": 40.0,
            },
            "latest": None,
        }

        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now):
            coordinator._refresh_categorized_energy_efficiency()

        result = coordinator.data["categorized_energy_efficiency"]
        self.assertEqual(result["status"], "missing_input_energy")
        self.assertIsNone(result["efficiency_pct"])


def test_terminal_pause_soc_evidence_rejects_unproven_or_resumed_sessions():
    from copy import deepcopy
    from custom_components.ev_charge_tracker.coordinator import _domestic_transfer_end_soc_evidence
    record = {
        "location_type": "domestic", "started_at": "2026-12-30T22:37:00+00:00",
        "ended_at": "2026-12-31T16:48:00+00:00", "soc_start": 52, "soc_end": 90,
        "energy_valid": True, "energy_kwh": 34.53,
        "state_transitions": [{"at": "2026-12-31T06:17:30+00:00", "from": "charging",
                               "to": "paused", "reason": "zero_power_or_charging_off"}],
        "curve_samples": [
            {"at": "2026-12-31T06:17:00+00:00", "power_kw": 0},
            {"at": "2026-12-31T06:28:41+00:00", "soc_at": "2026-12-31T06:28:41+00:00",
             "soc_pct": 90, "power_kw": 0},
        ],
    }
    assert _domestic_transfer_end_soc_evidence(record, 81.9)
    for alter in (
        lambda r: r["state_transitions"].clear(),
        lambda r: r["curve_samples"].clear(),
        lambda r: [p.pop("power_kw", None) for p in r["curve_samples"]],
        lambda r: r["curve_samples"][1].update(soc_at="2026-12-31T04:30:00+00:00"),
        lambda r: r["curve_samples"][1].pop("soc_at"),
        lambda r: r["curve_samples"][1].update(soc_pct=89),
        lambda r: r["curve_samples"][1].update(at="2026-12-31T17:00:00+00:00",soc_at="2026-12-31T17:00:00+00:00"),
        lambda r: r["state_transitions"].append({"at":"2026-12-31T08:00:00+00:00","from":"paused","to":"charging","reason":"positive_power"}),
        lambda r: r["curve_samples"].append({"at":"2026-12-31T08:00:00+00:00","power_kw":4.5}),
        lambda r: r.update(odometer_start_km=10000,odometer_last_km=10001,odometer_last_at="2026-12-31T06:25:00+00:00"),
        lambda r: r.update(energy_valid=False),
        lambda r: r.update(energy_kwh=20),
        lambda r: r.update(location_type="public"),
    ):
        modified=deepcopy(record)
        alter(modified)
        assert _domestic_transfer_end_soc_evidence(modified,81.9) is None, modified
