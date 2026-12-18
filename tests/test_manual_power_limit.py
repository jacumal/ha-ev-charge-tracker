"""Regression tests for manual charging power configuration limits."""

from pathlib import Path


CONFIG_FLOW = (
    Path(__file__).parents[1]
    / "custom_components"
    / "ev_charge_tracker"
    / "config_flow.py"
)


def test_manual_power_accepts_dc_fast_charging_ranges_in_setup_and_options():
    source = CONFIG_FLOW.read_text(encoding="utf-8")
    # Both initial setup and options flow must accept the same upper bound.
    assert source.count("Range(min=0.1, max=500)") == 2
    assert "Range(min=0.1, max=100)" not in source
