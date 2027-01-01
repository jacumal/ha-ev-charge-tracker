import pytest
from custom_components.ev_charge_tracker.public_session import (
    public_session_metadata,
    public_start_is_confirmed,
    public_stop_is_confirmed,
    public_stop_is_stable,
)


def test_public_start_requires_fresh_positive_vehicle_signals():
    assert public_start_is_confirmed(
        vehicle_charging=True,
        vehicle_cable_connected=True,
        domestic_cable_connected=False,
    )


def test_public_start_requires_domestic_cable_to_be_disconnected():
    assert public_start_is_confirmed(
        vehicle_charging=True,
        vehicle_cable_connected=True,
        domestic_cable_connected=False,
    )
    assert not public_start_is_confirmed(
        vehicle_charging=True,
        vehicle_cable_connected=True,
        domestic_cable_connected=True,
    )
    assert not public_start_is_confirmed(
        vehicle_charging=True,
        vehicle_cable_connected=True,
        domestic_cable_connected=None,
    )


def test_public_start_rejects_missing_or_negative_vehicle_signals():
    assert not public_start_is_confirmed(
        vehicle_charging=None,
        vehicle_cable_connected=True,
        domestic_cable_connected=False,
    )
    assert not public_start_is_confirmed(
        vehicle_charging=True,
        vehicle_cable_connected=None,
        domestic_cable_connected=False,
    )
    assert not public_start_is_confirmed(
        vehicle_charging=False,
        vehicle_cable_connected=True,
        domestic_cable_connected=False,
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


@pytest.mark.asyncio
async def test_manual_location_correction_updates_history_and_latest_without_touching_acdc(monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator

    coordinator = object.__new__(EVChargeCoordinator)
    record = {
        "session_id": "2026-12-24T08:00:00+00:00",
        "started_at": "2026-12-24T08:00:00+00:00",
        "ended_at": "2026-12-24T09:00:00+00:00",
        "location_type": "public",
        "charging_type": "dc",
        "classification_source": "automatic",
        "location_manually_corrected": False,
        "public_energy_kwh": 12.5,
        "cost": None,
    }
    coordinator.data = {"history": [record], "latest": dict(record)}
    saved = []
    updated = []
    async def save():
        saved.append(True)
    coordinator._async_save = save
    coordinator.async_set_updated_data = lambda data: updated.append(data)
    monkeypatch.setattr(
        "custom_components.ev_charge_tracker.coordinator.dt_util.utcnow",
        lambda: datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc),
    )

    assert await coordinator.async_correct_session_location(record["session_id"], "domestic")
    assert record["location_type"] == "domestic"
    assert record["original_location_type"] == "public"
    assert record["classification_source"] == "manual"
    assert record["location_manually_corrected"] is True
    assert record["location_corrected_at"] == "2026-12-24T10:00:00+00:00"
    assert record["charging_type"] == "dc"
    assert record["public_energy_kwh"] == 12.5
    assert record["cost"] is None
    assert coordinator.data["latest"]["location_type"] == "domestic"
    assert coordinator.data["latest"]["charging_type"] == "dc"
    assert saved and updated


@pytest.mark.asyncio
async def test_manual_location_correction_is_idempotent_and_rejects_missing_or_active_sessions():
    from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator

    coordinator = object.__new__(EVChargeCoordinator)
    record = {
        "session_id": "session-1",
        "ended_at": "2026-12-24T09:00:00+00:00",
        "location_type": "public",
        "classification_source": "automatic",
        "location_manually_corrected": False,
    }
    coordinator.data = {"history": [record], "latest": dict(record)}
    saved = []
    async def save():
        saved.append(True)
    coordinator._async_save = save
    coordinator.async_set_updated_data = lambda data: None

    assert await coordinator.async_correct_session_location("session-1", "domestic")
    assert len(saved) == 1
    assert record["location_type"] == "domestic"
    assert record["original_location_type"] == "public"
    assert record["classification_source"] == "manual"
    assert record["location_manually_corrected"] is True
    # Repeating the same correction is idempotent and must not write again.
    assert await coordinator.async_correct_session_location("session-1", "domestic")
    assert len(saved) == 1
    assert not await coordinator.async_correct_session_location("missing", "public")

    active = dict(record, session_id="active", ended_at=None)
    coordinator.data["history"].append(active)
    assert not await coordinator.async_correct_session_location("active", "public")
    with pytest.raises(ValueError):
        await coordinator.async_correct_session_location("session-1", "unknown")


@pytest.mark.asyncio
async def test_public_session_cost_can_be_entered_updated_and_cleared(monkeypatch):
    from datetime import datetime, timezone
    from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator

    coordinator = object.__new__(EVChargeCoordinator)
    record = {
        "session_id": "public-session-1",
        "started_at": "2026-12-24T08:00:00+00:00",
        "ended_at": "2026-12-24T09:00:00+00:00",
        "location_type": "public",
        "public_cost_eur": None,
        "energy_kwh": 18.5,
    }
    coordinator.data = {"history": [record], "latest": dict(record)}
    saved = []
    updated = []
    async def save():
        saved.append(True)
    coordinator._async_save = save
    coordinator.async_set_updated_data = lambda data: updated.append(data)
    monkeypatch.setattr(
        "custom_components.ev_charge_tracker.coordinator.dt_util.utcnow",
        lambda: datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc),
    )

    assert await coordinator.async_set_public_session_cost("public-session-1", 12.75)
    assert record["public_cost_eur"] == pytest.approx(12.75)
    assert record["public_cost_entered_at"] == "2026-12-24T10:00:00+00:00"
    assert coordinator.data["latest"]["public_cost_eur"] == pytest.approx(12.75)
    assert saved == [True]
    assert updated == [coordinator.data]

    # Repeating the same amount is idempotent and does not rewrite storage.
    assert await coordinator.async_set_public_session_cost("public-session-1", 12.75)
    assert saved == [True]

    # Zero is a valid explicitly entered cost, not the same as an unknown cost.
    assert await coordinator.async_set_public_session_cost("public-session-1", 0)
    assert record["public_cost_eur"] == 0.0
    assert len(saved) == 2

    # An empty field clears the amount and its entered timestamp.
    assert await coordinator.async_set_public_session_cost("public-session-1", None)
    assert record["public_cost_eur"] is None
    assert "public_cost_entered_at" not in record
    assert coordinator.data["latest"]["public_cost_eur"] is None
    assert "public_cost_entered_at" not in coordinator.data["latest"]
    assert len(saved) == 3


