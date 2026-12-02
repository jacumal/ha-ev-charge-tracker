"""Configured source diagnostics regression tests."""

import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from custom_components.ev_charge_tracker.const import (
    CONF_ENERGY_ENTITY,
    CONF_ODOMETER_ENTITY,
    CONF_POWER_ENTITY,
    CONF_SOC_ENTITY,
)
from custom_components.ev_charge_tracker.sensor import EVChargeHistorySensor
from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator


class ConfiguredSourceDiagnosticsTests(unittest.TestCase):
    def test_reports_missing_unavailable_stale_and_valid_sources(self):
        now = datetime.now(timezone.utc)
        states = {
            "sensor.energy": SimpleNamespace(
                state="unavailable",
                last_updated=now,
                attributes={"unit_of_measurement": "kWh"},
            ),
            "sensor.power": SimpleNamespace(
                state="0",
                last_updated=now,
                attributes={"unit_of_measurement": "kW"},
            ),
            "sensor.soc": SimpleNamespace(
                state="90",
                last_updated=now - timedelta(minutes=20),
                attributes={"unit_of_measurement": "%"},
            ),
            "sensor.odometer": SimpleNamespace(
                state="9500",
                last_updated=now - timedelta(days=10),
                attributes={"unit_of_measurement": "km"},
            ),
        }
        sensor = object.__new__(EVChargeHistorySensor)
        sensor.coordinator = SimpleNamespace(
            config={
                CONF_ENERGY_ENTITY: "sensor.energy",
                CONF_POWER_ENTITY: "sensor.power",
                CONF_SOC_ENTITY: "sensor.soc",
                CONF_ODOMETER_ENTITY: "sensor.odometer",
            },
            hass=SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: states.get(entity_id))),
        )

        result = sensor._configured_source_diagnostics()

        self.assertEqual(result["sensor.energy"]["status"], "unavailable_state")
        self.assertEqual(result["sensor.power"]["status"], "valid")
        self.assertEqual(result["sensor.soc"]["status"], "stale")
        # Odometer is event-driven and must not be labelled unavailable/stale
        # solely because the parked vehicle has not changed its mileage.
        self.assertEqual(result["sensor.odometer"]["status"], "valid")

    def test_prunes_diagnostics_for_entities_removed_from_the_profile(self):
        coordinator = object.__new__(EVChargeCoordinator)
        coordinator.data = {
            "diagnostic": "Aviso antiguo",
            "diagnostic_before_source": "Telemetría recuperada",
            "source_diagnostics": {
                "sensor.removed": "Lectura no disponible: sensor.removed",
                "sensor.current": "Lectura no disponible: sensor.current",
            },
        }
        coordinator._configured_source_entities = {"sensor.current"}
        coordinator.hass = SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: (
                SimpleNamespace(state="unavailable") if entity_id == "sensor.current" else None
            ))
        )
        coordinator._reconcile_source_diagnostics()
        self.assertNotIn("sensor.removed", coordinator.data["source_diagnostics"])
        self.assertIn("sensor.current", coordinator.data["source_diagnostics"])

    def test_distinguishes_a_configured_but_missing_entity(self):
        sensor = object.__new__(EVChargeHistorySensor)
        sensor.coordinator = SimpleNamespace(
            config={CONF_ENERGY_ENTITY: "sensor.evse_energy"},
            hass=SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: None)),
        )
        result = sensor._configured_source_diagnostics()
        self.assertEqual(result["sensor.evse_energy"]["status"], "missing_entity")


if __name__ == "__main__":
    unittest.main()
