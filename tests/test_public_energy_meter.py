from datetime import datetime, timedelta, timezone

import pytest

from custom_components.ev_charge_tracker.public_energy_meter import (
    capture_public_meter_reading,
    finalize_public_meter_measurement,
)


NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)


def _capture(session, value, at, *, unit="kWh", mode="session", now=NOW):
    return capture_public_meter_reading(
        session, value, unit, at, mode=mode, now=now
    )


@pytest.mark.parametrize("mode", ["session", "cumulative"])
def test_public_meter_uses_start_baseline_and_counts_only_charger_energy(mode):
    session = {"charging_type": "ac"}
    assert _capture(session, 100, NOW - timedelta(minutes=5), mode=mode)
    assert session["energy_input_kwh"] == 0
    assert not session["energy_input_valid"]
    assert _capture(session, 112.5, NOW - timedelta(minutes=1), mode=mode)
    assert session["energy_input_kwh"] == 12.5
    assert session["energy_input_valid"]
    assert session["energy_measurement_point"] == "public_ac_output"
    assert session["energy_measurement_point_verified"]
    assert session["measurement_quality"] == "validated"


def test_public_meter_normalizes_wh_and_marks_dc_output():
    session = {"charging_type": "dc"}
    assert _capture(session, 1000, NOW - timedelta(minutes=2), unit="Wh")
    assert _capture(session, 2500, NOW - timedelta(minutes=1), unit="Wh")
    assert session["energy_input_kwh"] == 1.5
    assert session["energy_measurement_point"] == "public_dc_output"


def test_public_meter_rejects_stale_unknown_unit_and_out_of_order_readings():
    session = {"charging_type": "ac"}
    assert not _capture(session, 10, NOW - timedelta(hours=1))
    assert not _capture(session, 10, NOW, unit="mystery")
    assert _capture(session, 10, NOW - timedelta(minutes=2))
    assert not _capture(session, 12, NOW - timedelta(minutes=3))
    assert session["energy_input_kwh"] == 0


def test_public_meter_counter_reset_invalidates_measurement():
    session = {"charging_type": "dc"}
    assert _capture(session, 50, NOW - timedelta(minutes=3), mode="cumulative")
    assert _capture(session, 55, NOW - timedelta(minutes=2), mode="cumulative")
    assert not _capture(session, 2, NOW - timedelta(minutes=1), mode="cumulative")
    assert session["public_meter_reset_detected"]
    finalize_public_meter_measurement(session, now=NOW)
    assert not session["energy_input_valid"]
    assert session["measurement_quality"] == "partial"


def test_public_meter_finalization_rejects_stale_or_zero_measurement():
    stale = {"charging_type": "ac"}
    first_reading_at = NOW - timedelta(minutes=20)
    last_reading_at = NOW - timedelta(minutes=15)
    # Each observation is fresh when received; the session is finalized later,
    # after the last meter update has become stale.
    assert _capture(stale, 20, first_reading_at, now=first_reading_at)
    assert _capture(stale, 25, last_reading_at, now=last_reading_at)
    finalize_public_meter_measurement(stale, now=NOW)
    assert not stale["energy_input_valid"]
    assert stale["measurement_quality"] == "partial"

    zero = {"charging_type": "ac"}
    assert _capture(zero, 20, NOW - timedelta(minutes=2))
    assert _capture(zero, 20, NOW - timedelta(minutes=1))
    finalize_public_meter_measurement(zero, now=NOW)
    assert not zero["energy_input_valid"]

def test_identical_meter_report_is_idempotent_and_does_not_invalidate_energy():
    session = {"charging_type": "ac"}
    observed_at = NOW - timedelta(minutes=2)
    assert _capture(session, 100, observed_at, mode="cumulative")
    assert _capture(session, 112.5, observed_at + timedelta(minutes=1), mode="cumulative")
    assert session["energy_input_kwh"] == 12.5
    assert session["energy_input_valid"] is True

    # Duplicate report from HA's state-report path must not invalidate it.
    assert _capture(session, 112.5, observed_at + timedelta(minutes=1), mode="cumulative")
    assert session["energy_input_kwh"] == 12.5
    assert session["energy_input_valid"] is True


def test_restored_meter_session_continues_from_persisted_baseline_after_restart():
    # Simulate the persisted session restored by HA after the process restarts.
    session = {
        "charging_type": "dc",
        "public_meter_baseline_kwh": 40.0,
        "public_meter_last_kwh": 52.0,
        "public_meter_last_at": (NOW - timedelta(minutes=5)).isoformat(),
        "energy_input_kwh": 12.0,
        "energy_input_valid": True,
        "energy_input_method": "public_charger_cumulative_counter",
        "public_meter_reset_detected": False,
    }
    # Startup re-reads the unchanged counter with a fresh report timestamp.
    assert _capture(session, 52.0, NOW - timedelta(minutes=1), mode="cumulative")
    assert session["energy_input_kwh"] == 12.0
    assert session["energy_input_valid"] is True
    # A subsequent increase continues from the original baseline exactly once.
    assert _capture(session, 53.5, NOW, mode="cumulative")
    assert session["energy_input_kwh"] == 13.5
    assert session["energy_measurement_point"] == "public_dc_output"


def test_restored_meter_rejects_counter_reset_after_restart():
    session = {
        "charging_type": "ac",
        "public_meter_baseline_kwh": 40.0,
        "public_meter_last_kwh": 52.0,
        "public_meter_last_at": (NOW - timedelta(minutes=5)).isoformat(),
        "energy_input_kwh": 12.0,
        "energy_input_valid": True,
        "public_meter_reset_detected": False,
    }
    assert not _capture(session, 1.0, NOW, mode="cumulative")
    assert session["public_meter_reset_detected"] is True
    finalize_public_meter_measurement(session, now=NOW)
    assert session["energy_input_valid"] is False
    assert session["measurement_quality"] == "partial"


def test_public_meter_does_not_move_missing_start_baseline_to_first_later_reading():
    session = {
        "charging_type": "ac",
        "public_meter_baseline_missing": True,
        "energy_input_valid": False,
    }
    # The first available report arrives after charging has already started.
    # It must not be reinterpreted as a session-start baseline.
    assert not capture_public_meter_reading(
        session,
        15.0,
        "kWh",
        NOW - timedelta(minutes=1),
        mode="cumulative",
        now=NOW,
        allow_initial_baseline=False,
    )
    assert "public_meter_baseline_kwh" not in session
    assert session["energy_input_valid"] is False
    assert session["measurement_quality"] == "partial"
    finalize_public_meter_measurement(session, now=NOW)
    assert session["energy_input_valid"] is False
    assert session["measurement_quality"] == "partial"


def test_public_meter_reset_remains_invalid_even_after_counter_exceeds_old_value():
    session = {"charging_type": "dc"}
    assert _capture(session, 50, NOW - timedelta(minutes=4), mode="cumulative")
    assert _capture(session, 55, NOW - timedelta(minutes=3), mode="cumulative")
    assert not _capture(session, 2, NOW - timedelta(minutes=2), mode="cumulative")
    assert session["public_meter_reset_detected"] is True

    # A post-reset counter eventually exceeds the old pre-reset reading. It
    # must not be mistaken for a continuous cumulative total.
    assert not _capture(session, 60, NOW - timedelta(minutes=1), mode="cumulative")
    assert session["energy_input_valid"] is False
    assert session["public_energy_valid"] is False
    assert session["measurement_quality"] == "partial"
    assert session["energy_input_kwh"] == 5.0
