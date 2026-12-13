"""Regression tests for stable EVSE-disconnect finalization."""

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
    FINALIZE_MANUAL,
    FINALIZE_ODOMETER,
)


class EvseDisconnectFinalizationTests(unittest.TestCase):
    def make_coordinator(self, now, plugged="off", power="0", charging="off"):
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {
            CONF_FINALIZATION: FINALIZE_ODOMETER,
            CONF_CHARGING_ENTITY: "binary_sensor.evse_charging",
            CONF_ODOMETER_ENTITY: "sensor.vehicle_odometer",
            CONF_PLUGGED_ENTITY: "binary_sensor.evse_connected",
            CONF_POWER_ENTITY: "sensor.evse_power",
        }
        coordinator.data = {
            "session": {
                "started_at": (now - timedelta(hours=2)).isoformat(),
                "ended_at": None,
                "energy_valid": True,
                "energy_kwh": 12.0,
            },
            "status": "charging",
            "history": [],
            "diagnostic": "",
        }
        states = {
            "binary_sensor.evse_connected": SimpleNamespace(
                state=plugged, last_reported=now, last_updated=now
            ),
            "sensor.evse_power": SimpleNamespace(
                state=power, last_reported=now, last_updated=now,
                attributes={"unit_of_measurement": "W"},
            ),
            "binary_sensor.evse_charging": SimpleNamespace(
                state=charging, last_reported=now, last_updated=now
            ),
            "sensor.vehicle_odometer": SimpleNamespace(
                state="101", last_reported=now, last_updated=now,
                attributes={"unit_of_measurement": "km"},
            ),
        }
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
        )
        coordinator._read_power_kw = Mock(return_value=float(power) / 1000 if power not in ("unknown", "unavailable") else None)
        coordinator._energy_is_quiet = Mock(return_value=True)
        coordinator._energy_is_fresh = Mock(return_value=True)
        coordinator._read_odometer = Mock(return_value=101.0)
        coordinator._read_soc = Mock(return_value=None)
        coordinator._read_target_soc = Mock(return_value=None)
        coordinator._soc_is_fresh = Mock(return_value=False)
        coordinator._charge_completion_signal = Mock(return_value=False)
        coordinator.data["session"]["odometer_start_km"] = 100.0
        coordinator._finalize = Mock()
        return coordinator

    def test_disconnect_starts_stability_window_without_immediate_close(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        self.assertEqual(coordinator.data["session"]["evse_disconnect_since"], now.isoformat())
        coordinator._finalize.assert_not_called()

    def test_disconnect_closes_only_after_full_180_seconds(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        coordinator.data["session"]["evse_disconnect_since"] = (now - timedelta(seconds=181)).isoformat()
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_called_once()
        self.assertEqual(coordinator.data["session"]["finalization_reason"], "evse_disconnected")

    def test_reconnect_resets_stability_window(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, plugged="on")
        coordinator.data["session"]["evse_disconnect_since"] = (now - timedelta(minutes=10)).isoformat()
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        self.assertNotIn("evse_disconnect_since", coordinator.data["session"])
        coordinator._finalize.assert_not_called()

    def test_nonzero_power_resets_stability_window(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, plugged="off", power="120")
        coordinator._read_power_kw.return_value = 0.12
        coordinator.data["session"]["evse_disconnect_since"] = (now - timedelta(minutes=10)).isoformat()
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        self.assertNotIn("evse_disconnect_since", coordinator.data["session"])
        coordinator._finalize.assert_not_called()

    def test_one_watt_resets_stability_window(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, plugged="off", power="1")
        coordinator._read_power_kw.return_value = 0.001
        coordinator.data["session"]["evse_disconnect_since"] = (now - timedelta(minutes=10)).isoformat()
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        self.assertNotIn("evse_disconnect_since", coordinator.data["session"])
        coordinator._finalize.assert_not_called()

    def test_paused_charge_with_cable_connected_does_not_close(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, plugged="on", power="0", charging="on")
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        self.assertNotIn("evse_disconnect_since", coordinator.data["session"])
        coordinator._finalize.assert_not_called()


    def test_connected_v2c_off_starts_finalization_without_soc_or_odometer(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, plugged="on", power="0", charging="off")
        coordinator._read_odometer.return_value = 100.0
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        session = coordinator.data["session"]
        self.assertIsNotNone(session["ended_at"])
        self.assertEqual(session["finalization_reason"], "v2c_stopped")
        coordinator._finalize.assert_not_called()

    def test_connected_v2c_off_finalizes_after_energy_stability_without_soc_or_odometer(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, plugged="on", power="0", charging="off")
        coordinator._read_odometer.return_value = 100.0
        coordinator.data["session"]["ended_at"] = (now - timedelta(seconds=121)).isoformat()
        coordinator.data["session"]["finalization_reason"] = "v2c_stopped"
        coordinator.data["session"]["finalization_detected_at"] = (now - timedelta(seconds=121)).isoformat()
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_called_once()

    def test_connected_v2c_manual_pause_keeps_session_open_even_at_zero_power(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now, plugged="on", power="0", charging="on")
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        self.assertIsNone(coordinator.data["session"]["ended_at"])
        coordinator._finalize.assert_not_called()

    def test_unavailable_evse_reading_resets_window_and_never_closes(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        coordinator.hass.states.get = lambda entity_id: None
        coordinator.data["session"]["evse_disconnect_since"] = (now - timedelta(minutes=10)).isoformat()
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        self.assertNotIn("evse_disconnect_since", coordinator.data["session"])
        coordinator._finalize.assert_not_called()

    def test_manual_strategy_is_unchanged(self):
        from custom_components.ev_charge_tracker import coordinator as module
        now = module.dt_util.utcnow()
        coordinator = self.make_coordinator(now)
        coordinator.config[CONF_FINALIZATION] = FINALIZE_MANUAL
        with patch.object(module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize()
        coordinator._finalize.assert_not_called()
        self.assertEqual(coordinator.data["diagnostic"], "Carga pendiente de confirmación manual")


if __name__ == "__main__":
    unittest.main()
