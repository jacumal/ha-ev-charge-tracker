"""Regression checks for the current manifest-versioned frontend asset package."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "custom_components/ev_charge_tracker"
FRONTEND = PACKAGE / "frontend"


def test_manifest_declares_release_version_and_matches_frontend():
    manifest = json.loads((PACKAGE / "manifest.json").read_text(encoding="utf-8"))
    card_source = (FRONTEND / "ev-charge-tracker-card.js").read_text(encoding="utf-8")
    assert manifest["version"]
    assert f'const CARD_VERSION = "{manifest["version"]}";' in card_source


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


def test_obsolete_frontend_asset_directories_and_exports_are_removed():
    assert not (FRONTEND / "vehicle-images").exists()
    assert not (FRONTEND / "charger-images").exists()
    assert not (FRONTEND / "state-gifs").exists()

    source = (PACKAGE / "__init__.py").read_text(encoding="utf-8")
    assert 'STATE_SCENES_URL = "/ev_charge_tracker/state-scenes"' in source
    assert 'PIXEL_ART_URL = "/ev_charge_tracker/pixel-art"' in source
    assert 'CARD_URL = "/ev_charge_tracker/ev-charge-tracker-card.js"' in source
    assert "CHARGER_IMAGES_URL" not in source
    assert "VEHICLE_IMAGES_URL" not in source


def test_active_frontend_asset_directories_are_present():
    assert (FRONTEND / "state-scenes").is_dir()
    assert (FRONTEND / "pixel-art").is_dir()
    assert (FRONTEND / "ev-charge-tracker-card.js").is_file()


def test_brand_icon_masters_and_hidpi_assets_are_valid():
    import xml.etree.ElementTree as ET
    from PIL import Image

    brand = PACKAGE / "brand"
    backgrounds = {"icon": (249, 251, 254), "dark_icon": (6, 27, 43)}
    symbol_paths = {}

    for stem in ("icon", "dark_icon"):
        svg_path = FRONTEND / "branding-assets" / f"{stem}.svg"
        root = ET.parse(svg_path).getroot()
        assert root.attrib["viewBox"] == "0 0 256 256"
        assert root.attrib["width"] == root.attrib["height"] == "256"

        paths = root.findall(".//{http://www.w3.org/2000/svg}path")
        assert len(paths) == 2
        c_path, bolt_path = paths
        assert c_path.attrib["stroke-linecap"] == "round"
        assert c_path.attrib["stroke-linejoin"] == "round"
        assert bolt_path.attrib["stroke-linejoin"] == "round"
        symbol_paths[stem] = [path.attrib["d"] for path in paths]

        for suffix, expected_size in (("", (256, 256)), ("@2x", (512, 512))):
            asset = brand / f"{stem}{suffix}.png"
            assert asset.is_file()
            with Image.open(asset) as image:
                assert image.size == expected_size
                image = image.convert("RGBA")
                background = backgrounds[stem]
                pixels = image.load()
                xs, ys = [], []
                for y in range(image.height):
                    for x in range(image.width):
                        pixel = pixels[x, y]
                        distance = sum(
                            (pixel[channel] - background[channel]) ** 2
                            for channel in range(3)
                        )
                        if pixel[3] > 0 and distance > 50**2:
                            xs.append(x)
                            ys.append(y)

                assert xs and ys, f"No visible symbol found in {asset.name}"
                center_x = (min(xs) + max(xs)) / 2
                center_y = (min(ys) + max(ys)) / 2
                canvas_center = (expected_size[0] - 1) / 2
                # Keep the same optical-centering tolerance in source pixels
                # across the standard and 2x HiDPI assets.
                scale = expected_size[0] / 256
                tolerance = 6 * scale
                assert abs(center_x - canvas_center) <= tolerance, (
                    f"{asset.name}: symbol is horizontally off-centre ({center_x:.1f})"
                )
                assert abs(center_y - canvas_center) <= tolerance, (
                    f"{asset.name}: symbol is vertically off-centre ({center_y:.1f})"
                )

    assert symbol_paths["icon"] == symbol_paths["dark_icon"], (
        "Light and dark icons must use identical C and lightning geometry"
    )
