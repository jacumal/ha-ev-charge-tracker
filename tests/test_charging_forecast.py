"""Regression cases for evidence-aware charge forecasts."""
from datetime import datetime, timedelta, timezone

import pytest

from custom_components.ev_charge_tracker.charging_forecast import (
    confirmed_ac_rate,
    measured_power_average,
    observed_dc_bands,
)

START = datetime(2026, 12, 31, 12, tzinfo=timezone.utc)


def stamp(seconds):
    return (START + timedelta(seconds=seconds)).isoformat()


def test_power_average_weighted_and_pause_break():
    samples = [{"at": stamp(t), "power_kw": p} for t, p in
               [(0, 4), (30, 8), (150, 8), (180, 0), (600, 4), (660, 4)]]
    average, covered = measured_power_average(samples)
    assert covered == 210
    assert average == pytest.approx((6*30+8*120+4*60)/210, abs=.0005)


def test_power_average_high_dc_and_duplicate_zero():
    samples = [{"at": stamp(t), "power_kw": p} for t, p in
               [(0, 140), (60, 120), (60, 0), (120, 110), (240, 100), (900, 80)]]
    assert measured_power_average(samples) == (105, 120)


def sample(t, soc, power, segment=0, status="charging", **extra):
    return {"at": stamp(t), "soc_at": stamp(t), "power_at": stamp(t),
            "soc_pct": soc, "power_kw": power, "public_curve_segment": segment,
            "status": status, **extra}


def record(samples, location="public"):
    return {"started_at": stamp(0), "ended_at": stamp(1200), "status": "completed",
            "location_type": location, "charging_type": "dc", "curve_samples": samples}


def test_dc_bands_use_observed_soc_and_taper_and_never_fill_missing_bins():
    rows = [sample(0, 40, 140), sample(60, 42, 130), sample(120, 45, 110),
            sample(240, 48, 85), sample(360, 50, 70)]
    assert observed_dc_bands(record(rows)) == {"40": 24, "45": 48}
    assert observed_dc_bands(record(rows, "domestic")) == {}


@pytest.mark.parametrize("reason", ["zero", "pause", "gap", "restart", "stale", "partial"])
def test_dc_bands_reject_invalid_interval(reason):
    rows = [sample(0, 40, 140), sample(120, 45, 100)]
    if reason == "zero":
        rows.insert(1, sample(60, 42, 0))
    elif reason == "pause":
        rows.insert(1, sample(60, 42, 0, status="paused"))
    elif reason == "gap":
        rows[1] = sample(700, 45, 100)
    elif reason == "restart":
        rows[1]["public_curve_segment"] = 1
    elif reason == "stale":
        rows[1]["soc_at"] = stamp(0)
    else:
        rows[1]["soc_pct"] = 44
    assert observed_dc_bands(record(rows)) == {}


def test_ac_observed_rate_requires_confirmed_endpoints_and_effective_duration():
    row = {"location_type": "domestic", "charging_type": "ac",
           "soc_start": 52, "soc_end": 90, "soc_start_quality": "confirmed",
           "soc_end_quality": "confirmed"}
    assert confirmed_ac_rate(row, 27600, "effective") == pytest.approx(38*3600/27600, abs=.001)
    assert confirmed_ac_rate(row, 27600, "effective_partial") is None
    assert confirmed_ac_rate({**row, "soc_start_quality": "provisional"}, 27600, "effective") is None
    assert confirmed_ac_rate({**row, "location_type": "public"}, 27600, "effective") is None
    assert confirmed_ac_rate({**row, "charging_type": "dc"}, 27600, "effective") is None


def test_domestic_live_soc_slope_cannot_bridge_pause_or_use_collection_timestamp():
    from unittest.mock import patch
    from custom_components.ev_charge_tracker.sensor import _session_rate_per_hour
    rows = [{"at": stamp(t), "soc_at": stamp(t), "soc_pct": v, "power_kw": 4.5}
            for t, v in [(300, 40), (600, 41), (900, 42)]]
    active = {"started_at": stamp(0), "location_type": "domestic", "curve_samples": rows}
    with patch("custom_components.ev_charge_tracker.sensor.dt_util.utcnow", return_value=START+timedelta(seconds=900)):
        assert _session_rate_per_hour(active, "soc_pct", 100, 1200) == 12
        assert _session_rate_per_hour({**active, "state_transitions": [{"at": stamp(700), "from": "paused", "to": "charging"}]}, "soc_pct", 100, 1200) is None
        assert _session_rate_per_hour({**active, "curve_samples": [{"at": stamp(t), "soc_pct": v} for t, v in [(300, 40), (600, 41), (900, 42)]]}, "soc_pct", 100, 1200) is None
