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

    def test_start_at_51_percent_then_refresh_to_53_keeps_initial_and_curve_aligned(self):
        """The trigger-time SOC remains 51% while live SOC advances to 53%."""
        state = SimpleNamespace(
            state="51",
            last_reported=coordinator_module.dt_util.utcnow(),
            last_updated=coordinator_module.dt_util.utcnow(),
            attributes={"unit_of_measurement": "%"},
        )
        coordinator = self.make_coordinator(state)
        coordinator.config.update({
            "energy_entity": "sensor.energy",
            "energy_mode": "session",
            "dc_energy_entity": None,
            "dc_energy_mode": "session",
            "power_entity": None,
            "odometer_entity": None,
            "range_entity": None,
            "price_mode": "manual",
            "currency": "EUR",
        })
        coordinator._read_odometer = lambda **kwargs: None
        coordinator._read_energy_kwh = lambda: None
        coordinator._read_dc_energy_kwh = lambda: None
        coordinator._domestic_efficiency_metadata = lambda: {}
        coordinator._capture_initial_tariff_prices = lambda session, now: None
        coordinator._refresh_energy_efficiency = lambda: None
        coordinator._read_session_price = lambda: None

        coordinator._start_session()
        session = coordinator.data["session"]
        self.assertEqual(session["soc_start"], 51.0)
        self.assertEqual(session["curve_samples"][0]["soc_pct"], 51.0)

        state.state = "53"
        state.last_reported = coordinator_module.dt_util.utcnow() + timedelta(seconds=1)
        state.last_updated = state.last_reported
        coordinator._capture_measurements("sensor.vehicle_soc", "53")

        self.assertEqual(session["soc_start"], 51.0)
        self.assertEqual(session["soc_last"], 53.0)
        self.assertEqual(session["soc_max"], 53.0)
        self.assertEqual(session["curve_samples"][0]["soc_pct"], 51.0)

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

    def test_persisted_active_and_completed_records_keep_initial_soc(self):
        """Startup compaction must not rewrite the initial SOC snapshot."""
        coordinator = self.make_coordinator(None)
        active = {
            "started_at": "2026-12-26T19:00:00+00:00",
            "soc_start": 51.0,
            "soc_last": 53.0,
            "soc_max": 53.0,
            "curve_samples": [
                {"at": "2026-12-26T19:00:00+00:00", "soc_pct": 51.0},
                {"at": "2026-12-26T19:05:00+00:00", "soc_pct": 53.0},
            ],
        }
        completed = {
            "session_id": active["started_at"],
            "soc_start": 51.0,
            "soc_end": 53.0,
        }
        coordinator.data = {
            "session": active,
            "latest": completed.copy(),
            "history": [completed.copy()],
        }

        coordinator._bound_persisted_data()

        self.assertEqual(coordinator.data["session"]["soc_start"], 51.0)
        self.assertEqual(coordinator.data["session"]["soc_last"], 53.0)
        self.assertEqual(coordinator.data["session"]["curve_samples"][0]["soc_pct"], 51.0)
        self.assertEqual(coordinator.data["latest"]["soc_start"], 51.0)
        self.assertEqual(coordinator.data["history"][0]["soc_start"], 51.0)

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


def test_provisional_start_requires_small_measured_intake_and_fresh_report():
    now = coordinator_module.dt_util.utcnow()
    c = object.__new__(EVChargeCoordinator)
    c.config = {"battery_reference_capacity_kwh": 81.9}
    for overrides in ({"soc_start_quality": "confirmed"}, {"energy_valid": False}, {"energy_kwh": 4.0},
                      {"started_at": (now - timedelta(minutes=20)).isoformat()}):
        session = {"started_at": (now - timedelta(minutes=8)).isoformat(), "soc_start": 31.,
                   "soc_start_quality": "provisional", "energy_valid": True, "energy_kwh": .6, **overrides}
        assert not c._reconcile_initial_soc(session, 25., now)
        assert session["soc_start"] == 31.
    session = {"started_at": (now - timedelta(minutes=8)).isoformat(), "soc_start": 31.,
               "soc_start_quality": "provisional", "energy_valid": True, "energy_kwh": .6}
    assert c._reconcile_initial_soc(session, 25., now)
    assert session["soc_start_quality"] == "early_observation"
    assert not c._reconcile_initial_soc(session, 24., now)
    assert session["soc_start"] == 25.
