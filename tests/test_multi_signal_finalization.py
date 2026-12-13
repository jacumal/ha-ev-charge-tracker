"""Beta 13 multi-signal finalization regression tests."""

import unittest
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from custom_components.ev_charge_tracker import coordinator as coordinator_module
from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.const import (
    CONF_CHARGING_ENTITY,
    CONF_CHARGING_CONFIRM_ENTITY,
    CONF_CHARGE_COMPLETE_ENTITY,
    CONF_ENERGY_ENTITY,
    CONF_FINALIZATION,
    CONF_ODOMETER_ENTITY,
    CONF_POWER_ENTITY,
    CONF_SOC_ENTITY,
    CONF_SOC_TARGET,
    CONF_SOC_TARGET_ENTITY,
    FINALIZE_ODOMETER,
)


class MultiSignalFinalizationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
        self.states = {}
        self.session = {
            "started_at": (self.now - timedelta(hours=3)).isoformat(),
            "ended_at": (self.now - timedelta(minutes=3)).isoformat(),
            "status": "pending_finalization",
            "energy_kwh": 25.0,
            "energy_valid": True,
            "soc_start": 60.0,
            "soc_max": 90.0,
            "soc_last": 90.0,
            "odometer_start_km": 9500.0,
            "last_energy_sample_at": (self.now - timedelta(minutes=3)).isoformat(),
        }
        self.coordinator = object.__new__(EVChargeCoordinator)
        self.coordinator.config = {
            CONF_CHARGING_ENTITY: "binary_sensor.vehicle_charging",
            CONF_CHARGING_CONFIRM_ENTITY: "binary_sensor.evse_charging",
            CONF_CHARGE_COMPLETE_ENTITY: "binary_sensor.vehicle_complete",
            CONF_ENERGY_ENTITY: "sensor.energy",
            CONF_SOC_ENTITY: "sensor.soc",
            CONF_SOC_TARGET: 80,
            CONF_FINALIZATION: "immediate",
            CONF_ODOMETER_ENTITY: "sensor.odometer",
        }
        self.coordinator.data = {
            "status": "pending_finalization",
            "session": self.session,
            "history": [],
            "latest": None,
            "diagnostic": "",
        }
        self.coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: self.states.get(entity_id))
        )
        self.coordinator._read_soc = Mock(return_value=90.0)
        self.coordinator._soc_is_fresh = Mock(return_value=True)
        self.coordinator._read_odometer = Mock(return_value=None)
        self.coordinator._finalize = Mock()
        for entity in ("binary_sensor.vehicle_charging", "binary_sensor.evse_charging"):
            self.states[entity] = SimpleNamespace(state="off", last_updated=self.now)
        self.states["sensor.soc"] = SimpleNamespace(
            state="90", last_updated=self.now,
            attributes={"unit_of_measurement": "%"},
        )
        self.states["sensor.energy"] = SimpleNamespace(
            state="25", last_updated=self.now,
            attributes={"unit_of_measurement": "kWh"},
        )

    def test_fresh_positive_power_keeps_session_active_even_when_binary_sources_are_off(self):
        from custom_components.ev_charge_tracker.const import CONF_POWER_ENTITY
        self.coordinator.config[CONF_POWER_ENTITY] = "sensor.power"
        self.states["sensor.power"] = SimpleNamespace(
            state="1.2",
            last_updated=self.now,
            attributes={"unit_of_measurement": "kW"},
        )
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._reconcile_charging_state()
            self.coordinator._try_finalize()
        self.assertIsNone(self.session["ended_at"])
        self.assertEqual(self.session["status"], "charging")
        self.assertEqual(self.coordinator.data["status"], "charging")
        self.coordinator._finalize.assert_not_called()
        self.assertIn("Potencia activa", self.coordinator.data["diagnostic"])

    def test_stale_off_sources_do_not_confirm_that_charging_has_stopped(self):
        stale = self.now - timedelta(minutes=10)
        for entity in ("binary_sensor.vehicle_charging", "binary_sensor.evse_charging"):
            self.states[entity] = SimpleNamespace(state="off", last_updated=stale)
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertIn("Esperando la señal de fin del cargador", self.coordinator.data["diagnostic"])

    def test_target_soc_sensor_has_priority_over_manual_value(self):
        self.states["sensor.target"] = SimpleNamespace(
            state="85", last_updated=self.now,
            attributes={"unit_of_measurement": "%"},
        )
        self.coordinator.config[CONF_SOC_TARGET_ENTITY] = "sensor.target"
        self.coordinator.config[CONF_SOC_TARGET] = 70
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.assertEqual(self.coordinator._read_target_soc(), 85.0)

    def test_manual_target_is_used_when_no_target_sensor_is_selected(self):
        self.coordinator.config.pop(CONF_SOC_TARGET_ENTITY, None)
        self.coordinator.config[CONF_SOC_TARGET] = 80
        self.assertEqual(self.coordinator._read_target_soc(), 80.0)

    def test_stale_target_sensor_does_not_silently_fall_back_to_manual(self):
        self.states["sensor.target"] = SimpleNamespace(
            state="85", last_updated=self.now - timedelta(minutes=10),
            attributes={"unit_of_measurement": "%"},
        )
        self.coordinator.config[CONF_SOC_TARGET_ENTITY] = "sensor.target"
        self.coordinator.config[CONF_SOC_TARGET] = 70
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.assertIsNone(self.coordinator._read_target_soc())

    def test_vehicle_charge_complete_is_not_an_alternative_charger_end_signal(self):
        self.states["binary_sensor.vehicle_complete"] = SimpleNamespace(
            state="on", last_updated=self.now,
        )
        self.coordinator._read_soc.return_value = 77.0
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertNotEqual(self.session.get("finalization_reason"), "vehicle_complete")

    def test_input_boolean_vehicle_complete_is_not_an_alternative_charger_end_signal(self):
        self.coordinator.config[CONF_CHARGE_COMPLETE_ENTITY] = "input_boolean.vehicle_complete"
        self.states["input_boolean.vehicle_complete"] = SimpleNamespace(
            state="on", last_updated=self.now,
        )
        self.coordinator._read_soc.return_value = None
        self.coordinator._soc_is_fresh.return_value = False
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertNotEqual(self.session.get("finalization_reason"), "vehicle_complete")

    def test_target_soc_is_not_an_alternative_charger_end_signal(self):
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertNotEqual(self.session.get("finalization_reason"), "target_soc")

    def test_target_soc_does_not_finalize_when_energy_source_is_stale(self):
        self.states["sensor.energy"].last_updated = self.now - timedelta(minutes=10)
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertIn("Esperando la señal de fin del cargador", self.coordinator.data["diagnostic"])

    def test_vehicle_complete_does_not_finalize_with_stale_energy(self):
        self.states["binary_sensor.vehicle_complete"] = SimpleNamespace(
            state="on", last_updated=self.now,
        )
        self.states["sensor.energy"].last_updated = self.now - timedelta(minutes=10)
        self.coordinator._read_soc.return_value = 77.0
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()

    def test_any_explicit_on_source_vetoes_target_soc_finalization(self):
        self.states["binary_sensor.evse_charging"] = SimpleNamespace(state="on", last_updated=self.now)
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertNotIn("finalization_reason", self.session)

    def test_unavailable_source_is_not_treated_as_off(self):
        self.states["binary_sensor.vehicle_charging"] = SimpleNamespace(state="unavailable", last_updated=self.now)
        self.states["binary_sensor.evse_charging"] = SimpleNamespace(state="unavailable", last_updated=self.now)
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()

    def test_one_off_and_one_unavailable_source_is_not_confirmed_stopped(self):
        self.states["binary_sensor.vehicle_charging"] = SimpleNamespace(state="off", last_updated=self.now)
        self.states["binary_sensor.evse_charging"] = SimpleNamespace(state="unavailable")
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertNotIn("finalization_reason", self.session)

    def test_odometer_increase_never_overrides_an_explicit_charging_on(self):
        self.states["binary_sensor.evse_charging"] = SimpleNamespace(state="on", last_updated=self.now)
        self.states["sensor.odometer"] = SimpleNamespace(
            state="9501", last_updated=self.now,
            attributes={"unit_of_measurement": "km"},
        )
        self.coordinator._read_odometer.return_value = 9501.0
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertNotIn("finalization_reason", self.session)

    def test_recent_energy_counter_update_delays_finalization(self):
        self.session["last_energy_sample_at"] = (self.now - timedelta(seconds=30)).isoformat()
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertIn("Esperando la señal de fin del cargador", self.coordinator.data["diagnostic"])

    def test_explicit_primary_charger_stop_is_the_only_automatic_commit_path(self):
        self.session["finalization_reason"] = "charger_stopped"
        self.session["ended_at"] = (self.now - timedelta(minutes=3)).isoformat()
        self.coordinator._energy_is_quiet = Mock(return_value=True)
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_called_once()

    def test_transient_power_does_not_erase_explicit_charger_stop(self):
        self.session["finalization_reason"] = "charger_stopped"
        self.coordinator.config[CONF_POWER_ENTITY] = "sensor.power"
        self.states["sensor.power"] = SimpleNamespace(
            state="0.8", last_updated=self.now,
            attributes={"unit_of_measurement": "kW"},
        )
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._reconcile_charging_state()
        self.assertEqual(self.session["finalization_reason"], "charger_stopped")
        self.assertIsNotNone(self.session["ended_at"])

    def test_live_power_delays_finalization_even_after_charger_stop_signal(self):
        self.session["finalization_reason"] = "charger_stopped"
        self.coordinator.config[CONF_POWER_ENTITY] = "sensor.power"
        self.states["sensor.power"] = SimpleNamespace(
            state="1.2", last_updated=self.now,
            attributes={"unit_of_measurement": "kW"},
        )
        with patch.object(coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.coordinator._try_finalize()
        self.coordinator._finalize.assert_not_called()
        self.assertIn("Potencia activa detectada", self.coordinator.data["diagnostic"])


if __name__ == "__main__":
    unittest.main()