@pytest.mark.asyncio
async def test_public_session_cost_rejects_invalid_values_and_non_public_or_active_sessions():
    from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator

    coordinator = object.__new__(EVChargeCoordinator)
    public = {
        "session_id": "public",
        "ended_at": "2026-12-24T09:00:00+00:00",
        "location_type": "public",
        "public_cost_eur": None,
    }
    domestic = {
        "session_id": "domestic",
        "ended_at": "2026-12-24T09:00:00+00:00",
        "location_type": "domestic",
    }
    active = {
        "session_id": "active",
        "ended_at": None,
        "location_type": "public",
    }
    coordinator.data = {"history": [public, domestic, active], "latest": dict(public)}
    saved = []
    async def save():
        saved.append(True)
    coordinator._async_save = save
    coordinator.async_set_updated_data = lambda data: None

    for invalid in (-0.01, float("nan"), float("inf"), "not-a-number"):
        with pytest.raises(ValueError):
            await coordinator.async_set_public_session_cost("public", invalid)

    assert not await coordinator.async_set_public_session_cost("missing", 5)
    assert not await coordinator.async_set_public_session_cost("domestic", 5)
    assert not await coordinator.async_set_public_session_cost("active", 5)
    assert saved == []
    assert public["public_cost_eur"] is None


def test_public_ac_metadata_does_not_claim_vehicle_ota_power_as_charger_meter():
    session = public_session_metadata(
        ac_cable_connected=True,
        dc_cable_connected=False,
        started_at="2026-12-24T08:00:00+00:00",
    )
    assert session["charging_type"] == "ac"
    assert session["energy_measurement_point"] is None
    assert session["energy_measurement_point_verified"] is False
    assert session["energy_input_kwh"] is None
    assert session["energy_input_valid"] is False
    assert session["public_energy_valid"] is False
    assert session["energy_input_method"] == "vehicle_side_power_telemetry"


