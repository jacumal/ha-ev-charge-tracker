"""Regression tests for bounded in-session coordinator memory."""

import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.const import CONF_ENERGY_ENTITY, CONF_ENERGY_MODE, CONF_ODOMETER_ENTITY, CONF_ODOMETER_UNIT, CONF_POWER_ENTITY, CONF_PRICE_ENTITY, CONF_PRICE_MODE, CONF_PARKED_ENTITY, CONF_PLUGGED_ENTITY, CONF_SOC_ENTITY, CONF_CHARGING_ENTITY, CONF_BATTERY_REFERENCE_CAPACITY_KWH, CONF_VAMPIRE_DRAIN_ALERT_THRESHOLD, CONF_VAMPIRE_DRAIN_ALERT_COOLDOWN_HOURS, MAX_HISTORY, MAX_PRICE_SEGMENTS, PRICE_MODE_SENSOR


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

    def test_vampire_drain_window_is_cleared_while_a_charge_session_is_active(self):
        samples = [
            {"at": "2026-12-19T08:00:00+00:00", "soc_pct": 70.0},
            {"at": "2026-12-19T08:05:00+00:00", "soc_pct": 69.9},
        ]
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
        }
        self.coordinator.data = {
            "session": {"status": "charging"},
            "status": "charging",
            "vampire_drain_samples": samples,
        }

        changed = self.coordinator._capture_vampire_drain_observation()

        self.assertTrue(changed)
        self.assertEqual(self.coordinator.data["vampire_drain_samples"], [])
        self.assertEqual(self.coordinator.data["vampire_drain"]["status"], "collecting")
        self.assertEqual(self.coordinator.data["vampire_drain"]["sample_count"], 0)

    def test_live_efficiency_refresh_preserves_curve_samples_in_active_session(self):
        curve_samples = [
            {"at": "2026-12-19T08:00:00+00:00", "soc_pct": 40.0, "power_kw": 7.2, "energy_kwh": 0.0},
            {"at": "2026-12-19T08:10:00+00:00", "soc_pct": 45.0, "power_kw": 7.1, "energy_kwh": 1.2},
        ]
        session = {
            "energy_kwh": 10.0,
            "energy_valid": True,
            "dc_energy_kwh": 8.5,
            "dc_energy_valid": True,
            "dc_energy_source_entity": "sensor.dc_energy",
            "curve_samples": curve_samples,
            "soc_start": 40.0,
            "soc_last": 52.0,
            "soc_max": 52.0,
        }
        self.coordinator.config = {
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0,
            "dc_energy_entity": "sensor.dc_energy",
        }
        self.coordinator.data = {"session": session, "latest": None}
        self.coordinator._read_dc_energy_kwh = lambda: 8.5
        self.coordinator._read_energy_kwh = lambda: 10.0
        self.coordinator._read_soc = lambda: 52.0

        self.coordinator._refresh_energy_efficiency()

        self.assertEqual(session["curve_samples"], curve_samples)
        self.assertIsInstance(session.get("energy_efficiency"), dict)
        self.assertIs(self.coordinator.data["energy_efficiency"], session["energy_efficiency"])
        self.assertIn(session["energy_efficiency"].get("status"), {"available", "in_progress"})

    def test_active_curve_survives_restart_compaction_and_completed_history_is_bounded(self):
        active_samples = [
            {"at": f"2026-12-19T08:{index // 60:02d}:{index % 60:02d}+00:00", "soc_pct": 40 + index / 100}
            for index in range(1600)
        ]
        old_history = [
            {"session_id": f"old-{index}", "curve_samples": [{"at": "2026-12-01T08:00:00+00:00", "soc_pct": 50}]}
            for index in range(22)
        ]
        self.coordinator.data = {
            "session": {"status": "charging", "curve_samples": active_samples},
            "latest": {"session_id": "latest", "curve_samples": [{"at": "2026-12-19T09:00:00+00:00", "soc_pct": 70}]},
            "history": old_history,
            "diagnostic": "",
        }

        changed = self.coordinator._bound_persisted_data()

        self.assertTrue(changed)
        # Active telemetry remains available after a restart, but is bounded.
        self.assertLessEqual(len(self.coordinator.data["session"]["curve_samples"]), 1500)
        self.assertEqual(self.coordinator.data["session"]["curve_samples"][0], active_samples[0])
        self.assertTrue(self.coordinator.data["session"]["curve_compacted"])
        self.assertEqual(
            self.coordinator.data["session"]["curve_samples"][-1]["soc_pct"],
            active_samples[-1]["soc_pct"],
        )
        # The newest completed record may retain its curve; older records are
        # compacted so long-running installations do not grow without bound.
        self.assertIn("curve_samples", self.coordinator.data["latest"])
        self.assertTrue(all("curve_samples" not in record for record in self.coordinator.data["history"][20:]))
        self.assertTrue(all("curve_samples" in record for record in self.coordinator.data["history"][:20]))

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

    def test_odometer_retained_value_can_be_used_as_session_baseline_when_stale(self):
        self.coordinator.config = {
            CONF_ODOMETER_ENTITY: "sensor.odometer",
            CONF_ODOMETER_UNIT: "km",
        }
        old = datetime.now(timezone.utc) - timedelta(hours=2)
        self.coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: SimpleNamespace(
                state="10294",
                last_updated=old,
                last_reported=old,
                attributes={"unit_of_measurement": "km"},
            ))
        )

        self.assertIsNone(self.coordinator._read_odometer())
        self.assertEqual(self.coordinator._read_odometer(require_fresh=False), 10294.0)

    def test_stale_odometer_baseline_increase_after_v2c_stop_consolidates_session(self):
        """A retained start mileage must allow a later real increase to finalize."""
        started_at = datetime.now(timezone.utc) - timedelta(minutes=20)
        stale_at = started_at - timedelta(hours=2)
        states = {
            "sensor.odometer": SimpleNamespace(
                state="10294",
                last_updated=stale_at,
                last_reported=stale_at,
                last_changed=stale_at,
                attributes={"unit_of_measurement": "km"},
            ),
            "binary_sensor.v2c_charging": SimpleNamespace(
                state="off",
                last_updated=datetime.now(timezone.utc),
                last_reported=datetime.now(timezone.utc),
                last_changed=datetime.now(timezone.utc),
                attributes={},
            ),
        }
        self.coordinator.config = {
            CONF_ODOMETER_ENTITY: "sensor.odometer",
            CONF_ODOMETER_UNIT: "km",
            "charging_entity": "binary_sensor.v2c_charging",
            "finalization": "odometer",
        }
        self.coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))
        )
        self.coordinator.data = {"status": "idle", "session": None}
        with (
            patch.object(self.coordinator, "_read_soc", return_value=33.6),
            patch.object(self.coordinator, "_read_energy_kwh", return_value=None),
            patch.object(self.coordinator, "_read_session_price", return_value=None),
            patch.object(self.coordinator, "_currency_code", return_value="EUR"),
            patch.object(self.coordinator, "_capture_initial_tariff_prices"),
            patch.object(self.coordinator, "_read_power_kw", return_value=None),
            patch.object(self.coordinator, "_finalize") as finalize,
        ):
            self.coordinator._start_session()
            session = self.coordinator.data["session"]
            self.assertEqual(session["odometer_start_km"], 10294.0)

            session["started_at"] = started_at.isoformat()
            session["ended_at"] = datetime.now(timezone.utc).isoformat()
            session["status"] = "pending_finalization"
            session["soc_max"] = 92.2
            states["sensor.odometer"] = SimpleNamespace(
                state="10298",
                last_updated=datetime.now(timezone.utc),
                last_reported=datetime.now(timezone.utc),
                last_changed=datetime.now(timezone.utc),
                attributes={"unit_of_measurement": "km"},
            )

            self.coordinator._try_finalize_v2c_automation(
                session, datetime.now(timezone.utc)
            )

        self.assertEqual(session["odometer_end_km"], 10298.0)
        self.assertEqual(session["soc_end"], 92.2)
        finalize.assert_called_once_with()

    def test_fixed_price_sensor_accepts_unchanged_valid_value_older_than_ten_minutes(self):
        self.coordinator.config = {
            CONF_PRICE_MODE: PRICE_MODE_SENSOR,
            CONF_PRICE_ENTITY: "sensor.fixed_price",
        }
        old = datetime.now(timezone.utc) - timedelta(hours=2)
        self.coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: SimpleNamespace(
                state="0.2008",
                last_updated=old,
                last_reported=old,
                attributes={"unit_of_measurement": "EUR/kWh"},
            ))
        )

        self.assertAlmostEqual(self.coordinator._read_session_price(), 0.2008)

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

    def test_vampire_drain_reports_zero_when_soc_drop_is_below_resolution(self):
        end = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
            CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80,
        }
        self.coordinator.data = {
            "vampire_drain_samples": [
                {"at": (end - timedelta(hours=6)).isoformat(), "soc_pct": 60.0},
                {"at": (end - timedelta(hours=3)).isoformat(), "soc_pct": 59.9},
                {"at": end.isoformat(), "soc_pct": 59.8},
            ]
        }
        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=end):
            self.coordinator._refresh_vampire_drain()
        result = self.coordinator.data["vampire_drain"]
        self.assertEqual(result["status"], "no_detectable_drain")
        self.assertEqual(result["soc_percent_per_day"], 0.0)
        self.assertEqual(result["energy_kwh_per_day"], 0.0)
        self.assertEqual(result["average_power_w"], 0.0)
        self.assertEqual(result["window_hours"], 6.0)

    def test_vampire_drain_zero_result_does_not_require_battery_capacity(self):
        end = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
        self.coordinator.config = {
            CONF_PARKED_ENTITY: "binary_sensor.parked",
            CONF_PLUGGED_ENTITY: "binary_sensor.plugged",
            CONF_SOC_ENTITY: "sensor.soc",
        }
        self.coordinator.data = {
            "vampire_drain_samples": [
                {"at": (end - timedelta(hours=6)).isoformat(), "soc_pct": 60.0},
                {"at": (end - timedelta(hours=3)).isoformat(), "soc_pct": 60.0},
                {"at": end.isoformat(), "soc_pct": 60.0},
            ]
        }
        with patch("custom_components.ev_charge_tracker.coordinator.dt_util.utcnow", return_value=end):
            self.coordinator._refresh_vampire_drain()
        result = self.coordinator.data["vampire_drain"]
        self.assertEqual(result["status"], "no_detectable_drain")
        self.assertEqual(result["energy_kwh_per_day"], 0.0)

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

    def test_historical_efficiency_migration_leaves_legacy_record_unchanged(self):
        legacy = {
            "session_id": "legacy-1",
            "location_type": "unknown",
            "energy_kwh": 18.0,
            "energy_valid": True,
            "energy_efficiency": {"status": "available", "efficiency_pct": 87.0},
        }
        self.coordinator.config = {CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0}
        self.coordinator.data = {"history": [dict(legacy)], "latest": None}

        changed = self.coordinator._migrate_historical_efficiency_metadata()

        self.assertFalse(changed)
        self.assertEqual(self.coordinator.data["history"][0], legacy)
        self.assertNotIn("historical_efficiency_migration_version", self.coordinator.data)

    def test_historical_efficiency_migration_recalculates_only_verified_domestic_meter(self):
        record = {
            "session_id": "domestic-verified",
            "location_type": "domestic",
            "charging_type": "ac",
            "energy_measurement_point": "domestic_ac_meter",
            "energy_measurement_point_verified": True,
            "energy_input_kwh": 20.0,
            "energy_input_valid": True,
            "energy_input_method": "v2c_cumulative_counter",
            "status": "completed",
            "soc_start": 40.0,
            "soc_end": 60.0,
        }
        self.coordinator.config = {CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0}
        self.coordinator.data = {"history": [record], "latest": None}

        changed = self.coordinator._migrate_historical_efficiency_metadata()

        self.assertTrue(changed)
        result = record["categorized_energy_efficiency"]
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["category"], "domestic_ac")
        self.assertEqual(result["efficiency_pct"], 80.0)
        self.assertEqual(self.coordinator.data["historical_efficiency_migration_version"], 1)

    def test_historical_efficiency_migration_does_not_calculate_unverified_meter(self):
        record = {
            "session_id": "public-unverified",
            "location_type": "public",
            "charging_type": "dc",
            "energy_measurement_point": "public_dc_output",
            "energy_measurement_point_verified": False,
            "energy_input_kwh": 30.0,
            "energy_input_valid": True,
            "measurement_quality": "validated",
            "status": "completed",
            "soc_start": 20.0,
            "soc_end": 50.0,
        }
        self.coordinator.config = {CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0}
        self.coordinator.data = {"history": [record], "latest": None}

        changed = self.coordinator._migrate_historical_efficiency_metadata()

        self.assertFalse(changed)
        self.assertNotIn("categorized_energy_efficiency", record)

    def test_manual_location_correction_preserves_connector_and_rejects_wrong_meter_boundary(self):
        record = {
            "session_id": "public-dc-1",
            "ended_at": "2026-12-20T10:00:00+00:00",
            "location_type": "public",
            "charging_type": "dc",
            "energy_measurement_point": "public_dc_output",
            "energy_measurement_point_verified": True,
            "energy_input_kwh": 30.0,
            "energy_input_valid": True,
            "measurement_quality": "validated",
            "status": "completed",
            "soc_start": 20.0,
            "soc_end": 50.0,
        }
        self.coordinator.config = {CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0}
        self.coordinator.data = {"history": [record], "latest": None}
        self.coordinator.async_set_updated_data = lambda data: None
        self.coordinator._async_save = AsyncMock()

        changed = asyncio.run(
            self.coordinator.async_correct_session_location("public-dc-1", "domestic")
        )

        self.assertTrue(changed)
        self.assertEqual(record["location_type"], "domestic")
        self.assertEqual(record["charging_type"], "dc")
        # The retained public-DC meter boundary is not a verified
        # domestic-DC output measurement. Preserve both facts; do not
        # recategorize efficiency without matching physical evidence.
        self.assertEqual(record["categorized_energy_efficiency"]["category"], "domestic_dc")
        self.assertEqual(
            record["categorized_energy_efficiency"]["status"],
            "unknown_measurement_point",
        )
        self.coordinator._async_save.assert_awaited_once()

    def test_manual_location_correction_repeat_is_idempotent(self):
        record = {
            "session_id": "domestic-1",
            "ended_at": "2026-12-20T10:00:00+00:00",
            "location_type": "domestic",
            "charging_type": "ac",
            "energy_measurement_point": "domestic_ac_meter",
            "energy_measurement_point_verified": True,
            "energy_input_kwh": 20.0,
            "energy_input_valid": True,
            "status": "completed",
            "soc_start": 40.0,
            "soc_end": 60.0,
            "classification_source": "manual",
        }
        self.coordinator.config = {CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0}
        self.coordinator.data = {"history": [record], "latest": None}
        self.coordinator._async_save = AsyncMock()

        changed = asyncio.run(
            self.coordinator.async_correct_session_location("domestic-1", "domestic")
        )

        self.assertTrue(changed)
        self.coordinator._async_save.assert_not_awaited()

    def test_manual_location_correction_refreshes_latest_and_compatibility_efficiency(self):
        record = {
            "session_id": "domestic-latest",
            "ended_at": "2026-12-20T10:00:00+00:00",
            "location_type": "public",
            "charging_type": "ac",
            "energy_measurement_point": "domestic_ac_meter",
            "energy_measurement_point_verified": True,
            "energy_input_kwh": 20.0,
            "energy_input_valid": True,
            "status": "completed",
            "soc_start": 40.0,
            "soc_end": 60.0,
        }
        old_result = {"status": "available", "category": "public_dc", "efficiency_pct": 55.0}
        self.coordinator.config = {CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0}
        self.coordinator.data = {
            "history": [record],
            "latest": dict(record),
            "categorized_energy_efficiency": old_result,
        }
        self.coordinator.async_set_updated_data = lambda data: None
        self.coordinator._async_save = AsyncMock()

        changed = asyncio.run(
            self.coordinator.async_correct_session_location("domestic-latest", "domestic")
        )

        self.assertTrue(changed)
        expected = record["categorized_energy_efficiency"]
        self.assertEqual(self.coordinator.data["latest"]["categorized_energy_efficiency"], expected)
        self.assertEqual(self.coordinator.data["categorized_energy_efficiency"], expected)

    def test_startup_migration_syncs_latest_and_generic_efficiency_snapshots(self):
        history_record = {
            "session_id": "latest-migration",
            "started_at": "2026-12-20T08:00:00+00:00",
            "location_type": "domestic",
            "charging_type": "ac",
            "energy_measurement_point": "domestic_ac_meter",
            "energy_measurement_point_verified": True,
            "energy_input_kwh": 20.0,
            "energy_input_valid": True,
            "energy_input_method": "v2c_cumulative_counter",
            "status": "completed",
            "soc_start": 40.0,
            "soc_end": 60.0,
        }
        latest_record = dict(history_record)
        latest_record.pop("categorized_energy_efficiency", None)
        stale_result = {"status": "available", "category": "public_dc", "efficiency_pct": 55.0}
        self.coordinator.config = {CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0}
        self.coordinator.data = {
            "history": [history_record],
            "latest": latest_record,
            "categorized_energy_efficiency": stale_result,
        }

        changed = self.coordinator._migrate_historical_efficiency_metadata()

        self.assertTrue(changed)
        expected = history_record["categorized_energy_efficiency"]
        self.assertEqual(latest_record["categorized_energy_efficiency"], expected)
        self.assertEqual(self.coordinator.data["categorized_energy_efficiency"], expected)

if __name__ == "__main__":
    unittest.main()



def test_curve_compaction_keeps_entire_long_session_and_actual_pause():
    from custom_components.ev_charge_tracker.coordinator import _compact_curve
    start = datetime(2026, 12, 30, tzinfo=timezone.utc)
    samples = []
    originals = []
    for i in range(4200):
        point = {"at": (start + timedelta(seconds=i * 10)).isoformat(),
                 "soc_pct": 25 + i / 100, "energy_kwh": i / 100,
                 "power_kw": 0 if i == 150 else 4.5}
        originals.append(point)
        samples.append(point)
        samples = _compact_curve(samples)
    assert len(samples) <= 1500
    assert samples[0] == originals[0]
    assert samples[-1] == originals[-1]
    assert originals[150] in samples
    assert all(point in originals for point in samples)
    assert samples == sorted(samples, key=lambda point: point["at"])
