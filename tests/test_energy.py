"""Unit tests for energy counter normalization and deltas."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from custom_components.ev_charge_tracker.coordinator import (
    _energy_delta,
    _normalize_energy,
)


class EnergyCounterTests(unittest.TestCase):
    def test_normalizes_kwh(self):
        self.assertEqual(_normalize_energy("12.345", "kWh"), 12.345)

    def test_normalizes_wh(self):
        self.assertEqual(_normalize_energy("1250", "Wh"), 1.25)

    def test_rejects_unknown_values_and_units(self):
        self.assertIsNone(_normalize_energy("unavailable", "kWh"))
        self.assertIsNone(_normalize_energy("12", "W"))
        self.assertIsNone(_normalize_energy("-1", "kWh"))

    def test_cumulative_counter_counts_only_increase(self):
        self.assertAlmostEqual(_energy_delta(1234.5, 1236.0), 1.5)

    def test_counter_reset_requires_new_baseline(self):
        self.assertIsNone(_energy_delta(1236.0, 0.0))

    def test_first_sample_is_not_an_implicit_delta(self):
        self.assertIsNone(_energy_delta(None, 4.2))

    def test_initial_positive_session_counter_reading_is_counted(self):
        from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
        from custom_components.ev_charge_tracker.const import (
            CONF_ENERGY_ENTITY, CONF_ENERGY_MODE, ENERGY_MODE_SESSION,
        )

        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {
            CONF_ENERGY_ENTITY: "sensor.session_energy",
            CONF_ENERGY_MODE: ENERGY_MODE_SESSION,
        }
        energy_state = SimpleNamespace(
            state="0.25",
            attributes={"unit_of_measurement": "kWh"},
        )
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: energy_state)
        )
        coordinator.data = {"status": "idle", "session": None, "diagnostic": ""}
        coordinator._read_soc = Mock(return_value=None)
        coordinator._read_odometer = Mock(return_value=None)
        # A session-mode meter is stable across the several reads performed
        # during session initialization and the AC/DC efficiency refresh.
        coordinator._read_energy_kwh = Mock(return_value=0.25)
        coordinator._read_session_price = Mock(return_value=0.20)
        coordinator._currency_code = Mock(return_value="EUR")
        coordinator._capture_initial_tariff_prices = Mock()
        coordinator._allocate_tariff_delta = Mock()

        coordinator._start_session()

        session = coordinator.data["session"]
        self.assertAlmostEqual(session["energy_kwh"], 0.25)
        self.assertTrue(session["energy_valid"])
        coordinator._allocate_tariff_delta.assert_called_once()


if __name__ == "__main__":
    unittest.main()
