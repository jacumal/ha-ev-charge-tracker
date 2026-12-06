"""Regression checks for the Beta 19.22 themed state-scene assets."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "custom_components/ev_charge_tracker"
FRONTEND = PACKAGE / "frontend"


def test_manifest_declares_beta_19_22():
    manifest = json.loads((PACKAGE / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == "0.1.0-beta.19.22"


def test_all_ten_state_scenes_exist_and_are_valid_pngs():
    from PIL import Image

    scenes = ("disconnected", "pending", "charging", "completed", "alert")
    themes = ("light", "dark")
    folder = FRONTEND / "state-scenes"
    for scene in scenes:
        for theme in themes:
            path = folder / f"{scene}_{theme}.png"
            assert path.is_file(), f"Missing scene: {path.name}"
            assert path.stat().st_size > 0
            with Image.open(path) as image:
                assert image.format == "PNG"
                assert image.width > 0 and image.height > 0


def test_old_vehicle_and_charger_image_directories_are_removed():
    assert not (FRONTEND / "vehicle-images").exists()
    assert not (FRONTEND / "charger-images").exists()


def test_static_scene_route_is_registered_without_legacy_routes():
    source = (PACKAGE / "__init__.py").read_text(encoding="utf-8")
    assert 'STATE_SCENES_URL = "/ev_charge_tracker/state-scenes"' in source
    assert 'StaticPathConfig(STATE_SCENES_URL, str(state_scenes_path), cache_headers=False)' in source
    assert "VEHICLE_IMAGES_URL" not in source
    assert "CHARGER_IMAGES_URL" not in source
