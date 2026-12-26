"""Initial battery SOC snapshot regression tests."""

import unittest
from datetime import timedelta
from types import SimpleNamespace

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.const import CONF_SOC_ENTITY
from custom_components.ev_charge_tracker import coordinator as coordinator_module


class InitialSocSnapshotTests(unittest.TestCase):
    def make_coordinator(self, state):
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {CONF_SOC_ENTITY: "sensor.vehicle_soc"}
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: state)
        )
        coordinator.data = {"status": "idle", "session": None}
        return coordinator

    def test_session_start_captures_latest_known_soc_even_when_22_minutes_old(self):
        observed_at = coordinator_module.dt_util.utcnow() - timedelta(minutes=22)
        state = SimpleNamespace(
            state="18.1",
            last_reported=observed_at,
            last_updated=observed_at,
            attributes={"unit_of_measurement": "%"},
        )
        coordinator = self.make_coordinator(state)

        coordinator._start_session()

        self.assertEqual(coordinator.data["session"]["soc_start"], 18.1)
        self.assertEqual(coordinator.data["session"]["soc_max"], 18.1)
        self.assertIsNone(coordinator.data["session"]["soc_end"])

    def test_stale_soc_is_still_rejected_for_fresh_observations(self):
        observed_at = coordinator_module.dt_util.utcnow() - timedelta(minutes=22)
        state = SimpleNamespace(
            state="18.1",
            last_reported=observed_at,
            last_updated=observed_at,
            attributes={"unit_of_measurement": "%"},
        )
        coordinator = self.make_coordinator(state)

        self.assertIsNone(coordinator._read_soc())

    def test_unknown_or_unavailable_soc_is_not_used_as_initial_snapshot(self):
        for value in ("unknown", "unavailable"):
            with self.subTest(value=value):
                state = SimpleNamespace(
                    state=value,
                    last_reported=coordinator_module.dt_util.utcnow(),
                    attributes={"unit_of_measurement": "%"},
                )
                coordinator = self.make_coordinator(state)
                self.assertIsNone(coordinator._read_soc(require_fresh=False))

    def test_later_soc_refresh_never_backfills_missing_initial_snapshot(self):
        """A later vehicle update must not masquerade as the session-start SOC."""
        state = SimpleNamespace(
            state="53",
            last_reported=coordinator_module.dt_util.utcnow(),
            last_updated=coordinator_module.dt_util.utcnow(),
            attributes={"unit_of_measurement": "%"},
        )
        coordinator = self.make_coordinator(state)
        coordinator.config.update({
            "energy_entity": "sensor.energy",
            "power_entity": None,
            "odometer_entity": None,
        })
        coordinator.data["session"] = {
            "started_at": (coordinator_module.dt_util.utcnow() - timedelta(minutes=2)).isoformat(),
            "soc_start": None,
            "soc_max": 51.0,
            "soc_last": None,
            "soc_last_at": None,
            "ended_at": None,
        }

        coordinator._capture_measurements("sensor.vehicle_soc", "53")

        self.assertIsNone(coordinator.data["session"]["soc_start"])
        self.assertEqual(coordinator.data["session"]["soc_last"], 53.0)
        self.assertEqual(coordinator.data["session"]["soc_max"], 53.0)

    def test_zero_percent_soc_is_used_as_initial_snapshot(self):
        state = SimpleNamespace(
            state="0",
            last_reported=coordinator_module.dt_util.utcnow(),
            attributes={"unit_of_measurement": "%"},
        )
        coordinator = self.make_coordinator(state)
        self.assertEqual(coordinator._read_soc(require_fresh=False), 0.0)

    def test_invalid_soc_or_non_percent_unit_is_not_used_as_initial_snapshot(self):
        for value, unit in (("101", "%"), ("-1", "%"), ("18.1", "kWh"), ("not-a-number", "%")):
            with self.subTest(value=value, unit=unit):
                state = SimpleNamespace(
                    state=value,
                    last_reported=coordinator_module.dt_util.utcnow(),
                    attributes={"unit_of_measurement": unit},
                )
                coordinator = self.make_coordinator(state)
                self.assertIsNone(coordinator._read_soc(require_fresh=False))


if __name__ == "__main__":
    unittest.main()
