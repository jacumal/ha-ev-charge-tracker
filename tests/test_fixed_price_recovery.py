"""Regression tests for fixed-price sensor recovery during an active session."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.const import (
    CONF_PRICE_ENTITY,
    CONF_PRICE_MODE,
    PRICE_MODE_SENSOR,
)


class FixedPriceRecoveryTests(unittest.TestCase):
    def make_coordinator(self, initial_price=None):
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {
            CONF_PRICE_ENTITY: "sensor.electricity_price",
            CONF_PRICE_MODE: PRICE_MODE_SENSOR,
        }
        coordinator.data = {
            "session": {
                "price_per_kwh": initial_price,
                "cost_complete": initial_price is not None,
                "priced_energy_kwh": 0.0,
                "unpriced_energy_kwh": 2.4,
            }
        }
        coordinator._read_session_price = Mock(return_value=0.2008)
        coordinator._capture_measurements = Mock()
        coordinator._try_finalize = Mock()
        coordinator._refresh_source_diagnostic = Mock()
        coordinator.async_set_updated_data = Mock()
        coordinator._schedule_save = Mock()
        coordinator._clear_source_diagnostic = Mock()
        return coordinator

    def event(self):
        return SimpleNamespace(data={
            "entity_id": "sensor.electricity_price",
            "new_state": SimpleNamespace(state="0.2008"),
        })

    def test_price_is_captured_when_sensor_recovers_during_session(self):
        coordinator = self.make_coordinator()

        coordinator._handle_state_change(self.event())

        session = coordinator.data["session"]
        self.assertEqual(session["price_per_kwh"], 0.2008)
        self.assertFalse(session["cost_complete"])
        # Previously delivered energy remains explicitly unpriced.
        self.assertEqual(session["unpriced_energy_kwh"], 2.4)
        self.assertEqual(session["priced_energy_kwh"], 0.0)
        coordinator._read_session_price.assert_called_once()

    def test_recovered_price_does_not_overwrite_existing_session_price(self):
        coordinator = self.make_coordinator(initial_price=0.15)

        coordinator._handle_state_change(self.event())

        self.assertEqual(coordinator.data["session"]["price_per_kwh"], 0.15)
        coordinator._read_session_price.assert_not_called()


if __name__ == "__main__":
    unittest.main()
