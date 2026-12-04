"""Regression tests for the charging duration sensor."""

from datetime import datetime, timezone

from custom_components.ev_charge_tracker.sensor import _duration_minutes


def test_active_session_accepts_datetime_end_value():
    start = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)
    now = datetime(2026, 12, 4, 9, 15, tzinfo=timezone.utc)

    assert _duration_minutes({"started_at": start, "ended_at": None}, now) == 75.0


def test_active_session_uses_current_time_when_end_is_missing():
    start = "2026-12-04T08:00:00+00:00"
    now = datetime(2026, 12, 4, 8, 30, tzinfo=timezone.utc)

    assert _duration_minutes({"started_at": start}, now) == 30.0


def test_completed_session_accepts_iso_end_timestamp():
    record = {
        "started_at": "2026-12-04T08:00:00+00:00",
        "ended_at": "2026-12-04T09:05:00+00:00",
    }

    assert _duration_minutes(record) == 65.0


def test_invalid_or_negative_duration_returns_none():
    assert _duration_minutes({"started_at": "not-a-date"}) is None
    assert _duration_minutes({
        "started_at": "2026-12-04T09:00:00+00:00",
        "ended_at": "2026-12-04T08:00:00+00:00",
    }) is None
