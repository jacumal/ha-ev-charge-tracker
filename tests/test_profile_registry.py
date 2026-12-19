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


    def test_optional_parked_entity_is_preserved_in_profile_registry(self):
        from types import SimpleNamespace
        entry = SimpleNamespace(
            entry_id="entry_parked",
            data={"vehicle_id": "c10", "charger_id": "garage", "vehicle_name": "C10", "charger_name": "Garaje"},
            options={"parked_entity": "binary_sensor.c10_parked", "plugged_entity": "binary_sensor.c10_plugged"},
        )
        profile = build_profile_registry([entry])["profiles"]["entry_parked"]
        self.assertEqual(profile["parked_entity"], "binary_sensor.c10_parked")
        self.assertEqual(profile["plugged_entity"], "binary_sensor.c10_plugged")


    def test_new_phase_sources_remain_isolated_between_vehicle_profiles(self):
        from types import SimpleNamespace

        entries = [
            SimpleNamespace(
                entry_id="vehicle_one",
                data={"vehicle_id": "car_one", "charger_id": "home", "vehicle_name": "Car One", "charger_name": "Home"},
                options={
                    "parked_entity": "binary_sensor.car_one_parked",
                    "dc_energy_entity": "sensor.car_one_dc_energy",
                    "dc_energy_mode": "cumulative",
                },
            ),
            SimpleNamespace(
                entry_id="vehicle_two",
                data={"vehicle_id": "car_two", "charger_id": "work", "vehicle_name": "Car Two", "charger_name": "Work"},
                options={
                    "parked_entity": "binary_sensor.car_two_parked",
                    "dc_energy_entity": "sensor.car_two_dc_energy",
                    "dc_energy_mode": "session",
                },
            ),
        ]
        profiles = build_profile_registry(entries)["profiles"]
        first, second = profiles["vehicle_one"], profiles["vehicle_two"]
        self.assertEqual(first["parked_entity"], "binary_sensor.car_one_parked")
        self.assertEqual(second["parked_entity"], "binary_sensor.car_two_parked")
        self.assertEqual(first["dc_energy_entity"], "sensor.car_one_dc_energy")
        self.assertEqual(second["dc_energy_entity"], "sensor.car_two_dc_energy")
        self.assertEqual(first["dc_energy_mode"], "cumulative")
        self.assertEqual(second["dc_energy_mode"], "session")


if __name__ == "__main__":
    unittest.main()
