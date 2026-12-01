"""Regression tests for bounded in-session coordinator memory."""

import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator


class CoordinatorMemoryTests(unittest.TestCase):
    def setUp(self):
        self.coordinator = object.__new__(EVChargeCoordinator)
        self.coordinator.config = {
            "tariff_periods": [{"name": "Único", "price_entity": "sensor.price"}],
        }
        self.coordinator.data = {"diagnostic": "", "session": {
            "tariff_breakdown": {},
            "priced_energy_kwh": 0.0,
            "unpriced_energy_kwh": 0.0,
            "cost_complete": True,
        }}

    def _allocation(self, price, energy=0.1):
        return {
            "method": "time_fallback",
            "priced_energy_kwh": energy,
            "unpriced_energy_kwh": 0.0,
            "breakdown": [{
                "period": "Único",
                "energy_kwh": energy,
                "cost": energy * price,
                "priced_energy_kwh": energy,
                "unpriced_energy_kwh": 0.0,
                "price_per_kwh": price,
                "price_segments": [{
                    "price_per_kwh": price,
                    "energy_kwh": energy,
                    "cost": energy * price,
                }],
            }],
        }

    def test_restart_price_snapshots_remain_bounded(self):
        self.coordinator.config["tariff_periods"] = [
            {"name": "Único", "price_entity": "sensor.price"}
        ]
        session = {"price_samples": []}
        with patch.object(self.coordinator, "_read_tariff_price", return_value=0.11):
            for index in range(6000):
                self.coordinator._capture_initial_tariff_prices(
                    session, datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat()
                )
        self.assertEqual(len(session["price_samples"]), 5000)

    def test_repeated_energy_samples_at_same_price_merge_into_one_segment(self):
        start = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        with patch(
            "custom_components.ev_charge_tracker.coordinator.allocate_energy_by_dynamic_price"
        ) as allocate:
            allocate.side_effect = [self._allocation(0.11), self._allocation(0.11)]
            for index in range(2):
                self.coordinator._allocate_tariff_delta(
                    self.coordinator.data["session"],
                    start + timedelta(minutes=index),
                    start + timedelta(minutes=index + 1),
                    0.1,
                )

        bucket = self.coordinator.data["session"]["tariff_breakdown"]["Único"]
        self.assertEqual(len(bucket["price_segments"]), 1)
        self.assertAlmostEqual(bucket["price_segments"][0]["energy_kwh"], 0.2)
        self.assertAlmostEqual(bucket["price_segments"][0]["cost"], 0.022)
        self.assertAlmostEqual(bucket["energy_kwh"], 0.2)
        self.assertAlmostEqual(bucket["cost"], 0.022)

    def test_dynamic_price_breakdown_is_capped_without_losing_energy_or_cost(self):
        start = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        with patch(
            "custom_components.ev_charge_tracker.coordinator.allocate_energy_by_dynamic_price"
        ) as allocate:
            allocate.side_effect = [self._allocation(0.01 * (index + 1)) for index in range(150)]
            for index in range(150):
                self.coordinator._allocate_tariff_delta(
                    self.coordinator.data["session"],
                    start + timedelta(minutes=index),
                    start + timedelta(minutes=index + 1),
                    0.1,
                )

        bucket = self.coordinator.data["session"]["tariff_breakdown"]["Único"]
        self.assertLessEqual(len(bucket["price_segments"]), 100)
        self.assertAlmostEqual(bucket["energy_kwh"], 15.0)
        self.assertAlmostEqual(bucket["cost"], sum(0.1 * (0.01 * (index + 1)) for index in range(150)), places=5)

    def test_price_change_creates_a_second_aggregate_not_one_per_sample(self):
        start = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        with patch(
            "custom_components.ev_charge_tracker.coordinator.allocate_energy_by_dynamic_price"
        ) as allocate:
            allocate.side_effect = [
                self._allocation(0.11), self._allocation(0.11),
                self._allocation(0.20), self._allocation(0.20),
            ]
            for index in range(4):
                self.coordinator._allocate_tariff_delta(
                    self.coordinator.data["session"],
                    start + timedelta(minutes=index),
                    start + timedelta(minutes=index + 1),
                    0.1,
                )

        bucket = self.coordinator.data["session"]["tariff_breakdown"]["Único"]
        self.assertEqual(len(bucket["price_segments"]), 2)
        self.assertEqual([item["price_per_kwh"] for item in bucket["price_segments"]], [0.11, 0.20])
        self.assertAlmostEqual(bucket["energy_kwh"], 0.4)
        self.assertAlmostEqual(bucket["cost"], 0.062)


if __name__ == "__main__":
    unittest.main()
