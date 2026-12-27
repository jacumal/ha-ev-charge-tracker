"""Tests for the shared normalized charging-session state machine."""

from datetime import datetime, timedelta, timezone

from custom_components.ev_charge_tracker.session_state import normalize_session_state


NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)


def test_positive_power_confirms_charging_even_if_charging_flag_is_off():
    state, pause_at = normalize_session_state(
        now=NOW, previous_state="paused", power_kw=2.4,
        charging=False, cable_connected=True,
    )
    assert state == "charging"
    assert pause_at is None


def test_zero_power_with_connected_cable_enters_pause_not_finalization():
    state, pause_at = normalize_session_state(
        now=NOW, previous_state="charging", power_kw=0,
        charging=True, cable_connected=True,
    )
    assert state == "charging"
    assert pause_at == NOW.isoformat()


def test_pause_becomes_stop_after_ten_minutes_without_closing_session():
    state, pause_at = normalize_session_state(
        now=NOW + timedelta(minutes=10), previous_state="paused",
        power_kw=0, charging=False, cable_connected=True,
        pause_started_at=NOW,
    )
    assert state == "stop"
    assert pause_at == NOW.isoformat()


def test_power_resume_returns_to_charging_and_clears_pause():
    state, pause_at = normalize_session_state(
        now=NOW + timedelta(minutes=12), previous_state="stop",
        power_kw=1.1, charging=True, cable_connected=True,
        pause_started_at=NOW,
    )
    assert state == "charging"
    assert pause_at is None


def test_disconnect_and_charging_off_enters_pending_finalization():
    state, pause_at = normalize_session_state(
        now=NOW, previous_state="stop", power_kw=0,
        charging=False, cable_connected=False, pause_started_at=NOW,
    )
    assert state == "pending_finalization"
    assert pause_at is None


def test_unavailable_power_does_not_become_zero_or_pause():
    state, pause_at = normalize_session_state(
        now=NOW, previous_state="charging", power_kw=None,
        charging=None, cable_connected=True, power_available=False,
    )
    assert state == "charging"
    assert pause_at is None


def test_power_zero_starts_pause_even_if_evse_still_reports_charging():
    state, pause_at = normalize_session_state(
        now=NOW, previous_state="charging", power_kw=0,
        charging=True, cable_connected=True,
    )
    assert state == "charging"
    assert pause_at == NOW.isoformat()



def test_zero_power_pause_is_confirmed_after_thirty_seconds():
    state, pause_at = normalize_session_state(
        now=NOW + timedelta(seconds=30), previous_state="charging",
        power_kw=0, charging=True, cable_connected=True,
        pause_started_at=NOW,
    )
    assert state == "paused"
    assert pause_at == NOW.isoformat()

def test_fresh_positive_power_vetoes_contradictory_unplugged_and_off_flags():
    state, pause_at = normalize_session_state(
        now=NOW, previous_state="charging", power_kw=1.2,
        charging=False, cable_connected=False,
    )
    assert state == "charging"
    assert pause_at is None
