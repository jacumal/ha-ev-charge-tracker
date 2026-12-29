"""Tests for timestamp-aware public charging energy integration."""
from datetime import datetime

import pytest

from custom_components.ev_charge_tracker.public_charging import (
    add_public_power_sample,
    mark_public_power_discontinuity,
    public_energy_quality,
)


def test_integrates_trapezoid_using_actual_timestamps():
    session = {"started_at": "2026-01-01T00:00:00+00:00"}
    assert add_public_power_sample(session, 10, "2026-01-01T00:00:00+00:00")
    assert add_public_power_sample(session, 20, "2026-01-01T00:06:00+00:00")
    assert session["public_energy_kwh"] == 1.5
    assert session["public_covered_seconds"] == 360


def test_gap_is_not_extrapolated_and_next_sample_is_new_baseline():
    session = {"started_at": "2026-01-01T00:00:00+00:00"}
    add_public_power_sample(session, 10, "2026-01-01T00:00:00+00:00")
    add_public_power_sample(session, 10, "2026-01-01T00:20:00+00:00")
    assert session["public_energy_kwh"] == 0
    assert len(session["public_measurement_gaps"]) == 1
    add_public_power_sample(session, 10, "2026-01-01T00:21:00+00:00")
    assert session["public_energy_kwh"] == pytest.approx(10 / 60)


def test_duplicate_out_of_order_and_invalid_samples_are_ignored():
    session = {}
    assert add_public_power_sample(session, 5, "2026-01-01T00:00:00+00:00")
    assert not add_public_power_sample(session, 8, "2026-01-01T00:00:00+00:00")
    assert not add_public_power_sample(session, 8, "2025-12-31T23:59:00+00:00")
    assert not add_public_power_sample(session, -1, "2026-01-01T00:01:00+00:00")
    assert not add_public_power_sample(session, float("nan"), "2026-01-01T00:01:00+00:00")
    assert session["public_energy_kwh"] == 0


def test_coverage_reports_partial_measurement_and_elapsed_time():
    session = {
        "started_at": "2026-01-01T00:00:00+00:00",
        "public_energy_kwh": 0.5,
        "public_covered_seconds": 300,
        "public_last_power_at": "2026-01-01T00:05:00+00:00",
        "public_measurement_gaps": [{"duration_seconds": 600}],
    }
    result = public_energy_quality(
        session, ended_at="2026-01-01T00:15:00+00:00"
    )
    assert result["energy_kwh"] == 0.5
    assert result["energy_measurement_status"] == "partial"
    assert result["energy_coverage_pct"] == 33.3
    assert result["measurement_gaps"] == 1


def test_naive_timestamp_is_normalized_to_utc():
    session = {}
    assert add_public_power_sample(session, 7.4, datetime(2026, 1, 1))
    assert session["public_last_power_at"] == "2026-01-01T00:00:00+00:00"


def test_repeated_unchanged_power_reports_still_integrate_between_report_times():
    session = {"started_at": "2026-01-01T00:00:00+00:00"}
    assert add_public_power_sample(session, 7.2, "2026-01-01T00:00:00+00:00")
    # Same numeric value, but a fresh OTA report timestamp.
    assert add_public_power_sample(session, 7.2, "2026-01-01T00:05:00+00:00")
    assert session["public_energy_kwh"] == pytest.approx(0.6)
    assert session["public_covered_seconds"] == 300


def test_pause_and_resume_boundaries_never_integrate_across_unknown_power_interval():
    session = {"started_at": "2026-01-01T00:00:00+00:00"}
    assert add_public_power_sample(session, 7.2, "2026-01-01T00:00:00+00:00")
    assert add_public_power_sample(session, 7.2, "2026-01-01T00:05:00+00:00")
    assert session["public_energy_kwh"] == pytest.approx(0.6)

    assert mark_public_power_discontinuity(
        session, "2026-01-01T00:06:00+00:00", reason="pause"
    )
    # Resume three minutes later. The first subsequent report is a baseline,
    # not a trapezoid spanning the paused interval.
    assert mark_public_power_discontinuity(
        session, "2026-01-01T00:09:00+00:00", reason="resume"
    )
    assert add_public_power_sample(session, 7.2, "2026-01-01T00:10:00+00:00")
    assert session["public_energy_kwh"] == pytest.approx(0.6)
    assert session["public_covered_seconds"] == 300
    assert len(session["public_measurement_gaps"]) == 2


def test_final_stop_closes_open_pause_gap_and_clears_pause_marker():
    session = {
        "started_at": "2026-01-01T00:00:00+00:00",
        "public_power_pause_started_at": "2026-01-01T00:06:00+00:00",
        "public_measurement_gaps": [],
    }
    assert mark_public_power_discontinuity(
        session, "2026-01-01T00:10:00+00:00", reason="stop"
    )
    assert "public_power_pause_started_at" not in session
    assert session["public_measurement_gaps"][0]["duration_seconds"] == 240


def test_stop_boundary_preserves_evidence_of_valid_power_samples():
    session = {"started_at": "2026-01-01T00:00:00+00:00"}
    assert add_public_power_sample(session, 7.2, "2026-01-01T00:00:00+00:00")
    assert add_public_power_sample(session, 7.2, "2026-01-01T00:10:00+00:00")

    # Stopping exactly at the last observation clears the integration baseline
    # without creating an unobserved interval. The accepted samples must still
    # be reflected in the final quality assessment.
    assert mark_public_power_discontinuity(
        session, "2026-01-01T00:10:00+00:00", reason="stop"
    )
    result = public_energy_quality(
        session, ended_at="2026-01-01T00:10:00+00:00"
    )
    assert session["public_power_sample_count"] == 2
    assert result["energy_measurement_status"] == "complete"
    assert result["energy_coverage_pct"] == 100.0


def test_public_observed_end_survives_reload_and_does_not_move_with_repeated_zero():
    import json
    from datetime import datetime, timedelta, timezone
    from custom_components.ev_charge_tracker.public_charging import (
        update_public_end_observation, observed_public_end,
    )
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    record={"started_at":start.isoformat()}
    def observe(record, at, power, charging, soc):
        update_public_end_observation(record, now=at, power=power, power_at=at,
            charging=charging, charging_at=at, soc=soc, soc_at=at)
    observe(record,start,100,True,54)
    stop=start+timedelta(minutes=13)
    observe(record,stop,0,False,80)
    record["public_finish_refresh_attempts"]=2
    restored=json.loads(json.dumps(record))
    observe(restored,stop+timedelta(minutes=15),0,False,78)
    assert observed_public_end(restored,stop+timedelta(minutes=15))==stop
    assert restored["public_end_soc"]==80
    assert restored["public_finish_refresh_attempts"]==2
    resumed=stop+timedelta(minutes=16)
    observe(restored,resumed,None,True,78)
    assert observed_public_end(restored,resumed) is None
    assert "public_finish_refresh_attempts" not in restored
    # A cached pre-resume zero cannot re-arm a stop just because HA ticks.
    update_public_end_observation(restored,now=resumed+timedelta(seconds=30),
        power=0,power_at=stop+timedelta(minutes=15),charging=True,charging_at=resumed,
        soc=78,soc_at=resumed)
    assert observed_public_end(restored,resumed+timedelta(seconds=30)) is None