def test_public_ac_finalization_uses_verified_charger_meter_not_vehicle_ota_energy(monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
    from custom_components.ev_charge_tracker.const import (
        CONF_BATTERY_REFERENCE_CAPACITY_KWH,
        CONF_PUBLIC_SOC_ENTITY,
    )

    now = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    fresh_soc_state = SimpleNamespace(
        state="60",
        last_reported=now.replace(hour=9, minute=59),
        last_updated=now.replace(hour=9, minute=59),
        attributes={"unit_of_measurement": "%"},
    )
    coordinator = object.__new__(EVChargeCoordinator)
    coordinator.config = {
        CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0,
        CONF_PUBLIC_SOC_ENTITY: "sensor.public_soc",
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: fresh_soc_state)
    )
    coordinator.data = {
        "session": {
            "started_at": "2026-12-25T09:00:00+00:00",
            "ended_at": None,
            "status": "charging",
            "location_type": "public",
            "charging_type": "ac",
            "soc_start": 40.0,
            "public_energy_kwh": 15.0,
            "public_covered_seconds": 300.0,
            "public_measurement_gaps": [],
            "energy_input_kwh": 20.0,
            "energy_input_valid": True,
            "public_energy_valid": True,
            "energy_input_method": "public_charger_cumulative_counter",
            "energy_measurement_point": "public_ac_output",
            "energy_measurement_point_verified": True,
            "public_meter_last_at": "2026-12-25T09:59:00+00:00",
            "public_meter_reset_detected": False,
        },
        "history": [],
        "latest": None,
    }
    coordinator._public_number = lambda key: 60.0
    monkeypatch.setattr(
        "custom_components.ev_charge_tracker.coordinator.dt_util.utcnow",
        lambda: now,
    )

    coordinator._finalize_public_session()

    record = coordinator.data["latest"]
    result = record["categorized_energy_efficiency"]
    assert record["energy_kwh"] == 15.0  # OTA analytics remain separate.
    assert record["energy_input_kwh"] == 20.0
    assert record["energy_measurement_point"] == "public_ac_output"
    assert record["energy_input_valid"] is True
    assert result["status"] == "available"
    assert result["category"] == "public_ac"
    assert result["input_energy_kwh"] == 20.0
    assert result["battery_energy_kwh"] == 16.0
    assert result["efficiency_pct"] == 80.0


def test_public_ac_finalization_without_charger_meter_keeps_efficiency_unavailable(monkeypatch):
    from datetime import datetime, timezone
    from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
    from custom_components.ev_charge_tracker.const import CONF_BATTERY_REFERENCE_CAPACITY_KWH

    coordinator = object.__new__(EVChargeCoordinator)
    coordinator.config = {CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0}
    coordinator.data = {
        "session": {
            "started_at": "2026-12-25T09:00:00+00:00",
            "ended_at": None,
            "status": "charging",
            "location_type": "public",
            "charging_type": "ac",
            "soc_start": 40.0,
            "public_soc_end": None,
            "public_energy_kwh": 15.0,
            "public_covered_seconds": 300.0,
            "public_measurement_gaps": [],
            "energy_input_kwh": None,
            "energy_input_valid": False,
            "public_energy_valid": False,
            "energy_measurement_point": None,
            "energy_measurement_point_verified": False,
        },
        "history": [],
        "latest": None,
    }
    coordinator._public_number = lambda key: 60.0
    monkeypatch.setattr(
        "custom_components.ev_charge_tracker.coordinator.dt_util.utcnow",
        lambda: datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc),
    )

    coordinator._finalize_public_session()

    result = coordinator.data["latest"]["categorized_energy_efficiency"]
    assert result["status"] == "unknown_measurement_point"
    assert result["efficiency_pct"] is None



def test_public_finalization_preserves_fresh_zero_percent_soc_endpoint(monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
    from custom_components.ev_charge_tracker.const import (
        CONF_BATTERY_REFERENCE_CAPACITY_KWH,
        CONF_PUBLIC_SOC_ENTITY,
    )

    now = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    fresh_soc_state = SimpleNamespace(
        state="0",
        last_reported=now.replace(hour=9, minute=59),
        last_updated=now.replace(hour=9, minute=59),
        attributes={"unit_of_measurement": "%"},
    )
    coordinator = object.__new__(EVChargeCoordinator)
    coordinator.config = {
        CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0,
        CONF_PUBLIC_SOC_ENTITY: "sensor.public_soc",
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: fresh_soc_state)
    )
    coordinator.data = {
        "session": {
            "started_at": "2026-12-25T09:00:00+00:00",
            "ended_at": None,
            "status": "charging",
            "location_type": "public",
            "charging_type": "ac",
            "soc_start": 0.0,
            "public_energy_kwh": 1.0,
            "public_covered_seconds": 60.0,
            "public_measurement_gaps": [],
            "energy_input_kwh": 1.0,
            "energy_input_valid": True,
            "energy_input_method": "public_charger_cumulative_counter",
            "energy_measurement_point": "public_ac_output",
            "energy_measurement_point_verified": True,
            "public_meter_last_at": now.isoformat(),
            "public_meter_reset_detected": False,
        },
        "history": [],
        "latest": None,
    }
    coordinator._public_number = lambda key: 0.0
    monkeypatch.setattr(
        "custom_components.ev_charge_tracker.coordinator.dt_util.utcnow",
        lambda: now,
    )

    coordinator._finalize_public_session()

    record = coordinator.data["latest"]
    assert record["public_soc_end"] == 0.0
    assert record["soc_end"] == 0.0
    assert record["categorized_energy_efficiency"]["status"] != "missing_soc"



