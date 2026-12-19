"""Regression tests for bounded in-session coordinator memory."""

import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.const import CONF_ENERGY_ENTITY, CONF_ENERGY_MODE, CONF_POWER_ENTITY, CONF_RANGE_ENTITY, CONF_PARKED_ENTITY, CONF_PLUGGED_ENTITY, CONF_SOC_ENTITY, CONF_CHARGING_ENTITY, CONF_BATTERY_REFERENCE_CAPACITY_KWH, CONF_VAMPIRE_DRAIN_ALERT_THRESHOLD, CONF_VAMPIRE_DRAIN_ALERT_COOLDOWN_HOURS, MAX_HISTORY, MAX_PRICE_SEGMENTS


class CoordinatorMemoryTests(unittest.TestCase):
    def setUp(self):
        self.coordinator = object.__new__(EVChargeCoordinator)
        self.coordinator.config = {
            "tariff_periods": [{"name": "Único", "start": "00:00", "end": "24:00", "days": list(range(7)), "price": 0.11, "price_entity": "sensor.price"}],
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

    def test_legacy_persisted_history_and_telemetry_are_compacted_on_startup(self):
        segments = [
            {"price_per_kwh": 0.01 * (index + 1), "energy_kwh": 0.1, "cost": 0.001 * (index + 1)}
            for index in range(250)
        ]
        session = {
            "power_samples": [{"at": str(index), "power_kw": 1.0} for index in range(2500)],
            "price_samples": [{"at": str(index), "period": "Único", "price": 0.1} for index in range(6000)],
            "tariff_breakdown": {"Único": {
                "energy_kwh": 25.0, "cost": 31.375,
                "price_segments": segments,
            }},
        }
        self.coordinator.data = {
            "session": session,
            "latest": None,
            "history": [
                {"session_id": str(index), "power_samples": [1], "price_samples": [1]}
                for index in range(MAX_HISTORY + 5)
            ],
        }

        changed = self.coordinator._bound_persisted_data()

        bucket = session["tariff_breakdown"]["Único"]
        self.assertTrue(changed)
        self.assertEqual(len(self.coordinator.data["history"]), MAX_HISTORY)
        self.assertEqual(len(session["power_samples"]), 2000)
        self.assertEqual(len(session["price_samples"]), 5000)
        self.assertNotIn("power_samples", self.coordinator.data["history"][0])
        self.assertNotIn("price_samples", self.coordinator.data["history"][0])
        self.assertLessEqual(len(bucket["price_segments"]), MAX_PRICE_SEGMENTS)
        self.assertAlmostEqual(sum(item["energy_kwh"] for item in bucket["price_segments"]), 25.0)
        self.assertAlmostEqual(sum(item["cost"] for item in bucket["price_segments"]), 31.375)

    def test_stale_initial_power_reading_is_not_timestamped_as_a_fresh_sample(self):
        self.coordinator.config = {
            CONF_ENERGY_ENTITY: "sensor.energy",
            CONF_ENERGY_MODE: "session",
            CONF_POWER_ENTITY: "sensor.power",
        }
        self.coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: SimpleNamespace(
                state="3500", last_updated=datetime(2026, 11, 1, tzinfo=timezone.utc),
                last_reported=datetime(2026, 11, 1, tzinfo=timezone.utc),
                attributes={"unit_of_measurement": "W"},
            ))
        )
        self.coordinator.data = {"status": "idle", "session": None}
        with (
            patch.object(self.coordinator, "_read_soc", return_value=None),
            patch.object(self.coordinator, "_read_odometer", return_value=None),
            patch.object(self.coordinator, "_read_energy_kwh", return_value=None),
            patch.object(self.coordinator, "_read_session_price", return_value=None),
            patch.object(self.coordinator, "_currency_code", return_value="EUR"),
            patch.object(self.coordinator, "_read_power_kw", return_value=3.5),
        ):
            self.coordinator._start_session()

        self.assertEqual(self.coordinator.data["session"]["power_samples"], [])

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


    def test_curve_samples_capture_soc_power_and_session_energy_with_bounded_cadence(self):
        now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        self.coordinator.config = {CONF_POWER_ENTITY: "sensor.power"}
        self.coordinator.data = {"session": {
            "ended_at": None, "energy_valid": True, "energy_kwh": 2.5,
            "curve_samples": [],
        }}
        power_state = SimpleNamespace(
            state="7200", last_updated=now, last_reported=now,
            attributes={"unit_of_measurement": "W"},
        )
        self.coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: power_state)
        )
        with (
            patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", side_effect=[
                now, now + timedelta(seconds=5), now + timedelta(seconds=10)
            ]),
            patch.object(self.coordinator, "_read_soc", return_value=42.5),
            patch.object(self.coordinator, "_read_power_kw", return_value=7.2),
        ):
            self.assertTrue(self.coordinator._capture_curve_sample())
            self.assertFalse(self.coordinator._capture_curve_sample())
            self.assertTrue(self.coordinator._capture_curve_sample())

        samples = self.coordinator.data["session"]["curve_samples"]
        self.assertEqual(len(samples), 2)
        self.assertEqual(samples[0]["soc_pct"], 42.5)
        self.assertEqual(samples[0]["power_kw"], 7.2)
        self.assertEqual(samples[0]["energy_kwh"], 2.5)

    def test_curve_sample_omits_stale_power_instead_of_fabricating_a_value(self):
        now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        old = now - timedelta(minutes=10)
        self.coordinator.config = {CONF_POWER_ENTITY: "sensor.power"}
        self.coordinator.data = {"session": {
            "ended_at": None, "energy_valid": True, "energy_kwh": 1.25,
            "curve_samples": [],
        }}
        power_state = SimpleNamespace(
            state="7200", last_updated=old, last_reported=old,
            attributes={"unit_of_measurement": "W"},
        )
        self.coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: power_state)
        )
        with (
            patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now),
            patch.object(self.coordinator, "_read_soc", return_value=35.0),
            patch.object(self.coordinator, "_read_power_kw", return_value=7.2),
        ):
            self.assertTrue(self.coordinator._capture_curve_sample())

        sample = self.coordinator.data["session"]["curve_samples"][0]
        self.assertEqual(sample["soc_pct"], 35.0)
        self.assertEqual(sample["energy_kwh"], 1.25)
        self.assertNotIn("power_kw", sample)

    def test_curve_sample_captures_configured_vehicle_range_in_kilometres(self):
        now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_POWER_ENTITY: "sensor.power",
            CONF_RANGE_ENTITY: "sensor.range",
        }
        self.coordinator.data = {"session": {
            "ended_at": None, "energy_valid": False, "curve_samples": [],
        }}
        states = {
            "sensor.power": SimpleNamespace(
                state="0", last_updated=now, last_reported=now,
                attributes={"unit_of_measurement": "W"},
            ),
            "sensor.range": SimpleNamespace(
                state="120", last_updated=now, last_reported=now,
                attributes={"unit_of_measurement": "km"},
            ),
        }
        self.coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
        )
        with (
            patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now),
            patch.object(self.coordinator, "_read_soc", return_value=52.0),
            patch.object(self.coordinator, "_read_power_kw", return_value=0.0),
        ):
            self.assertTrue(self.coordinator._capture_curve_sample())

        sample = self.coordinator.data["session"]["curve_samples"][0]
        self.assertEqual(sample["range_km"], 120.0)
        self.assertEqual(sample["range_at"], now.isoformat())

    def test_curve_history_is_retained_only_for_twenty_most_recent_sessions(self):
        self.coordinator.data = {
            "session": None,
            "latest": None,
            "history": [{"curve_samples": [{"at": "2026-12-18T12:00:00+00:00"}]} for _ in range(25)],
        }

        self.assertTrue(self.coordinator._bound_persisted_data())
        self.assertIn("curve_samples", self.coordinator.data["history"][0])
        self.assertIn("curve_samples", self.coordinator.data["history"][19])
        self.assertNotIn("curve_samples", self.coordinator.data["history"][20])
        self.assertNotIn("curve_samples", self.coordinator.data["history"][24])

    def test_dc_energy_counter_modes_use_correct_session_baselines(self):
        for mode, initial_reading, expected_baseline, next_reading, expected_delta in (
            ("session", 0.0, 0.0, 2.5, 2.5),
            ("cumulative", 125.0, 125.0, 127.5, 2.5),
        ):
            self.coordinator.config = {
                "dc_energy_entity": "sensor.dc_energy",
                "dc_energy_mode": mode,
            }
            self.coordinator.data = {"status": "idle", "session": None}
            self.coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: None))
            with (
                patch.object(self.coordinator, "_read_soc", return_value=50.0),
                patch.object(self.coordinator, "_read_odometer", return_value=1000.0),
                patch.object(self.coordinator, "_read_energy_kwh", return_value=None),
                patch.object(self.coordinator, "_read_dc_energy_kwh", return_value=initial_reading),
                patch.object(self.coordinator, "_read_session_price", return_value=None),
                patch.object(self.coordinator, "_currency_code", return_value="EUR"),
                patch.object(self.coordinator, "_capture_initial_tariff_prices"),
                patch.object(self.coordinator, "_capture_curve_sample"),
            ):
                self.coordinator._start_session()
            session = self.coordinator.data["session"]
            self.assertAlmostEqual(session["dc_energy_baseline_kwh"], expected_baseline)
            self.assertAlmostEqual(session["last_dc_energy_sample_kwh"], expected_baseline)
            self.coordinator._capture_dc_energy_measurement(next_reading)
            self.assertAlmostEqual(session["dc_energy_kwh"], expected_delta)
            self.assertTrue(session["dc_energy_valid"])

    def test_dc_energy_counter_reset_rebaselines_without_negative_energy(self):
        self.coordinator.config = {
            "dc_energy_entity": "sensor.dc_energy",
            "dc_energy_mode": "cumulative",
        }
        self.coordinator.data = {"session": {
            "dc_energy_source_entity": "sensor.dc_energy",
            "dc_energy_kwh": 4.0,
            "dc_energy_valid": True,
            "last_dc_energy_sample_kwh": 130.0,
            "dc_energy_baseline_kwh": 126.0,
        }}
        self.coordinator._capture_dc_energy_measurement(1.0)
        self.assertEqual(self.coordinator.data["session"]["dc_energy_kwh"], 4.0)
        self.assertEqual(self.coordinator.data["session"]["last_dc_energy_sample_kwh"], 1.0)
        self.coordinator._capture_dc_energy_measurement(1.4)
        self.assertAlmostEqual(self.coordinator.data["session"]["dc_energy_kwh"], 4.4)

    def test_vampire_drain_requires_explicit_parked_unplugged_and_idle_signals(self):
        now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
            CONF_CHARGING_ENTITY: "binary_sensor.charging",
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80,
        }
        self.coordinator.data = {"session": None, "status": "idle", "vampire_drain_samples": []}
        states = {
            "binary_sensor.parked": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
            "binary_sensor.plugged": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
            "binary_sensor.charging": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
            "sensor.soc": SimpleNamespace(state="60", last_reported=now, last_updated=now, attributes={"unit_of_measurement": "%"}),
        }
        self.coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: states.get(entity_id)))
        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now):
            self.assertFalse(self.coordinator._capture_vampire_drain_observation())
        self.assertEqual(self.coordinator.data["vampire_drain_samples"], [])
        states["binary_sensor.parked"].state = "on"
        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now):
            self.assertTrue(self.coordinator._capture_vampire_drain_observation())
        self.assertEqual(len(self.coordinator.data["vampire_drain_samples"]), 1)

    def test_vampire_drain_sampling_is_throttled_to_preserve_a_long_window(self):
        start = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
            CONF_CHARGING_ENTITY: "binary_sensor.charging",
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80,
        }
        self.coordinator.data = {"session": None, "status": "idle", "vampire_drain_samples": []}
        states = {}
        self.coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: states.get(entity_id)))
        for minutes in (0, 1, 2, 4, 5, 6, 10):
            now = start + timedelta(minutes=minutes)
            states.update({
                "binary_sensor.parked": SimpleNamespace(state="on", last_reported=now, last_updated=now, attributes={}),
                "binary_sensor.plugged": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
                "binary_sensor.charging": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
                "sensor.soc": SimpleNamespace(state="60", last_reported=now, last_updated=now, attributes={"unit_of_measurement": "%"}),
            })
            with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now):
                self.coordinator._capture_vampire_drain_observation()
        samples = self.coordinator.data["vampire_drain_samples"]
        self.assertEqual(len(samples), 3)
        self.assertEqual(
            [datetime.fromisoformat(item["at"]) for item in samples],
            [start, start + timedelta(minutes=5), start + timedelta(minutes=10)],
        )

    def test_vampire_drain_estimate_requires_six_hours_and_uses_configured_capacity(self):
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
            CONF_CHARGING_ENTITY: "binary_sensor.charging",
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80,
        }
        self.coordinator.data = {"session": None, "status": "idle", "vampire_drain_samples": []}
        states = {}
        self.coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: states.get(entity_id)))
        start = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)
        for hours, soc in ((0, 60), (2, 59.6), (4, 59.2), (6, 58.8)):
            now = start + timedelta(hours=hours)
            states.update({
                "binary_sensor.parked": SimpleNamespace(state="on", last_reported=now, last_updated=now, attributes={}),
                "binary_sensor.plugged": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
                "binary_sensor.charging": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
                "sensor.soc": SimpleNamespace(state=str(soc), last_reported=now, last_updated=now, attributes={"unit_of_measurement": "%"}),
            })
            with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now):
                self.coordinator._capture_vampire_drain_observation()
        result = self.coordinator.data["vampire_drain"]
        self.assertEqual(result["status"], "available")
        self.assertAlmostEqual(result["soc_percent_per_day"], 4.8, places=2)
        self.assertAlmostEqual(result["energy_kwh_per_day"], 3.84, places=2)
        self.assertAlmostEqual(result["average_power_w"], 160.0, places=1)

    def test_vampire_drain_exposes_independent_24h_and_7d_windows(self):
        end = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80,
        }
        samples = []
        # Five-minute samples span eight days. SOC falls linearly by 0.1
        # percentage points per day, giving both windows enough resolution.
        for index in range(8 * 24 * 12 + 1):
            at = end - timedelta(minutes=5 * (8 * 24 * 12 - index))
            elapsed_days = (at - (end - timedelta(days=8))).total_seconds() / 86400
            samples.append({"at": at.isoformat(), "soc_pct": round(70 - elapsed_days * 0.8, 3)})
        self.coordinator.data = {"vampire_drain_samples": samples}
        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=end):
            self.coordinator._refresh_vampire_drain()

        windows = self.coordinator.data["vampire_drain"]["windows"]
        self.assertEqual(windows["24h"]["status"], "available")
        self.assertEqual(windows["7d"]["status"], "available")
        self.assertAlmostEqual(windows["24h"]["soc_percent_per_day"], 0.8, places=2)
        self.assertAlmostEqual(windows["7d"]["soc_percent_per_day"], 0.8, places=2)
        self.assertAlmostEqual(windows["24h"]["energy_kwh_per_day"], 0.64, places=2)
        self.assertAlmostEqual(windows["7d"]["energy_kwh_per_day"], 0.64, places=2)

    def test_vampire_drain_reports_soc_rate_without_configured_battery_capacity(self):
        end = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
        }
        self.coordinator.data = {
            "vampire_drain_samples": [
                {"at": (end - timedelta(hours=8)).isoformat(), "soc_pct": 60.0},
                {"at": (end - timedelta(hours=4)).isoformat(), "soc_pct": 59.7},
                {"at": end.isoformat(), "soc_pct": 59.4},
            ]
        }
        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=end):
            self.coordinator._refresh_vampire_drain()
        result = self.coordinator.data["vampire_drain"]
        self.assertEqual(result["status"], "available")
        self.assertAlmostEqual(result["soc_percent_per_day"], 1.8, places=2)
        self.assertIsNone(result["energy_kwh_per_day"])
        self.assertIsNone(result["average_power_w"])

    def test_vampire_drain_retains_more_than_seven_days_of_five_minute_samples(self):
        start = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
            CONF_CHARGING_ENTITY: "binary_sensor.charging",
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80,
        }
        self.coordinator.data = {"session": None, "status": "idle", "vampire_drain_samples": []}
        states = {}
        self.coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: states.get(entity_id)))
        for index in range(2105):
            now = start + timedelta(minutes=5 * index)
            states.update({
                "binary_sensor.parked": SimpleNamespace(state="on", last_reported=now, last_updated=now, attributes={}),
                "binary_sensor.plugged": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
                "binary_sensor.charging": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
                "sensor.soc": SimpleNamespace(state="60", last_reported=now, last_updated=now, attributes={"unit_of_measurement": "%"}),
            })
            with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now):
                self.coordinator._capture_vampire_drain_observation()
        self.assertEqual(len(self.coordinator.data["vampire_drain_samples"]), 2100)

    def test_vampire_drain_window_resets_when_vehicle_is_unparked(self):
        now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
            CONF_CHARGING_ENTITY: "binary_sensor.charging",
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80,
        }
        self.coordinator.data = {"session": None, "status": "idle", "vampire_drain_samples": [{"at": now.isoformat(), "soc_pct": 50}]}
        states = {
            "binary_sensor.parked": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
            "binary_sensor.plugged": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
            "binary_sensor.charging": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
            "sensor.soc": SimpleNamespace(state="49", last_reported=now, last_updated=now, attributes={"unit_of_measurement": "%"}),
        }
        self.coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: states.get(entity_id)))
        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now):
            self.assertTrue(self.coordinator._capture_vampire_drain_observation())
        self.assertEqual(self.coordinator.data["vampire_drain_samples"], [])


    def test_vampire_drain_window_resets_when_a_charge_session_is_active(self):
        now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
            CONF_CHARGING_ENTITY: "binary_sensor.charging",
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80,
        }
        self.coordinator.data = {
            "session": {"started_at": now.isoformat()},
            "status": "charging",
            "vampire_drain_samples": [{"at": now.isoformat(), "soc_pct": 50}],
        }
        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now):
            self.assertTrue(self.coordinator._capture_vampire_drain_observation())
        self.assertEqual(self.coordinator.data["vampire_drain_samples"], [])

    def test_vampire_drain_rejects_implausible_soc_drop(self):
        end = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
            CONF_CHARGING_ENTITY: "binary_sensor.charging",
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80,
        }
        self.coordinator.data = {
            "vampire_drain_samples": [
                {"at": (end - timedelta(hours=6)).isoformat(), "soc_pct": 50},
                {"at": (end - timedelta(hours=4)).isoformat(), "soc_pct": 48},
                {"at": (end - timedelta(hours=2)).isoformat(), "soc_pct": 46},
                {"at": end.isoformat(), "soc_pct": 45},
            ],
        }
        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=end):
            self.coordinator._refresh_vampire_drain()
        self.assertEqual(self.coordinator.data["vampire_drain"]["status"], "implausible_rate")
        self.assertIsNone(self.coordinator.data["vampire_drain"]["energy_kwh_per_day"])

    def test_vampire_drain_invalid_soc_unit_breaks_continuity(self):
        now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
            CONF_CHARGING_ENTITY: "binary_sensor.charging",
        }
        self.coordinator.data = {
            "session": None,
            "status": "idle",
            "vampire_drain_samples": [{"at": (now - timedelta(minutes=5)).isoformat(), "soc_pct": 60}],
        }
        states = {
            "binary_sensor.parked": SimpleNamespace(state="on", last_reported=now, last_updated=now, attributes={}),
            "binary_sensor.plugged": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
            "binary_sensor.charging": SimpleNamespace(state="off", last_reported=now, last_updated=now, attributes={}),
            "sensor.soc": SimpleNamespace(state="59.9", last_reported=now, last_updated=now, attributes={"unit_of_measurement": "kWh"}),
        }
        self.coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: states.get(entity_id)))
        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now):
            self.assertTrue(self.coordinator._capture_vampire_drain_observation())
        self.assertEqual(len(self.coordinator.data["vampire_drain_samples"]), 0)

    def test_vampire_drain_alert_notifies_once_per_configured_cooldown(self):
        now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
        service_call = AsyncMock()
        self.coordinator.hass = SimpleNamespace(services=SimpleNamespace(async_call=service_call))
        self.coordinator.entry = SimpleNamespace(entry_id="test_profile")
        self.coordinator.config = {
            CONF_VAMPIRE_DRAIN_ALERT_THRESHOLD: 1.0,
            CONF_VAMPIRE_DRAIN_ALERT_COOLDOWN_HOURS: 24,
            "vehicle_name": "EV",
            "charger_name": "Garaje",
        }
        self.coordinator.data = {
            "vampire_drain": {
                "windows": {
                    "24h": {"status": "available", "soc_percent_per_day": 1.8},
                    "7d": {"status": "available", "soc_percent_per_day": 1.2},
                }
            }
        }
        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=now):
            self.assertTrue(asyncio.run(self.coordinator._async_check_vampire_drain_alert()))
            self.assertFalse(asyncio.run(self.coordinator._async_check_vampire_drain_alert()))
        self.assertEqual(service_call.await_count, 1)
        self.assertEqual(self.coordinator.data["vampire_drain_alert_last_notified"], now.isoformat())

    def test_vampire_drain_alert_can_be_disabled_with_zero_threshold(self):
        service_call = AsyncMock()
        self.coordinator.hass = SimpleNamespace(services=SimpleNamespace(async_call=service_call))
        self.coordinator.entry = SimpleNamespace(entry_id="test_profile")
        self.coordinator.config = {CONF_VAMPIRE_DRAIN_ALERT_THRESHOLD: 0}
        self.coordinator.data = {
            "vampire_drain": {
                "windows": {"24h": {"status": "available", "soc_percent_per_day": 3.0}}
            }
        }
        self.assertFalse(asyncio.run(self.coordinator._async_check_vampire_drain_alert()))
        service_call.assert_not_awaited()

if __name__ == "__main__":
    unittest.main()
