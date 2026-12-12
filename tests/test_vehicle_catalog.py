"""Regression checks that obsolete vehicle-gallery resources are not served."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "custom_components/ev_charge_tracker"
FRONTEND = PACKAGE / "frontend"


def test_legacy_vehicle_gallery_catalogue_is_removed():
    assert not (PACKAGE / "vehicle_catalog.json").exists()
    source = (PACKAGE / "__init__.py").read_text(encoding="utf-8")
    assert "VEHICLE_CATALOG_URL" not in source
    assert "vehicle_catalog_path" not in source
    assert "vehicle-catalog.json" not in source


def test_legacy_vehicle_gallery_assets_are_not_referenced_by_card():
    source = (FRONTEND / "ev-charge-tracker-card.js").read_text(encoding="utf-8")
    assert "vehicle-catalog.json" not in source
    assert "vehicle-images/" not in source
    assert "charger-images/" not in source
    assert (FRONTEND / "state-scenes").is_dir()
    assert not (FRONTEND / "charger-images").exists()
    assert not (FRONTEND / "state-gifs").exists()
    assert (FRONTEND / "pixel-art").is_dir()
