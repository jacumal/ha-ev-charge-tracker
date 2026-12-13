"""Regression tests for the two-phase V2C automatic finalization flow."""

import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.const import (
    CONF_CHARGING_ENTITY,
    CONF_FINALIZATION,
    CONF_ODOMETER_ENTITY,
    CONF_PLUGGED_ENTITY,
    CONF_POWER_ENTITY,
    CONF_SOC_ENTITY,
    FINALIZE_IMMEDIATE,
    FINALIZE_MANUAL,
    FINALIZE_ODOMETER,
)


class V2CAutomationFinalizationTests(unittest.TestCase):
    def make_coordinator(self, now, *, charging="off", odometer=101.0, soc_max=85.0):
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {
            CONF_FINALIZATION: FINALIZE_ODOMETER,
            CONF_CHARGING_ENTITY: "binary_sensor.v2c_charging",
            CONF_ODOMETER_ENTITY: "sensor.vehicle_odometer",
            CONF_SOC_ENTITY: "sensor.vehicle_soc",
            CONF_PLUGGED_ENTITY: "binary_sensor.evse_connected",
            CONF_POWER_ENTITY: "sensor.evse_power",
        }
        ended = now - timedelta(minutes=5)
        session = {
            "started_at": (now - timedelta(hours=2)).isoformat(),
            "ended_at": ended.isoformat(),
            "status": "pending_finalization",
            "finalization_reason": "v2c_automation",
            "finalization_detected_at": ended.isoformat(),
            "odometer_start_km": 100.0,
            "soc_start": 40.0,
            "soc_max": soc_max,
            "soc_max_at": (now - timedelta(minutes=30)).isoformat(),
            "energy_valid": True,
            "energy_kwh": 12.0,
        }
        coordinator.data = {
            "session": session,
            "status": "pending_finalization",
            "history": [],
            "diagnostic": "",
        }
        states = {
            "binary_sensor.v2c_charging": SimpleNamespace(
                state=charging, last_reported=now, last_updated=now, attributes={}
            ),
            "sensor.vehicle_odometer": SimpleNamespace(
                state=str(odometer), last_reported=now, last_updated=now, last_changed=now,
                attributes={"unit_of_measurement": "km"},
            ),
            "sensor.vehicle_soc": SimpleNamespace(
                state=str(soc_max), last_reported=now, last_updated=now,
                attributes={"unit_of_measurement": "%"},
            ),
            "binary_sensor.evse_connected": SimpleNamespace(
                state="on", last_reported=now, last_updated=now, attributes={}
            ),
            "sensor.evse_power": SimpleNamespace(
                state="0", last_reported=now, last_updated=now,
                attributes={"unit_of_measurement": "W"},
            ),
        }
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
        )
        coordinator._read_odometer = Mock(return_value=odometer)
        coordinator._read_soc = Mock(return_value=soc_max)
        coordinator._read_power_kw = Mock(return_value=0.0)
        coordinator._finalize = Mock()
        coordinator._test_states = states
        return coordinator

    def test_odometer_and_soc_consolidate_once(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        ready_at = module.datetime.fromisoformat(
            coordinator.data["session"]["v2c_odometer_ready_at"]
        )
        with patch.object(module.dt_util, "utcnow", return_value=ready_at + timedelta(seconds=31)):
            coordinator._try_finalize()
        coordinator._finalize.assert_called_once()
        self.assertEqual(coordinator.data["session"]["odometer_end_km"], 101.0)
        self.assertEqual(coordinator.data["session"]["soc_end"], 85.0)

    def test_odometer_increase_without_valid_soc_remains_pending(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, soc_max=0)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertEqual(coordinator.data["status"], "pending_finalization")
        self.assertIn("SOC válido", coordinator.data["diagnostic"])

    def test_valid_soc_without_odometer_increase_remains_pending(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, odometer=100.0)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertIn("odómetro aumentado", coordinator.data["diagnostic"])

    def test_odometer_value_observed_before_end_does_not_consolidate(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        ended = module.datetime.fromisoformat(coordinator.data["session"]["ended_at"])
        coordinator._test_states["sensor.vehicle_odometer"].last_reported = now
        coordinator._test_states["sensor.vehicle_odometer"].last_updated = now
        coordinator._test_states["sensor.vehicle_odometer"].last_changed = ended - timedelta(seconds=1)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()


    def test_repeated_odometer_report_after_end_is_not_a_state_change(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        ended = module.datetime.fromisoformat(coordinator.data["session"]["ended_at"])
        odometer = coordinator._test_states["sensor.vehicle_odometer"]
        # The integration reports the same value again after session end.
        # last_reported advances, but last_changed correctly remains earlier.
        odometer.last_reported = now
        odometer.last_updated = now
        odometer.last_changed = ended - timedelta(seconds=1)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertEqual(coordinator.data["status"], "pending_finalization")

    def test_live_power_blocks_v2c_commit_and_restarts_settling_window(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        coordinator.data["session"]["v2c_odometer_ready_at"] = (
            now - timedelta(seconds=31)
        ).isoformat()
        coordinator._test_states["sensor.evse_power"].state = "100"
        coordinator._read_power_kw.return_value = 0.1

        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()

        coordinator._finalize.assert_not_called()
        self.assertNotIn("v2c_odometer_ready_at", coordinator.data["session"])
        self.assertIn("potencia activa", coordinator.data["diagnostic"])

        # Once power is inactive, a fresh full 30-second settling window is required.
        coordinator._test_states["sensor.evse_power"].state = "0"
        coordinator._read_power_kw.return_value = 0.0
        with patch.object(module.dt_util, "utcnow", return_value=now + timedelta(seconds=1)):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        ready_at = module.datetime.fromisoformat(
            coordinator.data["session"]["v2c_odometer_ready_at"]
        )
        with patch.object(module.dt_util, "utcnow", return_value=ready_at + timedelta(seconds=31)):
            coordinator._try_finalize()
        coordinator._finalize.assert_called_once()

    def test_primary_sensor_on_with_zero_power_keeps_session_open(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, charging="on")
        coordinator.data["session"]["ended_at"] = None
        coordinator.data["session"].pop("finalization_reason", None)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertIsNone(coordinator.data["session"]["ended_at"])

    def test_cable_disconnect_and_zero_power_are_not_an_alternate_trigger(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        coordinator._test_states["binary_sensor.evse_connected"].state = "off"
        coordinator.data["session"]["ended_at"] = None
        coordinator.data["session"].pop("finalization_reason", None)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertIsNone(coordinator.data["session"]["ended_at"])

    def test_target_and_vehicle_completion_do_not_bypass_v2c_sequence(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        coordinator.data["session"]["ended_at"] = None
        coordinator.data["session"].pop("finalization_reason", None)
        coordinator._read_target_soc = Mock(return_value=100.0)
        coordinator._soc_is_fresh = Mock(return_value=True)
        coordinator._charge_completion_signal = Mock(return_value=True)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertIsNone(coordinator.data["session"]["ended_at"])

    def test_unavailable_primary_sensor_does_not_start_pending_state(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        coordinator._test_states["binary_sensor.v2c_charging"].state = "unavailable"
        coordinator.data["session"]["ended_at"] = None
        coordinator.data["session"].pop("finalization_reason", None)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertIsNone(coordinator.data["session"]["ended_at"])

    def test_pending_session_survives_restart_and_waits_while_v2c_is_on(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, charging="on")
        coordinator._startup_v2c_recovery_pending = True
        coordinator._startup_v2c_recovery_started_at = now - timedelta(seconds=40)
        coordinator._startup_v2c_recovery_valid_since = now - timedelta(seconds=40)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertNotIn("v2c_odometer_ready_at", coordinator.data["session"])
        self.assertIn("carga activa", coordinator.data["diagnostic"])

        # Only a subsequent fresh OFF observation allows the settling window to begin.
        primary = coordinator._test_states["binary_sensor.v2c_charging"]
        primary.state = "off"
        primary.last_reported = now + timedelta(seconds=1)
        primary.last_updated = now + timedelta(seconds=1)
        with patch.object(module.dt_util, "utcnow", return_value=now + timedelta(seconds=1)):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        ready_at = module.datetime.fromisoformat(
            coordinator.data["session"]["v2c_odometer_ready_at"]
        )
        with patch.object(module.dt_util, "utcnow", return_value=ready_at + timedelta(seconds=31)):
            coordinator._try_finalize()
        coordinator._finalize.assert_called_once()

    def test_v2c_recovery_does_not_add_generic_startup_grace(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, charging="on")
        coordinator._startup_reconcile_until = now + timedelta(seconds=30)
        coordinator._startup_v2c_recovery_pending = True
        coordinator._startup_v2c_recovery_started_at = now - timedelta(seconds=40)
        coordinator._startup_v2c_recovery_valid_since = now - timedelta(seconds=40)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertNotIn("v2c_odometer_ready_at", coordinator.data["session"])

        primary = coordinator._test_states["binary_sensor.v2c_charging"]
        primary.state = "off"
        primary.last_reported = now + timedelta(seconds=1)
        primary.last_updated = now + timedelta(seconds=1)
        with patch.object(module.dt_util, "utcnow", return_value=now + timedelta(seconds=1)):
            coordinator._try_finalize()
        ready_at = module.datetime.fromisoformat(
            coordinator.data["session"]["v2c_odometer_ready_at"]
        )
        with patch.object(module.dt_util, "utcnow", return_value=ready_at + timedelta(seconds=31)):
            coordinator._try_finalize()
        coordinator._finalize.assert_called_once()

    def test_pending_session_requires_fresh_explicit_v2c_off(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, charging="unavailable")
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertNotIn("v2c_odometer_ready_at", coordinator.data["session"])

        primary = coordinator._test_states["binary_sensor.v2c_charging"]
        primary.state = "off"
        primary.last_reported = now - timedelta(seconds=301)
        primary.last_updated = now - timedelta(seconds=301)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertNotIn("v2c_odometer_ready_at", coordinator.data["session"])
        self.assertIn("OFF reciente", coordinator.data["diagnostic"])

    def test_restart_with_off_starts_pending_but_does_not_consolidate(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, charging="off")
        coordinator.data["session"]["ended_at"] = None
        coordinator.data["session"].pop("finalization_reason", None)
        coordinator._startup_v2c_recovery_pending = True
        coordinator._startup_v2c_recovery_started_at = now - timedelta(seconds=40)
        coordinator._startup_v2c_recovery_valid_since = now - timedelta(seconds=40)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertIsNotNone(coordinator.data["session"]["ended_at"])
        self.assertEqual(coordinator.data["session"]["finalization_reason"], "v2c_automation")


    def test_v2c_unavailable_beyond_five_minutes_does_not_create_false_end(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        coordinator.data["session"]["ended_at"] = None
        coordinator.data["session"].pop("finalization_reason", None)
        primary = coordinator._test_states["binary_sensor.v2c_charging"]
        primary.state = "unavailable"
        coordinator._startup_v2c_recovery_pending = True
        coordinator._startup_v2c_recovery_started_at = now - timedelta(minutes=5, seconds=1)
        coordinator._startup_v2c_recovery_valid_since = None

        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()

        self.assertFalse(coordinator._startup_v2c_recovery_pending)
        coordinator._finalize.assert_not_called()
        self.assertIsNone(coordinator.data["session"]["ended_at"])

        # A later OFF snapshot, without a new ON -> OFF transition or restart,
        # must not be retroactively interpreted as a confirmed stop.
        primary.state = "off"
        primary.last_reported = now + timedelta(seconds=1)
        primary.last_updated = now + timedelta(seconds=1)
        with patch.object(module.dt_util, "utcnow", return_value=now + timedelta(seconds=1)):
            coordinator._try_finalize()

        coordinator._finalize.assert_not_called()
        self.assertIsNone(coordinator.data["session"]["ended_at"])

    def test_duplicate_odometer_evaluation_cannot_write_session_twice(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        session = coordinator.data["session"]
        session["v2c_odometer_ready_at"] = (now - timedelta(seconds=31)).isoformat()
        # Exercise the real commit path rather than a mocked finalizer.
        del coordinator._finalize

        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
            self.assertIsNone(coordinator.data["session"])
            self.assertEqual(len(coordinator.data["history"]), 1)
            first_record = coordinator.data["history"][0]
            coordinator._try_finalize()

        self.assertEqual(len(coordinator.data["history"]), 1)
        self.assertIs(coordinator.data["history"][0], first_record)
        self.assertEqual(coordinator.data["latest"]["session_id"], first_record["session_id"])

    def test_manual_strategy_is_unchanged(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        coordinator.config[CONF_FINALIZATION] = FINALIZE_MANUAL
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertEqual(coordinator.data["diagnostic"], "Carga pendiente de confirmación manual")

    def test_immediate_strategy_is_not_routed_through_v2c_helper(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        coordinator.config[CONF_FINALIZATION] = FINALIZE_IMMEDIATE
        coordinator._try_finalize_v2c_automation = Mock()
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._try_finalize_v2c_automation.assert_not_called()


if __name__ == "__main__":
    unittest.main()
