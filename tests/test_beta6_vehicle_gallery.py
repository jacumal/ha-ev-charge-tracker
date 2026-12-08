""""Regression checks for the Beta 19.23 state-scene and charger assets."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "custom_components/ev_charge_tracker"
FRONTEND = PACKAGE / "frontend"


def test_manifest_declares_beta_19_28():
    manifest = json.loads((PACKAGE / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == "0.1.0-beta.19.28"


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


def test_legacy_vehicle_image_directory_is_removed_and_charger_illustrations_are_restored():
    assert not (FRONTEND / "vehicle-images").exists()
    charger_assets = FRONTEND / "charger-images"
    expected = {
        "Cable_desconectado.png",
        "Cable_en_espera.png",
        "Cable_cargando.png",
        "Cable_Finalizado.png",
        "Cable_aviso.png",
    }
    assert charger_assets.is_dir()
    assert expected.issubset({path.name for path in charger_assets.glob("*.png")})


def test_static_scene_and_legacy_charger_routes_are_registered():
    source = (PACKAGE / "__init__.py").read_text(encoding="utf-8")
    assert 'STATE_SCENES_URL = "/ev_charge_tracker/state-scenes"' in source
    assert 'CHARGER_IMAGES_URL = "/ev_charge_tracker/charger-images"' in source
    assert 'StaticPathConfig(STATE_SCENES_URL, str(state_scenes_path), cache_headers=False)' in source
    assert 'StaticPathConfig(CHARGER_IMAGES_URL, str(charger_images_path), cache_headers=False)' in source
    assert "VEHICLE_IMAGES_URL" not in source


def test_brand_assets_keep_marketplace_ready_dimensions():
    import struct

    brand = PACKAGE / "brand"
    icon = (brand / "icon.png").read_bytes()
    logo = (PACKAGE / "frontend" / "branding-assets" / "logo.png").read_bytes()
    dark_icon = (brand / "dark_icon.png").read_bytes()
    dark_logo = (PACKAGE / "frontend" / "branding-assets" / "dark_logo.png").read_bytes()
    for image in (icon, logo, dark_icon, dark_logo):
        assert image[:8] == b"\\x89PNG\\r\\n\\x1a\\n"
    assert struct.unpack(">II", icon[16:24]) == (256, 256)
    assert struct.unpack(">II", dark_icon[16:24]) == (256, 256)
    logo_width, logo_height = struct.unpack(">II", logo[16:24])
    dark_logo_width, dark_logo_height = struct.unpack(">II", dark_logo[16:24])
    assert (logo_width, logo_height) == (490, 110)
    assert (dark_logo_width, dark_logo_height) == (490, 110)


def test_brand_icon_masters_use_rounded_centered_geometry_and_hidpi_assets():
    import xml.etree.ElementTree as ET
    from PIL import Image

    brand = PACKAGE / "brand"
    symbol_paths = {}
    backgrounds = {"icon": (249, 251, 254), "dark_icon": (6, 27, 43)}

    for stem in ("icon", "dark_icon"):
        svg_path = PACKAGE / "frontend" / "branding-assets" / f"{stem}.svg"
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
                        distance = sum((pixel[channel] - background[channel]) ** 2 for channel in range(3))
                        if pixel[3] > 0 and distance > 50 ** 2:
                            xs.append(x)
                            ys.append(y)

                assert xs and ys, f"No visible symbol found in {asset.name}"
                center_x = (min(xs) + max(xs)) / 2
                center_y = (min(ys) + max(ys)) / 2
                canvas_center = (expected_size[0] - 1) / 2
                assert abs(center_x - canvas_center) <= 3, (
                    f"{asset.name}: symbol is horizontally off-centre ({center_x:.1f})"
                )
                assert abs(center_y - canvas_center) <= 3, (
                    f"{asset.name}: symbol is vertically off-centre ({center_y:.1f})"
                )

    assert symbol_paths["icon"] == symbol_paths["dark_icon"], (
        "Light and dark icons must use identical C and lightning geometry"
    )
