from custom_components.ev_charge_tracker.public_session import (
    public_session_metadata,
    public_start_is_confirmed,
    public_stop_is_confirmed,
    public_stop_is_stable,
)


def test_public_start_requires_all_four_explicit_signals():
    assert public_start_is_confirmed(
        v2c_charging=False,
        vehicle_charging=True,
        v2c_cable_connected=False,
        vehicle_cable_connected=True,
    )


def test_public_start_does_not_infer_v2c_off_from_missing_telemetry():
    assert not public_start_is_confirmed(
        v2c_charging=None,
        vehicle_charging=True,
        v2c_cable_connected=False,
        vehicle_cable_connected=True,
    )
    assert not public_start_is_confirmed(
        v2c_charging=False,
        vehicle_charging=True,
        v2c_cable_connected=None,
        vehicle_cable_connected=True,
    )


def test_public_stop_requires_vehicle_and_both_cables_explicitly_off():
    assert public_stop_is_confirmed(
        vehicle_charging=False,
        ac_cable_connected=False,
        dc_cable_connected=False,
    )
    assert not public_stop_is_confirmed(
        vehicle_charging=False,
        ac_cable_connected=None,
        dc_cable_connected=False,
    )
    assert not public_stop_is_confirmed(
        vehicle_charging=True,
        ac_cable_connected=False,
        dc_cable_connected=False,
    )


def test_public_session_metadata_keeps_unknown_type_and_empty_cost_distinct():
    session = public_session_metadata(
        ac_cable_connected=None,
        dc_cable_connected=False,
        started_at="2026-12-24T08:00:00+00:00",
    )
    assert session["location_type"] == "public"
    assert session["charging_type"] == "unknown"
    assert session["public_cost_eur"] is None
    assert session["public_energy_kwh"] == 0.0
    assert session["classification_source"] == "automatic"
    assert session["location_manually_corrected"] is False



def test_public_stop_requires_full_stability_window():
    from datetime import datetime, timedelta, timezone

    candidate = datetime(2026, 12, 24, 8, 0, tzinfo=timezone.utc)
    assert not public_stop_is_stable(
        candidate,
        now=candidate + timedelta(seconds=29),
    )
    assert public_stop_is_stable(
        candidate,
        now=candidate + timedelta(seconds=30),
    )


def test_public_stop_stability_normalizes_naive_and_iso_timestamps():
    from datetime import datetime, timedelta, timezone

    candidate = "2026-12-24T08:00:00"
    now = datetime(2026, 12, 24, 8, 0, 31, tzinfo=timezone.utc)
    assert public_stop_is_stable(candidate, now=now)


def test_public_stop_stability_rejects_invalid_candidate():
    from datetime import datetime, timezone

    assert not public_stop_is_stable(
        "not-a-timestamp",
        now=datetime(2026, 12, 24, 8, 1, tzinfo=timezone.utc),
    )
