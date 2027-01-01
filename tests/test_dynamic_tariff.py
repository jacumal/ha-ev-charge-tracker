"""Tests for timestamped dynamic tariff prices."""

import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from custom_components.ev_charge_tracker.power import allocate_energy_by_dynamic_price


class DynamicTariffPriceTests(unittest.TestCase):
    def setUp(self):
        self.zone = ZoneInfo("Europe/Madrid")
        self.periods = [
            {
                "name": "Valle", "start": "00:00", "end": "08:00",
                "price": 0.15, "price_entity": "sensor.price_valle",
            },
            {
                "name": "Punta", "start": "08:00", "end": "24:00",
                "price": 0.30, "price_entity": "sensor.price_punta",
            },
        ]
        self.start = datetime(2026, 11, 19, 7, 0, tzinfo=self.zone)
        self.end = datetime(2026, 11, 19, 9, 0, tzinfo=self.zone)

    def test_price_change_inside_period_is_applied_at_its_timestamp(self):
        samples = [
            {"at": self.start.isoformat(), "period": "Valle", "price": 0.10},
            {
                "at": datetime(2026, 11, 19, 7, 30, tzinfo=self.zone).isoformat(),
                "period": "Valle", "price": 0.20,
            },
            {"at": self.start.isoformat(), "period": "Punta", "price": 0.30},
        ]
        result = allocate_energy_by_dynamic_price(
            self.start, self.end, 4.0, self.periods, [], samples
        )
        by_period = {item["period"]: item for item in result["breakdown"]}
        self.assertAlmostEqual(by_period["Valle"]["energy_kwh"], 2.0)
        self.assertAlmostEqual(by_period["Valle"]["cost"], 0.30)
        self.assertEqual(len(by_period["Valle"]["price_segments"]), 2)
        self.assertAlmostEqual(by_period["Punta"]["energy_kwh"], 2.0)
        self.assertAlmostEqual(by_period["Punta"]["cost"], 0.60)
        self.assertAlmostEqual(result["cost"], 0.90)
        self.assertAlmostEqual(result["priced_energy_kwh"], 4.0)
        self.assertAlmostEqual(result["unpriced_energy_kwh"], 0.0)
        self.assertEqual(result["method"], "time_fallback")

    def test_unavailable_price_keeps_last_valid_price_until_next_valid_change(self):
        samples = [
            {"at": self.start.isoformat(), "period": "Valle", "price": 0.10},
            {
                "at": datetime(2026, 11, 19, 7, 30, tzinfo=self.zone).isoformat(),
                "period": "Valle", "price": None,
            },
            {"at": self.start.isoformat(), "period": "Punta", "price": 0.30},
        ]
        result = allocate_energy_by_dynamic_price(
            self.start, self.end, 4.0, self.periods, [], samples
        )
        by_period = {item["period"]: item for item in result["breakdown"]}
        self.assertAlmostEqual(by_period["Valle"]["priced_energy_kwh"], 2.0)
        self.assertAlmostEqual(by_period["Valle"]["unpriced_energy_kwh"], 0.0)
        self.assertAlmostEqual(by_period["Valle"]["cost"], 0.20)
        self.assertAlmostEqual(result["priced_energy_kwh"], 4.0)
        self.assertAlmostEqual(result["unpriced_energy_kwh"], 0.0)
        self.assertAlmostEqual(result["cost"], 0.80)

    def test_missing_initial_dynamic_price_leaves_energy_unpriced(self):
        samples = [
            {"at": self.start.isoformat(), "period": "Punta", "price": 0.30},
        ]
        result = allocate_energy_by_dynamic_price(
            self.start, self.end, 4.0, self.periods, [], samples
        )
        by_period = {item["period"]: item for item in result["breakdown"]}
        self.assertAlmostEqual(by_period["Valle"]["unpriced_energy_kwh"], 2.0)
        self.assertAlmostEqual(by_period["Punta"]["priced_energy_kwh"], 2.0)

    def test_state_change_event_records_new_price_and_changes_session_cost(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
        from custom_components.ev_charge_tracker import coordinator as coordinator_module

        changed_at = datetime(2026, 11, 19, 7, 30, tzinfo=self.zone)
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.config = {
            "currency": "EUR",
            "tariff_periods": [{
                "name": "Valle", "start": "00:00", "end": "08:00",
                "price": 0.10, "price_entity": "sensor.price_valle",
            }],
        }
        coordinator.data = {"session": {"price_samples": [
            {"at": self.start.isoformat(), "period": "Valle", "price": 0.10},
        ]}}
        coordinator.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id:
            SimpleNamespace(state="0.20", attributes={"unit_of_measurement": "€/kWh"})
        ))
        coordinator._clear_source_diagnostic = Mock()
        coordinator._handle_public_state_change = Mock(return_value=False)
        coordinator._charging_entity_ids = Mock(return_value=set())
        coordinator._capture_measurements = Mock()
        coordinator._capture_curve_sample = Mock()
        coordinator._try_finalize = Mock()
        coordinator._refresh_energy_efficiency = Mock()
        coordinator._refresh_source_diagnostic = Mock()
        coordinator.async_set_updated_data = Mock()
        coordinator._schedule_save = Mock()
        event = SimpleNamespace(data={
            "entity_id": "sensor.price_valle",
            "old_state": SimpleNamespace(state="0.10"),
            "new_state": SimpleNamespace(state="0.20"),
        })

        with patch.object(coordinator_module.dt_util, "utcnow", return_value=changed_at):
            coordinator._handle_state_change(event)

        samples = coordinator.data["session"]["price_samples"]
        self.assertEqual(samples[-1]["price"], 0.20)
        self.assertEqual(samples[-1]["at"], changed_at.isoformat())
        result = allocate_energy_by_dynamic_price(
            self.start,
            datetime(2026, 11, 19, 8, 0, tzinfo=self.zone),
            2.0,
            coordinator.config["tariff_periods"],
            [],
            samples,
        )
        self.assertAlmostEqual(result["cost"], 0.30)
        self.assertAlmostEqual(result["priced_energy_kwh"], 2.0)

    def test_manual_period_price_still_works_without_sensor(self):
        periods = [
            {"name": "Único", "start": "00:00", "end": "24:00", "price": 0.12}
        ]
        result = allocate_energy_by_dynamic_price(
            self.start, self.end, 5.0, periods, [], []
        )
        self.assertAlmostEqual(result["cost"], 0.60)
        self.assertAlmostEqual(result["priced_energy_kwh"], 5.0)
        self.assertAlmostEqual(result["unpriced_energy_kwh"], 0.0)

    def test_power_profile_is_still_used_with_dynamic_prices(self):
        power = [
            {"at": (self.start+timedelta(minutes=minutes)).isoformat(), "power_kw": 2.0}
            for minutes in range(0,121,5)
        ]
        prices = [
            {"at": self.start.isoformat(), "period": "Valle", "price": 0.10},
            {"at": self.start.isoformat(), "period": "Punta", "price": 0.20},
        ]
        result = allocate_energy_by_dynamic_price(
            self.start, self.end, 4.0, self.periods, power, prices
        )
        self.assertEqual(result["method"], "power")
        self.assertAlmostEqual(result["cost"], 0.60)



