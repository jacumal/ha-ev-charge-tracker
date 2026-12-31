"""Category-specific Home Assistant efficiency sensor tests."""

from types import SimpleNamespace

from custom_components.ev_charge_tracker.sensor import (
    EVChargeCategoryEfficiencySensor,
    EVChargeCategorizedEfficiencySensor,
    EVChargeCategorizedInputEnergySensor,
)


def _sensor(category, data):
    sensor = object.__new__(EVChargeCategoryEfficiencySensor)
    sensor._category = category
    sensor.coordinator = SimpleNamespace(data=data)
    return sensor


def _record(category, location, charging_type, started_at, efficiency, input_energy, battery_energy):
    return {
        "status": "completed",
        "location_type": location,
        "charging_type": charging_type,
        "started_at": started_at,
        "categorized_energy_efficiency": {
            "status": "available",
            "category": category,
            "efficiency_pct": efficiency,
            "input_energy_kwh": input_energy,
            "battery_energy_kwh": battery_energy,
            "losses_kwh": input_energy - battery_energy,
            "measurement_point": {
                "domestic_ac": "domestic_ac_meter",
                "domestic_dc": "domestic_dc_output",
                "public_ac": "public_ac_output",
                "public_dc": "public_dc_output",
            }[category],
            "measurement_quality": "validated",
            "estimated": True,
        },
    }


def test_category_sensor_exposes_latest_category_efficiency_and_quality_counts():
    history = [
        _record(
            "public_ac", "public", "ac", "2026-12-24T10:00:00+00:00",
            88.0, 25.0, 22.0,
        ),
        _record(
            "domestic_ac", "domestic", "ac", "2026-12-23T10:00:00+00:00",
            90.0, 20.0, 18.0,
        ),
    ]
    sensor = _sensor("public_ac", {"session": None, "latest": history[0], "history": history})

    assert sensor.native_value == 88.0
    attributes = sensor.extra_state_attributes
    assert attributes["category"] == "public_ac"
    assert attributes["input_energy_kwh"] == 25.0
    assert attributes["battery_energy_kwh"] == 22.0
    assert attributes["losses_kwh"] == 3.0
    assert attributes["measurement_point"] == "public_ac_output"
    assert attributes["measurement_quality"] == "validated"
    assert attributes["valid_session_count"] == 1


def test_active_category_sensor_does_not_show_a_previous_session_as_current():
    previous = _record(
        "domestic_ac", "domestic", "ac", "2026-12-23T10:00:00+00:00",
        90.0, 20.0, 18.0,
    )
    active = {
        "status": "charging",
        "location_type": "domestic",
        "charging_type": "ac",
        "started_at": "2026-12-25T10:00:00+00:00",
    }
    sensor = _sensor("domestic_ac", {"session": active, "latest": previous, "history": [previous]})

    assert sensor.native_value is None
    attributes = sensor.extra_state_attributes
    assert attributes["session_status"] == "charging"
    assert attributes["started_at"] == "2026-12-25T10:00:00+00:00"
    assert attributes["efficiency_pct"] is None




def test_each_category_sensor_uses_only_its_matching_active_session():
    category_pairs = (
        ("domestic_ac", "domestic", "ac"),
        ("domestic_dc", "domestic", "dc"),
        ("public_ac", "public", "ac"),
        ("public_dc", "public", "dc"),
    )
    for category, location, charging_type in category_pairs:
        active = {
            "status": "charging",
            "location_type": location,
            "charging_type": charging_type,
            "started_at": "2026-12-26T08:00:00+00:00",
            "session_id": f"active-{category}",
            "categorized_energy_efficiency": {
                "status": "in_progress",
                "category": category,
                "efficiency_pct": 87.5,
                "input_energy_kwh": 12.0,
                "battery_energy_kwh": 10.5,
                "losses_kwh": 1.5,
                "measurement_quality": "validated",
            },
        }
        sensor = _sensor(category, {
            "session": active,
            "latest": _record(
                "domestic_ac", "domestic", "ac",
                "2026-12-20T08:00:00+00:00", 91.0, 20.0, 18.2,
            ),
            "history": [],
        })

        assert sensor.native_value == 87.5
        attributes = sensor.extra_state_attributes
        assert attributes["category"] == category
        assert attributes["session_status"] == "charging"
        assert attributes["session_id"] == f"active-{category}"
        assert attributes["measurement_quality"] == "validated"
        assert attributes["input_energy_kwh"] == 12.0
        assert attributes["battery_energy_kwh"] == 10.5


def test_category_sensor_keeps_last_matching_completed_record_when_other_category_is_active():
    previous = _record(
        "domestic_ac", "domestic", "ac", "2026-12-20T08:00:00+00:00",
        91.0, 20.0, 18.2,
    )
    active_public_dc = {
        "status": "charging",
        "location_type": "public",
        "charging_type": "dc",
        "started_at": "2026-12-26T08:00:00+00:00",
        "session_id": "active-public-dc",
    }
    sensor = _sensor("domestic_ac", {
        "session": active_public_dc,
        "latest": active_public_dc,
        "history": [previous],
    })

    assert sensor.native_value == 91.0
    attributes = sensor.extra_state_attributes
    assert attributes["category"] == "domestic_ac"
    assert attributes["session_status"] == "completed"
    assert attributes["session_id"] == previous["started_at"]


def test_generic_efficiency_sensor_does_not_fall_back_to_previous_session():
    previous = _record(
        "domestic_ac", "domestic", "ac", "2026-12-23T10:00:00+00:00",
        90.0, 20.0, 18.0,
    )
    active = {
        "status": "charging",
        "location_type": "public",
        "charging_type": "dc",
        "started_at": "2026-12-25T10:00:00+00:00",
    }
    data = {
        "session": active,
        "latest": previous,
        "categorized_energy_efficiency": previous["categorized_energy_efficiency"],
        "history": [previous],
    }
    sensor = object.__new__(EVChargeCategorizedEfficiencySensor)
    sensor.coordinator = SimpleNamespace(data=data)

    assert sensor.native_value is None
    assert sensor.extra_state_attributes == {}


def test_categorized_input_energy_sensor_does_not_fall_back_to_previous_session():
    previous = _record(
        "domestic_ac", "domestic", "ac", "2026-12-23T10:00:00+00:00",
        90.0, 20.0, 18.0,
    )
    active = {
        "status": "charging",
        "location_type": "public",
        "charging_type": "dc",
        "started_at": "2026-12-25T10:00:00+00:00",
    }
    data = {
        "session": active,
        "latest": previous,
        "categorized_energy_efficiency": previous["categorized_energy_efficiency"],
        "history": [previous],
    }
    sensor = object.__new__(EVChargeCategorizedInputEnergySensor)
    sensor.coordinator = SimpleNamespace(data=data)

    assert sensor.native_value is None
    assert sensor.extra_state_attributes == {}


def test_domestic_dc_sensor_never_reuses_home_ac_efficiency():
    ac = _record("domestic_ac", "domestic", "ac", "2026-12-30T10:00:00+00:00", 80, 20, 16)
    dc = _record("domestic_dc", "domestic", "dc", "2026-12-29T10:00:00+00:00", 90, 20, 18)
    data = {"session": None, "latest": ac, "history": [ac, dc]}
    assert _sensor("domestic_ac", data).native_value == 80
    sensor = _sensor("domestic_dc", data)
    assert sensor.native_value == 90
    assert sensor.extra_state_attributes["valid_session_count"] == 1
    assert sensor.extra_state_attributes["measurement_point"] == "domestic_dc_output"
