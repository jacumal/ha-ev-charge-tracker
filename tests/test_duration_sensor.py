"""Regression tests for the charging duration sensor."""

from datetime import datetime, timezone

from custom_components.ev_charge_tracker.sensor import _duration_minutes


def test_completed_session_accepts_datetime_end_value():
    start = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)
    end = datetime(2026, 12, 4, 9, 15, tzinfo=timezone.utc)

    assert _duration_minutes({"started_at": start, "ended_at": end}) == 75.0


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


def test_effective_clock_stays_frozen_during_pause_and_stop():
    from custom_components.ev_charge_tracker.session_state import session_duration_summary
    start = datetime(2026, 12, 30, 23, 37, tzinfo=timezone.utc)
    for state, now, pause, stop in (
        ("paused", start.replace(day=31, hour=7, minute=18), 60, 0),
        ("stop", start.replace(day=31, hour=9, minute=55), 600, 8880),
    ):
        record = {"started_at": start.isoformat(), "ended_at": None,
                  "normalized_state": state, "state_last_accounted_at": now.isoformat(),
                  "state_durations_seconds": {"charging": 27600, "paused": pause, "stop": stop}}
        # 23:37 to 07:17 was active power. Waiting does not move that clock.
        result = session_duration_summary(record, now=now)
        assert _duration_minutes(record, now) == 460
        assert result["session_elapsed_seconds"] == (now-start).total_seconds()
        assert result["duration_basis"] == "effective"
    # Storage keeps the same effective time after the cable is disconnected.
    record["ended_at"] = now.isoformat()
    record["status"] = "completed"
    assert _duration_minutes(record, now) == 460


def test_partial_accounting_does_not_invent_charging_during_an_outage():
    from custom_components.ev_charge_tracker.session_state import session_duration_summary
    record = {"started_at": "2026-12-30T01:00:00Z", "ended_at": "2026-12-30T05:00:00Z",
              "status": "completed", "state_last_accounted_at": "2026-12-30T05:00:00Z",
              "state_durations_seconds": {"charging": 1800, "paused": 120, "stop": 0}}
    result = session_duration_summary(record)
    assert result["duration_seconds"] == 1800
    assert result["session_elapsed_seconds"] == 14400
    assert result["duration_basis"] == "effective_partial"
    assert _duration_minutes(record) == 30


def test_legacy_history_does_not_claim_effective_time_or_invent_missing_end():
    from custom_components.ev_charge_tracker.session_state import session_duration_summary
    record = {"started_at":"2026-12-30T01:00:00Z", "ended_at":"2026-12-30T03:00:00Z", "status":"completed"}
    summary = session_duration_summary(record)
    assert summary["duration_basis"] == "session_elapsed"
    assert summary["effective_duration_seconds"] is None
    assert summary["duration_seconds"] == 7200
    record.pop("ended_at")
    assert session_duration_summary(record)["duration_seconds"] is None
    record["duration_seconds"] = 5400
    assert session_duration_summary(record)["duration_seconds"] == 5400
