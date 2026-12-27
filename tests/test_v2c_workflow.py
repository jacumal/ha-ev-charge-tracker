"""Regression tests for the V2C odometer/SOC-max workflow."""

import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from custom_components.ev_charge_tracker import coordinator as coordinator_module

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.const import (
    CONF_ENERGY_ENTITY,
    CONF_SOC_ENTITY,
)


class V2CWorkflowTests(unittest.TestCase):
    def make_coordinator(self, session, config, states=None):
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = config
        coordinator.data = {
            "status": session.get("status", "charging"),
            "session": session,
            "history": [],
            "latest": None,
            "diagnostic": "",
        }
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: (states or {}).get(entity_id))
        )
        coordinator._allocate_tariff_delta = Mock()
        return coordinator

    def test_energy_counter_reset_establishes_new_baseline_without_losing_total(self):
        config = {CONF_ENERGY_ENTITY: "sensor.evse_energy"}
        session = {
            "status": "charging",
            "energy_kwh": 32.59,
            "energy_valid": True,
            "last_energy_sample_kwh": 32.59,
            "last_energy_sample_at": "2026-11-28T08:00:00+00:00",
            "tariff_breakdown": {},
            "power_samples": [],
        }
        state = SimpleNamespace(
            state="0.20",
            attributes={"unit_of_measurement": "kWh"},
        )
        coordinator = self.make_coordinator(session, config, {"sensor.evse_energy": state})
        coordinator._read_energy_kwh = Mock(side_effect=[0.20, 0.70])

        coordinator._capture_measurements("sensor.evse_energy", "0.20")
        self.assertEqual(session["energy_kwh"], 32.59)
        self.assertEqual(session["last_energy_sample_kwh"], 0.20)
        self.assertIn("Contador reiniciado", coordinator.data["diagnostic"])

        coordinator._capture_measurements("sensor.evse_energy", "0.70")
        self.assertEqual(session["energy_kwh"], 33.09)
        self.assertTrue(session["energy_valid"])
        coordinator._allocate_tariff_delta.assert_called_once()

    def test_soc_sampling_is_frozen_after_session_end_while_waiting_for_odometer(self):
        config = {
            CONF_SOC_ENTITY: "sensor.vehicle_soc",
            CONF_ENERGY_ENTITY: "sensor.evse_energy",
        }
        session = {
            "status": "pending_finalization",
            "ended_at": "2026-11-28T08:00:00+00:00",
            "soc_max": 90.0,
            "soc_last": 90.0,
        }
        state = SimpleNamespace(
            state="92.5",
            attributes={"unit_of_measurement": "%"},
        )
        coordinator = self.make_coordinator(session, config, {"sensor.vehicle_soc": state})

        coordinator._capture_measurements("sensor.vehicle_soc", "92.5")

        self.assertEqual(session["soc_max"], 90.0)
        self.assertEqual(session["soc_last"], 90.0)

    def test_soc_sampling_remains_frozen_for_pending_session(self):
        config = {
            CONF_SOC_ENTITY: "sensor.vehicle_soc",
            CONF_ENERGY_ENTITY: "sensor.evse_energy",
        }
        session = {
            "status": "pending_finalization",
            "ended_at": "2026-11-28T08:00:00+00:00",
            "soc_max": 92.5,
            "soc_last": 92.5,
        }
        state = SimpleNamespace(
            state="91.0",
            attributes={"unit_of_measurement": "%"},
        )
        coordinator = self.make_coordinator(session, config, {"sensor.vehicle_soc": state})

        coordinator._capture_measurements("sensor.vehicle_soc", "91.0")

        self.assertEqual(session["soc_max"], 92.5)
        self.assertEqual(session["soc_last"], 92.5)


    def test_odometer_change_finalizes_without_waiting_for_late_energy(self):
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY, CONF_FINALIZATION, CONF_ODOMETER_ENTITY,
            FINALIZE_ODOMETER,
        )
        stopped = datetime(2026, 11, 28, 8, 0, tzinfo=timezone.utc)
        odometer_time = stopped.replace(minute=1)
        charger = SimpleNamespace(state="off", last_updated=stopped)
        odometer = SimpleNamespace(
            state="12001",
            last_updated=odometer_time,
            last_changed=odometer_time,
            attributes={"unit_of_measurement": "km"},
        )
        # Energy may still show the last accumulated valid value. It is not
        # an additional phase-2 gate in the user's HA automation.
        energy = SimpleNamespace(
            state="25.0",
            last_reported=odometer_time - timedelta(minutes=20),
            last_updated=odometer_time - timedelta(minutes=20),
            attributes={"unit_of_measurement": "kWh"},
        )
        session = {
            "status": "pending_finalization",
            "started_at": stopped.replace(hour=6).isoformat(),
            "ended_at": stopped.isoformat(),
            "odometer_start_km": 12000.0,
            "soc_max": 88.0,
            "energy_valid": True,
            "energy_kwh": 0.9,
            "last_energy_sample_kwh": 25.0,
            "last_energy_sample_at": (odometer_time - timedelta(minutes=20)).isoformat(),
            "tariff_breakdown": {},
            "power_samples": [],
        }
        config = {
            CONF_CHARGING_ENTITY: "binary_sensor.charger",
            CONF_ODOMETER_ENTITY: "sensor.odometer",
            CONF_ENERGY_ENTITY: "sensor.evse_energy",
            CONF_FINALIZATION: FINALIZE_ODOMETER,
        }
        coordinator = self.make_coordinator(
            session,
            config,
            {
                "binary_sensor.charger": charger,
                "sensor.odometer": odometer,
                "sensor.evse_energy": energy,
            },
        )
        coordinator._read_odometer = Mock(return_value=12001.0)
        coordinator._finalize = Mock()

        with patch.object(coordinator_module.dt_util, "utcnow", return_value=odometer_time):
            coordinator._try_finalize()

        coordinator._finalize.assert_called_once()
        self.assertAlmostEqual(session["energy_kwh"], 0.9)

    def test_v2c_pending_session_is_not_finalized_without_odometer_increase(self):
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY, CONF_FINALIZATION, CONF_ODOMETER_ENTITY,
            FINALIZE_ODOMETER,
        )
        stopped = datetime(2026, 11, 28, 8, 0, tzinfo=timezone.utc)
        charger = SimpleNamespace(state="off", last_updated=stopped)
        odometer = SimpleNamespace(
            state="12000",
            last_updated=stopped.replace(minute=1),
            last_changed=stopped.replace(minute=1),
            attributes={"unit_of_measurement": "km"},
        )
        session = {
            "status": "pending_finalization",
            "ended_at": stopped.isoformat(),
            "odometer_start_km": 12000.0,
            "energy_valid": True,
        }
        config = {
            CONF_CHARGING_ENTITY: "binary_sensor.charger",
            CONF_ODOMETER_ENTITY: "sensor.odometer",
            CONF_ENERGY_ENTITY: "sensor.evse_energy",
            CONF_FINALIZATION: FINALIZE_ODOMETER,
        }
        coordinator = self.make_coordinator(
            session,
            config,
            {"binary_sensor.charger": charger, "sensor.odometer": odometer},
        )
        coordinator._read_odometer = Mock(return_value=12000.0)
        coordinator._finalize = Mock()

        coordinator._try_finalize()

        coordinator._finalize.assert_not_called()
        self.assertEqual(coordinator.data["session"], session)


    def test_v2c_finalizes_immediately_after_odometer_increase_and_valid_soc(self):
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY, CONF_FINALIZATION, CONF_ODOMETER_ENTITY,
            FINALIZE_ODOMETER,
        )
        stopped = datetime(2026, 11, 28, 8, 0, tzinfo=timezone.utc)
        observed_at = stopped.replace(minute=4)
        charger = SimpleNamespace(state="unavailable", last_updated=stopped)
        odometer = SimpleNamespace(
            state="12001",
            last_updated=stopped.replace(minute=1),
            last_changed=stopped.replace(minute=1),
            attributes={"unit_of_measurement": "km"},
        )
        energy = SimpleNamespace(
            state="unavailable",
            last_updated=stopped - timedelta(hours=1),
            attributes={"unit_of_measurement": "kWh"},
        )
        session = {
            "status": "pending_finalization",
            "started_at": stopped.replace(hour=6).isoformat(),
            "ended_at": stopped.isoformat(),
            "odometer_start_km": 12000.0,
            "soc_max": 88.0,
            "energy_valid": True,
            "energy_kwh": 4.2,
            "last_energy_sample_at": stopped.replace(minute=1).isoformat(),
        }
        config = {
            CONF_CHARGING_ENTITY: "binary_sensor.charger",
            CONF_ODOMETER_ENTITY: "sensor.odometer",
            CONF_ENERGY_ENTITY: "sensor.evse_energy",
            CONF_FINALIZATION: FINALIZE_ODOMETER,
        }
        coordinator = self.make_coordinator(
            session,
            config,
            {
                "binary_sensor.charger": charger,
                "sensor.odometer": odometer,
                "sensor.evse_energy": energy,
            },
        )
        coordinator._read_odometer = Mock(return_value=12001.0)
        coordinator._finalize = Mock()

        with patch.object(coordinator_module.dt_util, "utcnow", return_value=observed_at):
            coordinator._try_finalize()

        coordinator._finalize.assert_called_once()
        self.assertEqual(session["odometer_end_km"], 12001.0)
        self.assertEqual(session["soc_end"], 88.0)
        self.assertEqual(session["energy_kwh"], 4.2)

    def test_v2c_cable_disconnect_then_odometer_and_soc_consolidates_end_to_end(self):
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY,
            CONF_FINALIZATION,
            CONF_ODOMETER_ENTITY,
            CONF_PLUGGED_ENTITY,
            FINALIZE_ODOMETER,
        )

        started = datetime(2026, 12, 26, 8, 0, tzinfo=timezone.utc)
        disconnected = started + timedelta(minutes=45)
        odometer_changed = disconnected + timedelta(minutes=2)
        session = {
            "status": "charging",
            "started_at": started.isoformat(),
            "ended_at": None,
            "odometer_start_km": 45000.0,
            "soc_max": 86.0,
            "soc_end": None,
            "energy_valid": True,
            "energy_kwh": 18.4,
            "tariff_breakdown": {},
            "power_samples": [],
        }
        config = {
            CONF_CHARGING_ENTITY: "binary_sensor.v2c_charging",
            CONF_PLUGGED_ENTITY: "binary_sensor.v2c_cable",
            CONF_ODOMETER_ENTITY: "sensor.odometer",
            CONF_FINALIZATION: FINALIZE_ODOMETER,
        }
        states = {
            # Vehicle telemetry can lag behind the physical cable signal.
            "binary_sensor.v2c_charging": SimpleNamespace(
                state="on", last_changed=started, last_updated=disconnected,
            ),
            "binary_sensor.v2c_cable": SimpleNamespace(
                state="off", last_changed=disconnected, last_updated=disconnected,
            ),
            # At cable disconnect the odometer has not advanced yet.
            "sensor.odometer": SimpleNamespace(
                state="45000",
                last_changed=disconnected,
                last_updated=disconnected,
                attributes={"unit_of_measurement": "km"},
            ),
        }
        coordinator = self.make_coordinator(session, config, states)
        coordinator._read_odometer = Mock(side_effect=[45000.0, 45001.0])
        coordinator._finalize = Mock()

        def stop_session(reason):
            session["ended_at"] = disconnected.isoformat()
            session["status"] = "pending_finalization"
            session["finalization_reason"] = reason
            coordinator.data["status"] = "pending_finalization"

        coordinator._stop_session = Mock(side_effect=stop_session)

        # Phase 1: a real cable disconnect ends the active session even if
        # the vehicle's charging binary sensor still reports ON.
        with patch.object(
            coordinator_module.dt_util, "utcnow", return_value=disconnected
        ):
            coordinator._try_finalize_v2c_automation(session, disconnected)

        coordinator._stop_session.assert_called_once_with(reason="cable_disconnected")
        self.assertEqual(session["status"], "pending_finalization")
        self.assertEqual(session["finalization_reason"], "cable_disconnected")
        coordinator._finalize.assert_not_called()

        # The vehicle reports the odometer increment after the cable event.
        states["sensor.odometer"] = SimpleNamespace(
            state="45001",
            last_changed=odometer_changed,
            last_updated=odometer_changed,
            attributes={"unit_of_measurement": "km"},
        )

        # Phase 2: the odometer increment and captured maximum SOC are both
        # valid, so the session is consolidated without requiring fresh energy.
        with patch.object(
            coordinator_module.dt_util, "utcnow", return_value=odometer_changed
        ):
            coordinator._try_finalize_v2c_automation(session, odometer_changed)

        coordinator._finalize.assert_called_once()
        self.assertEqual(session["odometer_end_km"], 45001.0)
        self.assertEqual(session["soc_end"], 86.0)
        self.assertEqual(session["energy_kwh"], 18.4)
        self.assertEqual(session["finalization_reason"], "cable_disconnected")


    def test_startup_off_does_not_finalize_while_cable_remains_connected(self):
        from custom_components.ev_charge_tracker.const import (
            CONF_CHARGING_ENTITY,
            CONF_FINALIZATION,
            CONF_ODOMETER_ENTITY,
            CONF_PLUGGED_ENTITY,
            FINALIZE_ODOMETER,
        )

        now = datetime(2026, 12, 27, 8, 0, tzinfo=timezone.utc)
        primary = SimpleNamespace(
            state="off",
            last_changed=now - timedelta(seconds=45),
            last_updated=now - timedelta(seconds=45),
        )
        cable = SimpleNamespace(
            state="on",
            last_changed=now - timedelta(hours=8),
            last_updated=now - timedelta(seconds=10),
        )
        session = {
            "status": "charging",
            "started_at": (now - timedelta(hours=10)).isoformat(),
            "ended_at": None,
            "odometer_start_km": 45000.0,
            "soc_max": 95.0,
        }
        config = {
            CONF_CHARGING_ENTITY: "binary_sensor.v2c_charging",
            CONF_PLUGGED_ENTITY: "binary_sensor.v2c_cable",
            CONF_ODOMETER_ENTITY: "sensor.odometer",
            CONF_FINALIZATION: FINALIZE_ODOMETER,
        }
        coordinator = self.make_coordinator(
            session,
            config,
            {
                "binary_sensor.v2c_charging": primary,
                "binary_sensor.v2c_cable": cable,
            },
        )
        coordinator._startup_v2c_recovery_pending = True
        coordinator._startup_v2c_recovery_started_at = now - timedelta(minutes=2)
        coordinator._stop_session = Mock()

        with patch.object(coordinator_module.dt_util, "utcnow", return_value=now):
            coordinator._try_finalize_v2c_automation(session, now)

        coordinator._stop_session.assert_not_called()
        self.assertIsNone(session["ended_at"])
        self.assertEqual(coordinator.data["status"], "charging")
        self.assertIn("cable sigue conectado", coordinator.data["diagnostic"])

if __name__ == "__main__":
    unittest.main()
