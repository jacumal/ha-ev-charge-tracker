"""Validate ChargeTrack's committed light/dark Home Assistant brand PNGs.

The supplied PNG artwork is the source of truth. Do not regenerate these assets
from the legacy SVG artwork: that would silently restore the previous designs.
CI verifies that all four committed PNGs are valid and have the expected sizes.
"""
import argparse
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "custom_components" / "ev_charge_tracker" / "brand"
ASSETS = (
    ("icon.png", (256, 256)),
    ("icon@2x.png", (512, 512)),
    ("dark_icon.png", (256, 256)),
    ("dark_icon@2x.png", (512, 512)),
)


def validate_icons() -> None:
    failed = []
    for filename, expected_size in ASSETS:
        path = BRAND / filename
        relative = path.relative_to(ROOT).as_posix()
        if not path.is_file():
            failed.append(f"{relative}: missing")
            continue
        try:
            with Image.open(path) as image:
                actual_size = image.size
                image.verify()
            if actual_size != expected_size:
                failed.append(
                    f"{relative}: expected {expected_size[0]}x{expected_size[1]}, "
                    f"got {actual_size[0]}x{actual_size[1]}"
                )
            else:
                print(f"Verified {relative} ({actual_size[0]}x{actual_size[1]})")
        except Exception as error:
            failed.append(f"{relative}: invalid PNG ({error})")

    if failed:
        raise SystemExit("Brand icon validation failed:\n- " + "\n- ".join(failed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate committed PNG assets")
    parser.parse_args()
    validate_icons()
