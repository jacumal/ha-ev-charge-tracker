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
