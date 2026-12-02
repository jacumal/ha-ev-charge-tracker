"""Regression contract checks for the vehicle catalog and local image upload."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "custom_components/ev_charge_tracker"
CARD = PACKAGE / "frontend/ev-charge-tracker-card.js"


def test_manifest_declares_a_valid_integration_version():
    manifest = json.loads((PACKAGE / "manifest.json").read_text(encoding="utf-8"))
    assert isinstance(manifest.get("version"), str)
    assert manifest["version"].strip()


def test_catalog_contains_only_models_with_bundled_vehicle_images():
    catalog = json.loads((PACKAGE / "vehicle_catalog.json").read_text(encoding="utf-8"))
    vehicles = catalog["vehicles"]
    assert catalog["source_row_count"] == 26
    assert len(vehicles) == 26
    assert len({vehicle["id"] for vehicle in vehicles}) == 26
    assert all(vehicle["image"] for vehicle in vehicles)
    assert all(vehicle["image"].startswith("/ev_charge_tracker/vehicle-images/") for vehicle in vehicles)
    assert {vehicle["label"] for vehicle in vehicles} >= {
        "Leapmotor C10", "Tesla Model Y", "Tesla Model 3",
        "BYD Dolphin", "BYD Dolphin Surf", "BYD Seagull", "Leapmotor B10", "Xiaomi SU7", "XPeng Mona M03",
        "Mercedes-Benz EQA", "BMW iX1", "Audi Q4 e-tron", "Skoda Enyaq", "Cupra Born",
        "Volkswagen ID.3", "Renault 4 E-Tech", "Renault 5 E-Tech",
    }
    assets = PACKAGE / "frontend" / "vehicle-images"
    from PIL import Image
    for vehicle in vehicles:
        filename = vehicle["image"].rsplit("/", 1)[-1]
        asset = assets / filename
        assert asset.is_file(), f"Missing bundled image: {filename}"
        assert asset.stat().st_size > 0, f"Empty bundled image: {filename}"
        with Image.open(asset) as image:
            assert image.width > 0 and image.height > 0
            assert "A" in image.getbands(), f"Image has no alpha channel: {filename}"
            alpha_min, alpha_max = image.getchannel("A").getextrema()
            assert alpha_min < 255 and alpha_max > 0, f"Image is not transparent: {filename}"
    generic = assets / "vehicle-generic.png"
    assert generic.is_file()
    card = CARD.read_text(encoding="utf-8")
    assert "id='vehicleSelect'" in card
    assert "value='__generic__'" in card
    assert "vehicle-catalog.json" in card
    assert "DEFAULT_VEHICLE_CATALOG" not in card
    assert "full-401" not in card
    assert "choosePersonalVehicleImage" not in card
    assert "visual_port_x" not in card and "visual_port_y" not in card


def test_c10_default_is_served_from_the_integration_not_a_remote_host():
    source = CARD.read_text(encoding="utf-8")
    init = (PACKAGE / "__init__.py").read_text(encoding="utf-8")
    assert 'DEFAULT_C10_IMAGE_URL = "/ev_charge_tracker/vehicle-images/Leapmotor-C10.png"' in source
    assert 'VEHICLE_IMAGES_URL = "/ev_charge_tracker/vehicle-images"' in init
    asset = PACKAGE / "frontend" / "vehicle-images" / "Leapmotor-C10.png"
    assert asset.is_file()
    from PIL import Image
    with Image.open(asset) as image:
        assert image.size[0] > 0 and image.size[1] > 0
        assert "A" in image.getbands()
        assert image.getchannel("A").getextrema()[0] < 255
    assert "www.leapmotor.net/_next/image" not in source


def test_personal_image_upload_and_external_gallery_are_retired():
    source = CARD.read_text(encoding="utf-8")
    init = (PACKAGE / "__init__.py").read_text(encoding="utf-8")
    assert not (PACKAGE / "vehicle_images.py").exists()
    assert 'Authorization: "Bearer " + token' not in source
    assert "/api/ev_charge_tracker/vehicle-image" not in init
    assert "wikimedia" not in source.lower()
    assert "gallery-search" not in source.lower()
    assert "uploadPersonalVehicleImage" not in source
    assert "visual_port_x" not in source and "visual_port_y" not in source


def test_card_accepts_only_bundled_vehicle_images():
    source = CARD.read_text(encoding="utf-8")
    assert "vehicle-images" in source
    assert "/local/ev-charge-tracker" not in source
    assert "upload.wikimedia.org" not in source
    assert "personalVehicleImage" not in source


def test_card_resource_uses_stable_url_and_local_asset_route():
    init = (PACKAGE / "__init__.py").read_text(encoding="utf-8")
    assert 'CARD_URL = "/ev_charge_tracker/ev-charge-tracker-card.js"' in init
    assert "cache_headers=False" in init
    assert "StaticPathConfig(VEHICLE_IMAGES_URL" in init
    assert 'VEHICLE_CATALOG_URL = "/ev_charge_tracker/vehicle-catalog.json"' in init
    assert "StaticPathConfig(VEHICLE_CATALOG_URL" in init
    assert 'STATE_GIFS_URL = "/ev_charge_tracker/state-gifs"' in init
    assert "StaticPathConfig(STATE_GIFS_URL" in init
    assert len(json.loads((PACKAGE / "vehicle_catalog.json").read_text(encoding="utf-8"))["vehicles"]) == 26


def test_brand_assets_keep_marketplace_ready_dimensions():
    import struct

    brand = PACKAGE / "brand"
    icon = (brand / "icon.png").read_bytes()
    logo = (PACKAGE / "frontend" / "branding-assets" / "logo.png").read_bytes()
    dark_icon = (brand / "dark_icon.png").read_bytes()
    dark_logo = (PACKAGE / "frontend" / "branding-assets" / "dark_logo.png").read_bytes()
    for image in (icon, logo, dark_icon, dark_logo):
        assert image[:8] == b"\x89PNG\r\n\x1a\n"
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
                        # Ignore transparent corners, the solid background and antialiasing noise.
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
