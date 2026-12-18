"""Additional regression tests for sensor value handling."""

import unittest
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from custom_components.ev_charge_tracker.sensor import EVChargeCostSensor, EVChargeSocEndSensor, EVChargeSocIncreaseSensor, EVChargeSocRateSensor, EVChargeRangeRateSensor, EVChargeVampireDrainSensor, EVChargeDcEnergySensor, EVChargeEnergyLossSensor, EVChargeEfficiencySensor, _frontend_curve_record, _telemetry_rate_per_hour

from custom_components.ev_charge_tracker.coordinator import (
    _energy_delta,
    _normalize_energy,
    _normalize_odometer,
    _number,
)


class SensorValueTests(unittest.TestCase):
    def test_soc_increase_sensor_uses_percent_unit(self):
        sensor = object.__new__(EVChargeSocIncreaseSensor)
        self.assertEqual(sensor.native_unit_of_measurement, "%")

    def test_soc_end_sensor_is_empty_during_active_session(self):
        sensor = object.__new__(EVChargeSocEndSensor)
        sensor.coordinator = SimpleNamespace(data={
            "session": {"status": "charging", "soc_start": 65.2, "soc_last": 65.7, "soc_end": None},
            "latest": None,
        })
        self.assertIsNone(sensor.native_value)

    def test_soc_end_sensor_is_empty_during_paused_session(self):
        sensor = object.__new__(EVChargeSocEndSensor)
        sensor.coordinator = SimpleNamespace(data={
            "session": {"status": "paused", "soc_start": 65.2, "soc_last": 65.7, "soc_end": None},
            "latest": None,
        })
        self.assertIsNone(sensor.native_value)

    def test_soc_end_sensor_uses_only_consolidated_completed_record(self):
        sensor = object.__new__(EVChargeSocEndSensor)
        sensor.coordinator = SimpleNamespace(data={
            "session": None,
            "latest": {"status": "completed", "soc_start": 65.2, "soc_end": 66.1},
        })
        self.assertEqual(sensor.native_value, 66.1)

    def test_soc_end_sensor_ignores_non_completed_latest_record(self):
        sensor = object.__new__(EVChargeSocEndSensor)
        sensor.coordinator = SimpleNamespace(data={
            "session": None,
            "latest": {"status": "paused", "soc_start": 65.2, "soc_end": 65.7},
        })
        self.assertIsNone(sensor.native_value)

    def test_live_soc_increase_uses_latest_soc_during_charging(self):
        sensor = object.__new__(EVChargeSocIncreaseSensor)
        sensor.coordinator = SimpleNamespace(data={
            "session": {"status": "charging", "soc_start": 65.2, "soc_last": 65.7, "soc_end": None},
            "latest": None,
        })
        self.assertEqual(sensor.native_value, 0.5)

    def test_completed_soc_increase_uses_final_soc(self):
        sensor = object.__new__(EVChargeSocIncreaseSensor)
        sensor.coordinator = SimpleNamespace(data={
            "session": None,
            "latest": {"status": "completed", "soc_start": 65.2, "soc_end": 66.1},
        })
        self.assertEqual(sensor.native_value, 0.9)

    def test_number_rejects_unavailable_and_non_finite_values(self):
        for value in (None, "", "unknown", "unavailable", "none", "nan", "inf", "-inf"):
            with self.subTest(value=value):
                self.assertIsNone(_number(value))

    def test_number_accepts_zero_and_decimal_values(self):
        self.assertEqual(_number("0"), 0.0)
        self.assertEqual(_number("18.75"), 18.75)

    def test_energy_counter_reset_never_produces_negative_delta(self):
        self.assertIsNone(_energy_delta(18.2, 0.0))
        self.assertIsNone(_energy_delta(18.2, 3.0))

    def test_energy_counter_unchanged_is_valid_zero_delta(self):
        self.assertEqual(_energy_delta(18.2, 18.2), 0.0)

    def test_wh_conversion_keeps_precision(self):
        self.assertAlmostEqual(_normalize_energy("12345.6", "Wh"), 12.3456)

    def test_odometer_prefers_explicit_kilometer_sensor_unit(self):
        self.assertEqual(_normalize_odometer(100, "km", "mi"), 100)

    def test_odometer_converts_explicit_mile_sensor_unit(self):
        self.assertAlmostEqual(_normalize_odometer(100, "mi", "km"), 160.9344)

    def test_odometer_uses_configured_unit_when_sensor_unit_is_missing(self):
        self.assertAlmostEqual(_normalize_odometer(100, "", "mi"), 160.9344)

    def test_odometer_rejects_negative_and_missing_values(self):
        self.assertIsNone(_normalize_odometer(-1, "km"))
        self.assertIsNone(_normalize_odometer(None, "km"))

    def test_live_cost_sensor_exposes_known_cost_during_charging(self):
        sensor = object.__new__(EVChargeCostSensor)
        sensor.coordinator = SimpleNamespace(
            data={"session": {
                "status": "charging", "energy_kwh": 10.0, "energy_valid": True,
                "price_per_kwh": 0.2, "cost_complete": True,
                "priced_energy_kwh": 10.0, "tariff_breakdown": {},
            }, "latest": None},
            config={"currency": "EUR"},
        )
        self.assertEqual(sensor.native_value, 2.0)
        self.assertEqual(sensor.extra_state_attributes["cost_status"], "in_progress")

    def test_live_partial_cost_is_not_reported_as_complete_total(self):
        sensor = object.__new__(EVChargeCostSensor)
        sensor.coordinator = SimpleNamespace(
            data={"session": {
                "status": "charging", "energy_kwh": 10.0, "energy_valid": True,
                "cost_complete": False, "priced_energy_kwh": 5.0,
                "unpriced_energy_kwh": 5.0,
                "tariff_breakdown": {"Known": {"energy_kwh": 5.0, "cost": 0.5}},
            }, "latest": None},
            config={"currency": "EUR"},
        )
        self.assertIsNone(sensor.native_value)
        self.assertEqual(sensor.extra_state_attributes["known_cost"], 0.5)
        self.assertEqual(sensor.extra_state_attributes["cost_status"], "partial")


    def test_history_sensor_exposes_evse_energy_source_diagnostics(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.sensor import EVChargeHistorySensor

        state = SimpleNamespace(
            state="unavailable",
            attributes={"unit_of_measurement": "kWh"},
            last_updated=datetime.now(timezone.utc),
        )
        sensor = object.__new__(EVChargeHistorySensor)
        sensor.coordinator = SimpleNamespace(
            config={"energy_entity": "sensor.evse_energy"},
            hass=SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: state)),
        )
        diagnostic = sensor._energy_source_diagnostic()
        self.assertEqual(diagnostic["energy_source_entity"], "sensor.evse_energy")
        self.assertEqual(diagnostic["energy_source_status"], "unavailable_state")
        self.assertEqual(diagnostic["energy_source_unit"], "kWh")



    def test_history_sensor_marks_valid_fresh_evse_energy_source(self):
        from datetime import datetime, timezone
        from custom_components.ev_charge_tracker.sensor import EVChargeHistorySensor

        state = SimpleNamespace(
            state="12500",
            attributes={"unit_of_measurement": "Wh"},
            last_updated=datetime.now(timezone.utc),
        )
        sensor = object.__new__(EVChargeHistorySensor)
        sensor.coordinator = SimpleNamespace(
            config={"energy_entity": "sensor.evse_energy"},
            hass=SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: state)),
        )
        diagnostic = sensor._energy_source_diagnostic()
        self.assertEqual(diagnostic["energy_source_status"], "valid")
        self.assertEqual(diagnostic["energy_source_unit"], "Wh")
        self.assertLessEqual(diagnostic["energy_source_age_seconds"], 1)

    def test_history_sensor_reports_missing_evse_entity(self):
        from custom_components.ev_charge_tracker.sensor import EVChargeHistorySensor

        sensor = object.__new__(EVChargeHistorySensor)
        sensor.coordinator = SimpleNamespace(
            config={"energy_entity": "sensor.evse_energy"},
            hass=SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: None)),
        )
        self.assertEqual(sensor._energy_source_diagnostic()["energy_source_status"], "missing_entity")



    def test_estimated_range_projects_remaining_range_to_full_soc(self):
        from custom_components.ev_charge_tracker.sensor import EVChargeEstimatedRangeSensor
        states = {
            "sensor.soc": SimpleNamespace(state="50", attributes={"unit_of_measurement": "%"}),
            "sensor.range": SimpleNamespace(state="200", attributes={"unit_of_measurement": "km"}),
        }
        sensor = object.__new__(EVChargeEstimatedRangeSensor)
        sensor.coordinator = SimpleNamespace(
            config={"soc_entity": "sensor.soc", "range_entity": "sensor.range"},
            hass=SimpleNamespace(states=SimpleNamespace(get=states.get)),
        )
        sensor._range_config_key = "range_entity"
        self.assertEqual(sensor.native_value, 400)

    def test_estimated_range_converts_miles_to_kilometers(self):
        from custom_components.ev_charge_tracker.sensor import EVChargeEstimatedRangeSensor
        states = {
            "sensor.soc": SimpleNamespace(state="50", attributes={"unit_of_measurement": "%"}),
            "sensor.range": SimpleNamespace(state="100", attributes={"unit_of_measurement": "mi"}),
        }
        sensor = object.__new__(EVChargeEstimatedRangeSensor)
        sensor.coordinator = SimpleNamespace(
            config={"soc_entity": "sensor.soc", "range_entity": "sensor.range"},
            hass=SimpleNamespace(states=SimpleNamespace(get=states.get)),
        )
        sensor._range_config_key = "range_entity"
        self.assertEqual(sensor.native_value, 322)

    def test_estimated_range_rejects_invalid_soc_or_range(self):
        from custom_components.ev_charge_tracker.sensor import EVChargeEstimatedRangeSensor
        for soc, remaining in (("0", "200"), ("unknown", "200"), ("101", "200"), ("50", "0"), ("nan", "200"), ("50", "inf")):
            states = {
                "sensor.soc": SimpleNamespace(state=soc, attributes={"unit_of_measurement": "%"}),
                "sensor.range": SimpleNamespace(state=remaining, attributes={"unit_of_measurement": "km"}),
            }
            sensor = object.__new__(EVChargeEstimatedRangeSensor)
            sensor.coordinator = SimpleNamespace(
                config={"soc_entity": "sensor.soc", "range_entity": "sensor.range"},
                hass=SimpleNamespace(states=SimpleNamespace(get=states.get)),
            )
            sensor._range_config_key = "range_entity"
            with self.subTest(soc=soc, remaining=remaining):
                self.assertIsNone(sensor.native_value)

    def test_estimated_range_returns_none_when_source_entity_is_missing(self):
        from custom_components.ev_charge_tracker.sensor import EVChargeEstimatedRangeSensor
        sensor = object.__new__(EVChargeEstimatedRangeSensor)
        sensor.coordinator = SimpleNamespace(
            config={"soc_entity": "sensor.soc", "range_entity": "sensor.range"},
            hass=SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: None)),
        )
        sensor._range_config_key = "range_entity"
        self.assertIsNone(sensor.native_value)

    def test_estimated_range_exposes_long_term_statistics_metadata(self):
        from custom_components.ev_charge_tracker.sensor import EVChargeEstimatedRangeSensor
        sensor = object.__new__(EVChargeEstimatedRangeSensor)
        self.assertEqual(sensor.device_class, "distance")
        self.assertEqual(sensor.state_class, "measurement")
        self.assertEqual(sensor.native_unit_of_measurement, "km")


    def test_estimated_range_requires_soc_percentage_unit(self):
        from custom_components.ev_charge_tracker.sensor import EVChargeEstimatedRangeSensor
        states = {
            "sensor.soc": SimpleNamespace(state="50", attributes={"unit_of_measurement": "kWh"}),
            "sensor.range": SimpleNamespace(state="200", attributes={"unit_of_measurement": "km"}),
        }
        sensor = object.__new__(EVChargeEstimatedRangeSensor)
        sensor.coordinator = SimpleNamespace(
            config={"soc_entity": "sensor.soc", "range_entity": "sensor.range"},
            hass=SimpleNamespace(states=SimpleNamespace(get=states.get)),
        )
        sensor._range_config_key = "range_entity"
        self.assertIsNone(sensor.native_value)


    def test_soc_rate_uses_a_fresh_five_minute_regression_window(self):
        now = datetime.now(timezone.utc)
        samples = [
            {"at": (now - timedelta(minutes=10 - index * 5)).isoformat(), "soc_pct": 40 + index * 2}
            for index in range(3)
        ]
        with patch("custom_components.ev_charge_tracker.sensor.dt_util.utcnow", return_value=now):
            self.assertAlmostEqual(_telemetry_rate_per_hour(samples, "soc_pct", 100), 24.0, places=1)

    def test_range_rate_uses_source_observation_timestamp(self):
        now = datetime.now(timezone.utc)
        samples = [
            {"at": now.isoformat(), "range_at": (now - timedelta(minutes=10 - index * 5)).isoformat(), "range_km": 180 + index * 5}
            for index in range(3)
        ]
        with patch("custom_components.ev_charge_tracker.sensor.dt_util.utcnow", return_value=now):
            self.assertAlmostEqual(_telemetry_rate_per_hour(samples, "range_km", 500), 60.0, places=1)

    def test_soc_rate_deduplicates_repeated_poll_samples_at_same_source_timestamp(self):
        now = datetime.now(timezone.utc)
        first_at = (now - timedelta(minutes=10)).isoformat()
        samples = [
            {"at": (now - timedelta(minutes=9 - index)).isoformat(), "soc_at": first_at, "soc_pct": 40}
            for index in range(8)
        ] + [
            {"at": now.isoformat(), "soc_at": (now - timedelta(minutes=5)).isoformat(), "soc_pct": 45},
            {"at": now.isoformat(), "soc_at": now.isoformat(), "soc_pct": 50},
        ]
        with patch("custom_components.ev_charge_tracker.sensor.dt_util.utcnow", return_value=now):
            self.assertAlmostEqual(_telemetry_rate_per_hour(samples, "soc_pct", 100), 60.0, places=1)

    def test_range_rate_deduplicates_repeated_source_timestamps(self):
        now = datetime.now(timezone.utc)
        first_at = (now - timedelta(minutes=10)).isoformat()
        samples = [
            {"at": now.isoformat(), "range_at": first_at, "range_km": 180}
            for _ in range(8)
        ] + [
            {"at": now.isoformat(), "range_at": (now - timedelta(minutes=5)).isoformat(), "range_km": 185},
            {"at": now.isoformat(), "range_at": now.isoformat(), "range_km": 190},
        ]
        with patch("custom_components.ev_charge_tracker.sensor.dt_util.utcnow", return_value=now):
            self.assertAlmostEqual(_telemetry_rate_per_hour(samples, "range_km", 500), 60.0, places=1)

    def test_telemetry_rate_requires_enough_span_and_fresh_samples(self):
        now = datetime.now(timezone.utc)
        short = [
            {"at": (now - timedelta(minutes=2 - index)).isoformat(), "soc_pct": 40 + index}
            for index in range(3)
        ]
        stale = [
            {"at": (now - timedelta(minutes=40 - index * 5)).isoformat(), "soc_pct": 40 + index * 2}
            for index in range(3)
        ]
        with patch("custom_components.ev_charge_tracker.sensor.dt_util.utcnow", return_value=now):
            self.assertIsNone(_telemetry_rate_per_hour(short, "soc_pct", 100))
            self.assertIsNone(_telemetry_rate_per_hour(stale, "soc_pct", 100))

    def test_telemetry_rate_rejects_negative_and_implausible_slopes(self):
        now = datetime.now(timezone.utc)
        falling = [
            {"at": (now - timedelta(minutes=10 - index * 5)).isoformat(), "soc_pct": 50 - index * 2}
            for index in range(3)
        ]
        excessive = [
            {"at": (now - timedelta(minutes=10 - index * 5)).isoformat(), "soc_pct": 10 + index * 20}
            for index in range(3)
        ]
        with patch("custom_components.ev_charge_tracker.sensor.dt_util.utcnow", return_value=now):
            self.assertIsNone(_telemetry_rate_per_hour(falling, "soc_pct", 100))
            self.assertIsNone(_telemetry_rate_per_hour(excessive, "soc_pct", 100))

    def test_live_rate_sensors_are_hidden_when_not_charging(self):
        for sensor_class in (EVChargeSocRateSensor, EVChargeRangeRateSensor):
            sensor = object.__new__(sensor_class)
            sensor.coordinator = SimpleNamespace(data={
                "status": "paused",
                "session": {"curve_samples": [
                    {"at": "2026-12-18T10:00:00+00:00", "soc_pct": 40},
                    {"at": "2026-12-18T10:05:00+00:00", "soc_pct": 41},
                    {"at": "2026-12-18T10:10:00+00:00", "soc_pct": 42},
                ]},
            })
            self.assertIsNone(sensor.native_value)

    def test_frontend_curve_payload_is_downsampled_without_losing_endpoints(self):
        samples = [{"at": f"2026-12-18T12:{index // 60:02d}:{index % 60:02d}+00:00", "soc_pct": index / 10} for index in range(1000)]
        payload = _frontend_curve_record({"status": "completed", "curve_samples": samples})

        self.assertEqual(len(payload["curve_samples"]), 300)
        self.assertEqual(payload["curve_samples"][0], samples[0])
        self.assertEqual(payload["curve_samples"][-1], samples[-1])
        self.assertEqual(len(samples), 1000, "downsampling must not mutate persisted coordinator data")

    def test_frontend_curve_payload_can_omit_previous_latest_curve_during_live_session(self):
        payload = _frontend_curve_record({
            "status": "completed",
            "curve_samples": [{"at": "2026-12-18T12:00:00+00:00"}],
        }, include_curve=False)

        self.assertNotIn("curve_samples", payload)

    def test_vampire_drain_sensor_only_exposes_validated_estimate(self):
        sensor = object.__new__(EVChargeVampireDrainSensor)
        sensor.coordinator = SimpleNamespace(data={"vampire_drain": {
            "status": "available", "energy_kwh_per_day": 1.25,
            "soc_percent_per_day": 1.5, "average_power_w": 52.1,
        }})
        self.assertEqual(sensor.native_value, 1.25)
        self.coordinator = sensor.coordinator
        self.assertEqual(sensor.extra_state_attributes["status"], "available")
        self.assertIn("no es una lectura directa del BMS", sensor.extra_state_attributes["description"])

    def test_ac_dc_efficiency_sensors_expose_only_validated_values(self):
        data = {
            "status": "available", "ac_energy_kwh": 20.0, "dc_energy_kwh": 16.0,
            "losses_kwh": 4.0, "efficiency_pct": 80.0, "estimated": True,
            "method": "soc_capacity_estimate",
        }
        coordinator = SimpleNamespace(data={"energy_efficiency": data})
        for sensor_class, expected in (
            (EVChargeDcEnergySensor, 16.0),
            (EVChargeEnergyLossSensor, 4.0),
            (EVChargeEfficiencySensor, 80.0),
        ):
            sensor = object.__new__(sensor_class)
            sensor.coordinator = coordinator
            self.assertEqual(sensor.native_value, expected)
            self.assertTrue(sensor.extra_state_attributes["estimated"])

    def test_ac_dc_efficiency_sensors_withhold_inconsistent_values(self):
        coordinator = SimpleNamespace(data={"energy_efficiency": {
            "status": "inconsistent_energy", "dc_energy_kwh": 21.0,
            "losses_kwh": None, "efficiency_pct": None,
        }})
        for sensor_class in (EVChargeDcEnergySensor, EVChargeEnergyLossSensor, EVChargeEfficiencySensor):
            sensor = object.__new__(sensor_class)
            sensor.coordinator = coordinator
            self.assertIsNone(sensor.native_value)

    def test_vampire_drain_sensor_withholds_collecting_estimate(self):
        sensor = object.__new__(EVChargeVampireDrainSensor)
        sensor.coordinator = SimpleNamespace(data={"vampire_drain": {
            "status": "collecting", "energy_kwh_per_day": None,
        }})
        self.assertIsNone(sensor.native_value)


if __name__ == "__main__":
    unittest.main()