def test_public_finalization_rejects_stale_soc_endpoint(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
    from custom_components.ev_charge_tracker.const import (
        CONF_BATTERY_REFERENCE_CAPACITY_KWH,
        CONF_PUBLIC_SOC_ENTITY,
    )

    now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
    stale_state = SimpleNamespace(
        state="60",
        last_reported=now - timedelta(minutes=15),
        last_updated=now - timedelta(minutes=15),
        attributes={"unit_of_measurement": "%"},
    )
    coordinator = object.__new__(EVChargeCoordinator)
    coordinator.config = {
        CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80.0,
        CONF_PUBLIC_SOC_ENTITY: "sensor.public_soc",
    }
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: stale_state)
    )
    coordinator.data = {
        "session": {
            "started_at": "2026-12-25T11:00:00+00:00",
            "ended_at": None,
            "status": "charging",
            "location_type": "public",
            "charging_type": "ac",
            "soc_start": 40.0,
            "public_energy_kwh": 15.0,
            "public_covered_seconds": 300.0,
            "public_measurement_gaps": [],
            "energy_input_kwh": 20.0,
            "energy_input_valid": True,
            "public_energy_valid": True,
            "energy_input_method": "public_charger_cumulative_counter",
            "energy_measurement_point": "public_ac_output",
            "energy_measurement_point_verified": True,
            "public_meter_last_at": now.isoformat(),
            "public_meter_reset_detected": False,
        },
        "history": [],
        "latest": None,
    }
    coordinator._public_number = lambda key: 60.0
    monkeypatch.setattr(
        "custom_components.ev_charge_tracker.coordinator.dt_util.utcnow",
        lambda: now,
    )

    coordinator._finalize_public_session()

    record = coordinator.data["latest"]
    assert record["public_soc_end"] is None
    assert record["soc_end"] is None
    assert record["categorized_energy_efficiency"]["status"] == "missing_soc"
    assert record["categorized_energy_efficiency"]["efficiency_pct"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("location", ["domestic", "public"])
async def test_manual_acdc_classification_preserves_raw_history_and_updates_statistics(location):
    from copy import deepcopy
    from unittest.mock import AsyncMock
    from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
    from custom_components.ev_charge_tracker.charging_analytics import build_charging_analytics
    from custom_components.ev_charge_tracker.const import CONF_BATTERY_REFERENCE_CAPACITY_KWH
    from custom_components.ev_charge_tracker.websocket import websocket_correct_session_charging_type
    from types import SimpleNamespace
    from unittest.mock import Mock, patch

    c = object.__new__(EVChargeCoordinator)
    c.config = {CONF_BATTERY_REFERENCE_CAPACITY_KWH: 80}
    record = {
        "session_id":"fixture", "started_at":"2026-12-29T08:00:00+00:00",
        "ended_at":"2026-12-29T09:00:00+00:00","status":"completed",
        "location_type":location,"charging_type":"unknown","classification_source":"automatic",
        "energy_kwh":30,"energy_input_kwh":30,"energy_valid":True,"energy_input_valid":True,
        "public_receipt_energy_kwh":30,"public_cost_eur":12,"cost":6,"currency":"EUR",
        "cost_status":"complete","priced_energy_kwh":30,
        "soc_start":40,"soc_end":65,
        "energy_measurement_point":"domestic_ac_meter" if location=="domestic" else None,
        "energy_measurement_point_verified":location=="domestic",
        "measurement_quality":"validated" if location=="domestic" else "partial",
        "curve_samples":[{"at":"2026-12-29T08:00:00+00:00","soc_pct":40}],
        "state_durations_seconds":{"charging":3000,"paused":600,"stop":0},
        "state_last_accounted_at":"2026-12-29T09:00:00+00:00",
    }
    original = deepcopy(record)
    c.data={"history":[record],"latest":deepcopy(record)}
    c._async_save=AsyncMock()
    c.async_set_updated_data=Mock()
    conn=Mock()
    conn.user=SimpleNamespace(is_active=True,permissions=SimpleNamespace(check_entity=lambda entity, policy: True))
    hass=SimpleNamespace(data={"ev_charge_tracker":{"profile":c}})
    # Actual WebSocket handler routes to the authorized owning coordinator.
    msg={"id":5,"entry_id":"profile","session_id":"fixture","charging_type":"ac"}
    with patch("custom_components.ev_charge_tracker.websocket.er.async_get",return_value=SimpleNamespace(async_get_entity_id=lambda *args: "sensor.profile_history")):
        await websocket_correct_session_charging_type.__wrapped__(hass,conn,msg)
    conn.send_result.assert_called_once_with(5,{"success":True})
    assert record["charging_type"]=="ac"
    assert record["original_charging_type"]=="unknown"
    assert record["charging_type_classification_source"]=="manual"
    assert record["categorized_energy_efficiency"]["category"]==location+"_ac"
    assert record["categorized_energy_efficiency"]["status"]=="available"
    assert c.data["latest"]["categorized_energy_efficiency"]==record["categorized_energy_efficiency"]
    assert c.data["categorized_energy_efficiency"]==record["categorized_energy_efficiency"]
    c._async_save.assert_awaited_once()
    assert await c.async_correct_session_charging_type("fixture","ac")
    c._async_save.assert_awaited_once()
    first=build_charging_analytics([record])
    assert first["charging_breakdown"][location+"_ac"]["sessions"]==1
    assert await c.async_correct_session_charging_type("fixture","dc")
    assert record["charging_type"]=="dc" and record["original_charging_type"]=="unknown"
    assert record["categorized_energy_efficiency"]["category"]==location+"_dc"
    assert record["categorized_energy_efficiency"]["status"]==("available" if location=="public" else "unknown_measurement_point")
    for key in original:
        if key!="charging_type":
            assert record[key]==original[key], key
    second=build_charging_analytics([record])
    assert second["charging_breakdown"][location+"_ac"]["sessions"]==0
    assert second["charging_breakdown"][location+"_dc"]["sessions"]==1
    assert second["monthly"]["2026-12"]["energy_kwh"]==first["monthly"]["2026-12"]["energy_kwh"]
    assert second["monthly"]["2026-12"]["known_cost"]==first["monthly"]["2026-12"]["known_cost"]
    assert second["monthly"]["2026-12"]["public_cost_eur"]==first["monthly"]["2026-12"]["public_cost_eur"]
    assert await c.async_correct_session_charging_type("fixture","unknown")
    assert record["charging_type"]=="unknown" and record["original_charging_type"]=="unknown"
    assert build_charging_analytics([record])["charging_breakdown"][location+"_unknown"]["sessions"]==1


@pytest.mark.asyncio
async def test_manual_charging_type_rejects_live_unknown_location_duplicates_and_invalid_value():
    from unittest.mock import AsyncMock, Mock
    from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
    c=object.__new__(EVChargeCoordinator)
    c.config={}
    c.async_set_updated_data=Mock()
    c._async_save=AsyncMock()
    rec={"session_id":"one","location_type":"domestic","charging_type":"ac","status":"charging","ended_at":None}
    c.data={"history":[rec],"session":rec}
    assert not await c.async_correct_session_charging_type("one","dc")
    assert not await c.async_correct_session_charging_type("missing","dc")
    rec.update(status="completed",ended_at="2026-12-30T09:00:00Z",location_type="unknown")
    assert not await c.async_correct_session_charging_type("one","dc")
    rec["location_type"]="public"
    assert not await c.async_correct_session_charging_type("one","dc")  # same active identity
    c.data["session"]=None
    c.data["history"].append(dict(rec))
    assert not await c.async_correct_session_charging_type("one","dc")
    with pytest.raises(ValueError):
        await c.async_correct_session_charging_type("one","fast")
    c._async_save.assert_not_awaited()
    assert rec["charging_type"]=="ac"