class PriceSensorFreshnessTests(unittest.TestCase):
    def setUp(self):
        from datetime import timedelta, timezone
        from types import SimpleNamespace
        from unittest.mock import patch
        from custom_components.ev_charge_tracker import coordinator as coordinator_module
        from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
        from custom_components.ev_charge_tracker.const import CONF_CURRENCY, CONF_PRICE_ENTITY, CONF_PRICE_MODE, PRICE_MODE_SENSOR

        self.now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
        self.timedelta = timedelta
        self.SimpleNamespace = SimpleNamespace
        self.patch = patch
        self.coordinator_module = coordinator_module
        self.EVChargeCoordinator = EVChargeCoordinator
        self.CONF_CURRENCY = CONF_CURRENCY
        self.CONF_PRICE_ENTITY = CONF_PRICE_ENTITY
        self.CONF_PRICE_MODE = CONF_PRICE_MODE
        self.PRICE_MODE_SENSOR = PRICE_MODE_SENSOR

    def _coordinator(self, state, config=None):
        coordinator = object.__new__(self.EVChargeCoordinator)
        coordinator.config = {self.CONF_CURRENCY: "EUR", **(config or {})}
        coordinator.hass = self.SimpleNamespace(
            states=self.SimpleNamespace(get=lambda entity_id: state)
        )
        return coordinator

    def _state(self, age_seconds):
        return self.SimpleNamespace(
            state="0.22",
            attributes={"unit_of_measurement": "€/kWh"},
            last_reported=self.now - self.timedelta(seconds=age_seconds),
            last_updated=self.now - self.timedelta(seconds=age_seconds),
        )

    def test_dynamic_tariff_price_accepts_stable_retained_sensor_value(self):
        coordinator = self._coordinator(self._state(7200))
        with self.patch.object(self.coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.assertEqual(coordinator._read_tariff_price("sensor.price"), 0.22)

    def test_dynamic_tariff_price_accepts_recent_sensor_report(self):
        coordinator = self._coordinator(self._state(30))
        with self.patch.object(self.coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.assertEqual(coordinator._read_tariff_price("sensor.price"), 0.22)

    def test_initial_tariff_price_snapshot_accepts_stable_retained_value(self):
        coordinator = self._coordinator(
            self._state(601),
            {"tariff_periods": [{"name": "Único", "price_entity": "sensor.price"}]},
        )
        session = {}
        with self.patch.object(self.coordinator_module.dt_util, "utcnow", return_value=self.now):
            coordinator._capture_initial_tariff_prices(session, self.now.isoformat())
        self.assertEqual(session["price_samples"][0]["price"], 0.22)

    def test_unavailable_price_event_keeps_existing_last_valid_sample(self):
        coordinator = self._coordinator(self._state(7200), {
            "tariff_periods": [{"name": "Único", "price_entity": "sensor.price"}],
        })
        coordinator.data = {"session": {"price_samples": [
            {"at": self.now.isoformat(), "period": "Único", "price": 0.22},
        ]}}
        unavailable = self.SimpleNamespace(
            state="unavailable", attributes={"unit_of_measurement": "€/kWh"}
        )
        coordinator.hass = self.SimpleNamespace(
            states=self.SimpleNamespace(get=lambda entity_id: unavailable)
        )

        coordinator._append_tariff_price_sample("sensor.price")

        self.assertEqual(len(coordinator.data["session"]["price_samples"]), 1)
        self.assertEqual(coordinator.data["session"]["price_samples"][0]["price"], 0.22)

    def test_valid_price_change_is_recorded_even_when_previous_state_is_old(self):
        coordinator = self._coordinator(self._state(7200), {
            "tariff_periods": [{"name": "Único", "price_entity": "sensor.price"}],
        })
        coordinator.data = {"session": {"price_samples": [
            {"at": self.now.isoformat(), "period": "Único", "price": 0.22},
        ]}}
        with self.patch.object(self.coordinator_module.dt_util, "utcnow", return_value=self.now):
            coordinator._append_tariff_price_sample("sensor.price")

        samples = coordinator.data["session"]["price_samples"]
        self.assertEqual(len(samples), 2)
        self.assertEqual(samples[-1]["price"], 0.22)

    def test_fixed_sensor_price_accepts_stable_retained_value_at_session_start(self):
        coordinator = self._coordinator(
            self._state(7200),
            {self.CONF_PRICE_MODE: self.PRICE_MODE_SENSOR, self.CONF_PRICE_ENTITY: "sensor.price"},
        )
        with self.patch.object(self.coordinator_module.dt_util, "utcnow", return_value=self.now):
            self.assertEqual(coordinator._read_session_price(), 0.22)

if __name__ == "__main__":
    unittest.main()


def test_delayed_meter_delta_excludes_known_pause_across_tariff_boundary():
    zone=ZoneInfo("Europe/Madrid")
    a=datetime(2027,1,1,7,0,tzinfo=zone); b=a+timedelta(hours=2)
    periods=[{"name":"Valle","start":"00:00","end":"08:00","price":.1},
             {"name":"Punta","start":"08:00","end":"24:00","price":.4}]
    pause=[(a+timedelta(hours=1),b)]
    result=allocate_energy_by_dynamic_price(a,b,4,periods,[],[],inactive_intervals=pause)
    assert result["method"]=="time_fallback"
    assert result["excluded_inactive_seconds"]==3600
    assert result["energy_kwh"]==4 and result["priced_energy_kwh"]==4
    assert result["cost"]==.4
    assert all(row["period"]!="Punta" for row in result["breakdown"])
    paused=allocate_energy_by_dynamic_price(a,b,4,periods,[],[],inactive_intervals=[(a,b)])
    assert paused["method"]=="unattributed_pause"
    assert paused["unpriced_energy_kwh"]==4 and paused["priced_energy_kwh"]==0


def test_sparse_power_reports_do_not_create_false_measured_tariff_curve():
    zone=ZoneInfo("Europe/Madrid")
    a=datetime(2027,1,1,7,tzinfo=zone); b=a+timedelta(hours=2)
    periods=[{"name":"All","start":"00:00","end":"24:00","price":.2}]
    result=allocate_energy_by_dynamic_price(a,b,4,periods,
        [{"at":a.isoformat(),"power_kw":1},{"at":b.isoformat(),"power_kw":8}],[])
    assert result["method"]=="time_fallback"
    assert result["cost"]==.8
