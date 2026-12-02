"""Regression tests for the bundled Beta 18 vehicle catalogue."""

import json
import unittest
from pathlib import Path


INTEGRATION = Path(__file__).parents[1] / "custom_components" / "ev_charge_tracker"


class VehicleCatalogTests(unittest.TestCase):
    def test_catalogue_contains_only_unique_models_with_bundled_images(self):
        catalogue = json.loads((INTEGRATION / "vehicle_catalog.json").read_text(encoding="utf-8"))
        vehicles = catalogue["vehicles"]
        ids = [vehicle["id"] for vehicle in vehicles]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreater(len(vehicles), 0)

        for vehicle in vehicles:
            image = vehicle["image"]
            self.assertTrue(image.startswith("/ev_charge_tracker/vehicle-images/"))
            self.assertNotIn("..", image)
            filename = image.rsplit("/", 1)[-1]
            self.assertTrue((INTEGRATION / "frontend" / "vehicle-images" / filename).is_file())
            self.assertNotIn("port_x", vehicle)
            self.assertNotIn("port_y", vehicle)

    def test_generic_vehicle_image_is_bundled(self):
        catalogue = json.loads((INTEGRATION / "vehicle_catalog.json").read_text(encoding="utf-8"))
        generic = catalogue["generic_image"]
        self.assertTrue(generic.startswith("/ev_charge_tracker/vehicle-images/"))
        filename = generic.rsplit("/", 1)[-1]
        self.assertTrue((INTEGRATION / "frontend" / "vehicle-images" / filename).is_file())


if __name__ == "__main__":
    unittest.main()
