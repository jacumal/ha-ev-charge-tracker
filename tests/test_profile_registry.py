"""Tests for normalized vehicle/charger identities and resource ownership."""

import unittest

from custom_components.ev_charge_tracker.profile_registry import (
    build_profile_identity,
    build_profile_registry,
    find_resource_conflicts,
    normalize_profile_id,
)


class ProfileRegistryTests(unittest.TestCase):
    def test_identity_is_stable_and_ascii_normalized(self):
        self.assertEqual(
            build_profile_identity("  Leapmotor C10  ", "V2C Garaje"),
            {"vehicle_id": "leapmotor_c10", "charger_id": "v2c_garaje"},
        )
        self.assertEqual(normalize_profile_id("Coche eléctrico"), "coche_electrico")

    def test_rejects_names_without_identifier_characters(self):
        with self.assertRaises(ValueError):
            normalize_profile_id(" 🚗 ")

    def test_allows_same_vehicle_with_different_chargers(self):
        profiles = [
            {"vehicle_id": "c10", "charger_id": "garage", "charging_entity": "binary_sensor.garage", "energy_entity": "sensor.garage_energy"}
        ]
        candidate = {
            "vehicle_id": "c10",
            "charger_id": "work",
            "charging_entity": "binary_sensor.work",
            "energy_entity": "sensor.work_energy",
        }
        self.assertEqual(find_resource_conflicts(candidate, profiles), set())

    def test_detects_shared_charging_and_energy_resources(self):
        profiles = [
            {"charging_entity": "binary_sensor.charging", "energy_entity": "sensor.energy"}
        ]
        candidate = {
            "charging_entity": "binary_sensor.charging",
            "energy_entity": "sensor.energy",
        }
        self.assertEqual(
            find_resource_conflicts(candidate, profiles),
            {"charging_entity", "energy_entity"},
        )

    def test_allows_shared_non_ownership_telemetry(self):
        profiles = [{"soc_entity": "sensor.car_soc", "odometer_entity": "sensor.car_odometer"}]
        candidate = {"soc_entity": "sensor.car_soc", "odometer_entity": "sensor.car_odometer"}
        self.assertEqual(find_resource_conflicts(candidate, profiles), set())



    def test_vehicle_visual_identity_is_shared_across_charger_profiles(self):
        from types import SimpleNamespace

        entries = [
            SimpleNamespace(
                entry_id="entry_garage",
                data={"vehicle_id": "leapmotor_c10", "charger_id": "garage", "vehicle_name": "Leapmotor C10", "charger_name": "Garaje"},
                options={"visual_brand": "Leapmotor", "visual_model": "C10", "visual_color": "#AABBCC", "visual_body_style": "suv", "visual_port_x": 55, "visual_port_y": 30},
            ),
            SimpleNamespace(
                entry_id="entry_work",
                data={"vehicle_id": "leapmotor_c10", "charger_id": "work", "vehicle_name": "Leapmotor C10", "charger_name": "Trabajo"},
                options={},
            ),
        ]
        registry = build_profile_registry(entries)
        garage = registry["profiles"]["entry_garage"]["vehicle_visual"]
        work = registry["profiles"]["entry_work"]["vehicle_visual"]
        self.assertEqual(garage["visual_model"], "C10")
        self.assertNotIn("visual_color", work)
        self.assertNotIn("visual_body_style", work)
        self.assertNotIn("visual_port_x", work)
        self.assertNotIn("visual_port_y", work)
        self.assertEqual(registry["vehicles"]["leapmotor_c10"]["visual"]["visual_brand"], "Leapmotor")


    def test_core_vehicle_and_charger_sources_are_preserved_for_lovelace_profile_sync(self):
        from types import SimpleNamespace

        entry = SimpleNamespace(
            entry_id="entry_core_sources",
            data={"vehicle_id": "c10", "charger_id": "garage", "vehicle_name": "C10", "charger_name": "Garaje"},
            options={
                "parked_entity": "binary_sensor.c10_parked",
                "charging_entity": "binary_sensor.c10_charging",
                "charging_confirm_entity": "binary_sensor.c10_charging_confirm",
                "plugged_entity": "binary_sensor.c10_plugged",
                "energy_entity": "sensor.v2c_energy",
                "dc_energy_entity": "sensor.v2c_dc_energy",
                "power_entity": "sensor.v2c_power",
                "price_entity": "sensor.energy_price",
            },
        )
        profile = build_profile_registry([entry])["profiles"]["entry_core_sources"]
        for key, entity_id in {
            "parked_entity": "binary_sensor.c10_parked",
            "charging_entity": "binary_sensor.c10_charging",
            "charging_confirm_entity": "binary_sensor.c10_charging_confirm",
            "plugged_entity": "binary_sensor.c10_plugged",
            "energy_entity": "sensor.v2c_energy",
            "dc_energy_entity": "sensor.v2c_dc_energy",
            "power_entity": "sensor.v2c_power",
            "price_entity": "sensor.energy_price",
        }.items():
            self.assertEqual(profile[key], entity_id)

    def test_optional_range_entity_is_preserved_in_profile_registry(self):
        from types import SimpleNamespace

        entry = SimpleNamespace(
            entry_id="entry_range",
            data={"vehicle_id": "c10", "charger_id": "garage", "vehicle_name": "C10", "charger_name": "Garaje"},
            options={"range_entity": "sensor.c10_range"},
        )
        registry = build_profile_registry([entry])
        self.assertEqual(registry["profiles"]["entry_range"]["range_entity"], "sensor.c10_range")


    def test_optional_cltc_range_entity_is_preserved_in_profile_registry(self):
        from types import SimpleNamespace
        entry = SimpleNamespace(
            entry_id="entry_cltc",
            data={"vehicle_id": "c10", "charger_id": "garage", "vehicle_name": "C10", "charger_name": "Garaje"},
            options={"range_entity": "sensor.c10_range", "range_cltc_entity": "sensor.c10_cltc_range"},
        )
        registry = build_profile_registry([entry])
        profile = registry["profiles"]["entry_cltc"]
        self.assertEqual(profile["range_entity"], "sensor.c10_range")
        self.assertEqual(profile["range_cltc_entity"], "sensor.c10_cltc_range")

    def test_profile_registry_exposes_manual_and_sensor_soc_targets(self):
        from types import SimpleNamespace
        entry = SimpleNamespace(
            entry_id="entry_soc_target",
            data={"vehicle_id": "c10", "charger_id": "garage", "vehicle_name": "C10", "charger_name": "Garaje"},
            options={"soc_target_entity": "sensor.target_soc", "soc_target": 85},
        )
        profile = build_profile_registry([entry])["profiles"]["entry_soc_target"]
        self.assertEqual(profile["soc_target_entity"], "sensor.target_soc")
        self.assertEqual(profile["soc_target"], 85)


    def test_consumption_history_sources_are_exposed_from_integration_options(self):
        from types import SimpleNamespace
        entry = SimpleNamespace(
            entry_id="entry_consumption",
            data={"vehicle_id": "c10", "charger_id": "garage", "vehicle_name": "C10", "charger_name": "Garaje"},
            options={
                "consumption_total_energy": "sensor.total_energy",
                "odometer_entity": "sensor.total_mileage",
                "consumption_six_week_average": "sensor.average_six_weeks",
            },
        )
        profile = build_profile_registry([entry])["profiles"]["entry_consumption"]
        self.assertEqual(profile["consumption_total_energy"], "sensor.total_energy")
        self.assertEqual(profile["consumption_total_mileage"], "sensor.total_mileage")
        self.assertEqual(profile["consumption_six_week_average"], "sensor.average_six_weeks")

    def test_explicit_none_clearing_overrides_legacy_profile_data(self):
        from types import SimpleNamespace
        entry = SimpleNamespace(
            entry_id="entry_cleared",
            data={
                "vehicle_id": "c10", "charger_id": "garage",
                "vehicle_name": "C10", "charger_name": "Garaje",
                "charge_complete_entity": "binary_sensor.old_complete",
            },
            options={"charge_complete_entity": None},
        )
        profile = build_profile_registry([entry])["profiles"]["entry_cleared"]
        self.assertIsNone(profile.get("charge_complete_entity"))


if __name__ == "__main__":
    unittest.main()


def test_consumption_energy_basis_integration_profile_resolves_known_charger():
    from custom_components.ev_charge_tracker.range_analytics import consumption_energy_basis
    config={"consumption_total_energy":"sensor.charging","energy_entity":"sensor.charging","consumption_energy_basis":"vehicle"}
    assert consumption_energy_basis(config)=="charger"
    config["consumption_total_energy"]="sensor.driving"
    assert consumption_energy_basis(config)=="vehicle"
