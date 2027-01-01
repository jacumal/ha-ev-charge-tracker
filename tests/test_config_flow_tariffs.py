"""Tests for conditional tariff price forms in the options flow."""

import asyncio
import voluptuous as vol
from homeassistant.helpers import selector

from custom_components.ev_charge_tracker.config_flow import EVChargeTrackerOptionsFlow
from custom_components.ev_charge_tracker.tariff import default_periods


def _field_names(schema):
    return {key.schema for key in schema.schema}


def test_tariff_details_form_selects_a_single_price_source():
    flow = object.__new__(EVChargeTrackerOptionsFlow)
    flow._period_count = 1
    schema = flow._period_details_schema([
        {
            "name": "Valle",
            "start": "00:00",
            "end": "24:00",
            "days": list(range(7)),
            "price": 0.11,
            "price_entity": "sensor.price",
            "_price_source": "sensor",
        }
    ])

    fields = _field_names(schema)
    assert "period_1_price_source" in fields
    assert "period_1_price" not in fields
    assert "period_1_price_entity" not in fields


def test_manual_price_step_shows_only_manual_price_and_keeps_default():
    schema = EVChargeTrackerOptionsFlow._period_price_schema(
        {"price": 0.17, "price_entity": "sensor.old_price"}, "manual"
    )

    assert _field_names(schema) == {"price"}
    key = next(iter(schema.schema))
    assert key.default() == 0.17


def test_sensor_price_step_shows_only_entity_selector_and_keeps_selection():
    schema = EVChargeTrackerOptionsFlow._period_price_schema(
        {"price": 0.17, "price_entity": "sensor.old_price"}, "sensor"
    )

    assert _field_names(schema) == {"price_entity"}
    key = next(iter(schema.schema))
    assert key.default() == "sensor.old_price"


def test_sensor_price_step_requires_entity_when_none_was_saved():
    schema = EVChargeTrackerOptionsFlow._period_price_schema(
        {"price": 0.17}, "sensor"
    )

    assert _field_names(schema) == {"price_entity"}

def test_sensor_price_step_restores_previously_selected_sensor_after_switching():
    schema = EVChargeTrackerOptionsFlow._period_price_schema(
        {"price": 0.17, "price_entity_backup": "sensor.previously_selected"}, "sensor"
    )

    assert _field_names(schema) == {"price_entity"}
    key = next(iter(schema.schema))
    assert key.default() == "sensor.previously_selected"


def test_profile_form_does_not_duplicate_tariff_price_settings():
    schema = EVChargeTrackerOptionsFlow._profile_schema({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
    })

    fields = _field_names(schema)
    assert "price_mode" not in fields
    assert "price_per_kwh" not in fields
    assert "price_entity" not in fields
    assert "charging_entity" in fields
    assert "energy_entity" in fields


def test_changing_from_single_to_two_periods_refreshes_default_names():
    drafts = EVChargeTrackerOptionsFlow._build_period_drafts(
        [{"name": "Único", "start": "00:00", "end": "00:00",
          "price": 0.2, "days": list(range(7))}],
        2,
    )

    assert [period["name"] for period in drafts] == ["Valle", "Punta"]
    assert drafts[0]["price"] == 0.2


def test_changing_to_three_periods_uses_three_period_default_names():
    saved = [
        {"name": "Único", "start": "00:00", "end": "00:00",
         "price": 0.2, "days": list(range(7))}
    ]
    drafts = EVChargeTrackerOptionsFlow._build_period_drafts(saved, 3)

    assert [period["name"] for period in drafts] == ["Valle", "Llano", "Punta"]


def test_same_period_count_preserves_custom_period_names():
    saved = [
        {"name": "Supervalle", "start": "00:00", "end": "08:00",
         "price": 0.1, "days": list(range(7))},
        {"name": "Punta personalizada", "start": "08:00", "end": "00:00",
         "price": 0.3, "days": list(range(7))},
    ]
    drafts = EVChargeTrackerOptionsFlow._build_period_drafts(saved, 2)

    assert [period["name"] for period in drafts] == [
        "Supervalle", "Punta personalizada"
    ]

def test_sensor_edit_preserves_profile_identity_tariffs_and_visual_options():
    from types import SimpleNamespace

    config_entry = SimpleNamespace(
        entry_id="test-entry",
        data={
            "vehicle_id": "leapmotor_c10",
            "charger_id": "garage",
            "vehicle_name": "Leapmotor C10",
            "charger_name": "Garaje",
        },
        options={
            "tariff_periods": [{"name": "Valle", "start": "00:00", "end": "24:00",
                                "days": list(range(7)), "price": 0.11}],
            "visual_model": "C10",
            "visual_port_x": 58,
        },
    )
    class TestOptionsFlow(EVChargeTrackerOptionsFlow):
        @property
        def config_entry(self):
            return config_entry

    flow = TestOptionsFlow()
    flow.async_create_entry = lambda **kwargs: kwargs

    result = asyncio.run(flow.async_step_profile({
        "charging_entity": "binary_sensor.new_charging",
        "energy_entity": "sensor.new_energy",
        "energy_mode": "session",
        "odometer_unit": "km",
        "finalization": "immediate",
    }))

    assert result["data"]["charging_entity"] == "binary_sensor.new_charging"
    assert result["data"]["energy_entity"] == "sensor.new_energy"
    assert result["data"]["tariff_periods"] == config_entry.options["tariff_periods"]
    assert result["data"]["visual_model"] == "C10"
    assert result["data"]["visual_port_x"] == 58
    # Identity belongs to ConfigEntry.data, not the options returned by this flow.
    assert config_entry.data["vehicle_id"] == "leapmotor_c10"
    assert config_entry.data["charger_id"] == "garage"
    assert config_entry.data["vehicle_name"] == "Leapmotor C10"
    assert config_entry.data["charger_name"] == "Garaje"

def test_profile_form_exposes_power_source_and_manual_fallback():
    schema = EVChargeTrackerOptionsFlow._profile_schema({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
        "power_entity": "sensor.charger_power",
        "power_source_mode": "automatic",
        "manual_power_kw": 6.8,
    })

    fields = _field_names(schema)
    assert "power_source_mode" in fields
    assert "manual_power_kw" in fields
    assert "power_entity" in fields
    defaults = {key.schema: key.default() for key in schema.schema if callable(key.default)}
    assert defaults["power_source_mode"] == "automatic"
    assert defaults["manual_power_kw"] == 6.8


def test_sensor_only_power_mode_requires_a_power_sensor():
    from types import SimpleNamespace

    config_entry = SimpleNamespace(
        data={"charging_entity": "binary_sensor.charging", "energy_entity": "sensor.energy"},
        options={},
    )

    class TestOptionsFlow(EVChargeTrackerOptionsFlow):
        @property
        def config_entry(self):
            return config_entry

    flow = TestOptionsFlow()
    result = asyncio.run(flow.async_step_profile({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
        "power_source_mode": "sensor",
        "manual_power_kw": 7.4,
        "energy_mode": "session",
        "odometer_unit": "km",
        "finalization": "immediate",
    }))

    assert result["errors"]["base"] == "power_sensor_required"


def test_optional_profile_entity_selector_accepts_explicit_clear_and_keeps_existing_default():
    schema = EVChargeTrackerOptionsFlow._profile_schema({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
        "plugged_entity": "binary_sensor.plugged",
    })
    marker = next(key for key in schema.schema if key.schema == "plugged_entity")
    validator = schema.schema[marker]

    assert marker.default() == "binary_sensor.plugged"
    # HA selectors must remain the direct schema validator; wrapping one in
    # vol.Any makes current Core fail to serialize the options form.
    assert not isinstance(validator, vol.Any)


def test_profile_options_keep_explicit_none_to_clear_legacy_data_value():
    from types import SimpleNamespace

    config_entry = SimpleNamespace(
        data={
            "charging_entity": "binary_sensor.charging",
            "energy_entity": "sensor.energy",
            "plugged_entity": "binary_sensor.old_plugged",
        },
        options={},
    )

    class TestOptionsFlow(EVChargeTrackerOptionsFlow):
        @property
        def config_entry(self):
            return config_entry

    flow = TestOptionsFlow()
    flow.async_create_entry = lambda **kwargs: kwargs
    result = asyncio.run(flow.async_step_profile({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
        "plugged_entity": None,
        "energy_mode": "session",
        "odometer_unit": "km",
        "finalization": "immediate",
    }))

    assert "plugged_entity" in result["data"]
    assert result["data"]["plugged_entity"] is None



def test_profile_options_include_consumption_history_sources():
    schema = EVChargeTrackerOptionsFlow._profile_schema({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
    })
    fields = _field_names(schema)
    assert {
        "consumption_total_energy",
        "consumption_six_week_average",
    }.issubset(fields)


def test_optional_entity_selector_is_serializable_direct_selector():
    schema = EVChargeTrackerOptionsFlow._profile_schema({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
        "plugged_entity": "binary_sensor.old_plugged",
    })
    marker = next(key for key in schema.schema if key.schema == "plugged_entity")
    assert marker.default() == "binary_sensor.old_plugged"
    assert not isinstance(schema.schema[marker], vol.Any)


def test_profile_options_preserve_optional_sensors_omitted_from_partial_payload():
    from types import SimpleNamespace

    config_entry = SimpleNamespace(
        data={
            "charging_entity": "binary_sensor.charging",
            "energy_entity": "sensor.energy",
            "plugged_entity": "binary_sensor.plugged",
            "charging_confirm_entity": "binary_sensor.leapmotor_charging",
            "consumption_total_energy": "sensor.total_energy",
            "consumption_six_week_average": "sensor.average",
            "odometer_entity": "sensor.odometer",
            "soc_entity": "sensor.soc",
        },
        options={},
    )

    class TestOptionsFlow(EVChargeTrackerOptionsFlow):
        @property
        def config_entry(self):
            return config_entry

    flow = TestOptionsFlow()
    flow.async_create_entry = lambda **kwargs: kwargs
    result = asyncio.run(flow.async_step_profile({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
        "energy_mode": "session",
        "odometer_unit": "km",
        "finalization": "odometer",
    }))

    # Optional selectors omitted by HA after clearing must stay cleared;
    # required/conditionally-required odometer and SOC mappings are preserved.
    for key in ("plugged_entity", "charging_confirm_entity",
                "consumption_total_energy",
                "consumption_six_week_average"):
        assert result["data"][key] is None
    assert result["data"]["odometer_entity"] == config_entry.data["odometer_entity"]
    assert result["data"]["soc_entity"] == config_entry.data["soc_entity"]


def test_profile_options_preserve_current_odometer_and_soc_when_validating_partial_payload():
    from types import SimpleNamespace

    config_entry = SimpleNamespace(
        data={
            "charging_entity": "binary_sensor.charging",
            "energy_entity": "sensor.energy",
            "odometer_entity": "sensor.odometer",
            "soc_entity": "sensor.soc",
        },
        options={},
    )

    class TestOptionsFlow(EVChargeTrackerOptionsFlow):
        @property
        def config_entry(self):
            return config_entry

    flow = TestOptionsFlow()
    flow.async_create_entry = lambda **kwargs: kwargs
    result = asyncio.run(flow.async_step_profile({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
        "energy_mode": "session",
        "odometer_unit": "km",
        "finalization": "odometer",
    }))

    assert "errors" not in result
    assert result["data"]["odometer_entity"] == "sensor.odometer"
    assert result["data"]["soc_entity"] == "sensor.soc"


def test_profile_options_normalize_cleared_optional_sensors_to_none_tombstones():
    from types import SimpleNamespace

    optional_sensors = {
        "plugged_entity": "binary_sensor.old_plugged",
        "range_entity": "sensor.old_range",
        "range_cltc_entity": "sensor.old_cltc_range",
        "consumption_total_energy": "sensor.old_total_energy",
        "consumption_six_week_average": "sensor.old_average",
    }
    config_entry = SimpleNamespace(
        data={"charging_entity": "binary_sensor.charging", "energy_entity": "sensor.energy", **optional_sensors},
        options={},
    )

    class TestOptionsFlow(EVChargeTrackerOptionsFlow):
        @property
        def config_entry(self):
            return config_entry

    flow = TestOptionsFlow()
    flow.async_create_entry = lambda **kwargs: kwargs
    result = asyncio.run(flow.async_step_profile({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
        **{key: "" for key in optional_sensors},
        "energy_mode": "session",
        "odometer_unit": "km",
        "finalization": "immediate",
    }))
    for key in optional_sensors:
        assert result["data"][key] is None


def test_profile_options_schema_simulates_clearing_and_omitting_optional_entity():
    """Exercise the voluptuous schema as HA does before calling the options step."""
    from types import SimpleNamespace

    current = {
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
        "plugged_entity": "binary_sensor.old_plugged",
        "consumption_total_energy": "sensor.old_total",
        "consumption_six_week_average": "sensor.old_average",
        "odometer_entity": "sensor.odometer",
        "soc_entity": "sensor.soc",
        "finalization": "immediate",
    }
    schema = EVChargeTrackerOptionsFlow._profile_schema(current)
    base_payload = {
        "charging_entity": current["charging_entity"],
        "energy_entity": current["energy_entity"],
        "finalization": "immediate",
    }

    # An omitted key in a partial payload receives the configured default.
    # This models preservation when HA submits the existing form value.
    omitted_payload = schema(dict(base_payload))
    assert omitted_payload["plugged_entity"] == "binary_sensor.old_plugged"

    # Clearing the picker must submit an explicit null, which must survive
    # the real voluptuous schema validation (not just a direct method call).
    selector_validator = next(
        schema.schema[key]
        for key in schema.schema
        if getattr(key, "schema", None) == "plugged_entity"
    )
    assert isinstance(selector_validator, selector.EntitySelector)
    assert selector_validator(None) is None
    assert selector_validator("") is None

    clear_payload = schema({**base_payload, "plugged_entity": None})
    assert clear_payload["plugged_entity"] is None

    config_entry = SimpleNamespace(data=current, options={})

    class TestOptionsFlow(EVChargeTrackerOptionsFlow):
        @property
        def config_entry(self):
            return config_entry

    flow = TestOptionsFlow()
    flow.async_create_entry = lambda **kwargs: kwargs
    result = asyncio.run(flow.async_step_profile(clear_payload))

    assert result["data"]["plugged_entity"] is None
    # Other optional sensors omitted from the submitted form retain their
    # validated defaults and are not accidentally erased.
    assert result["data"]["consumption_total_energy"] == "sensor.old_total"
    assert result["data"]["consumption_six_week_average"] == "sensor.old_average"
    assert result["data"]["odometer_entity"] == "sensor.odometer"
    assert result["data"]["soc_entity"] == "sensor.soc"



def test_profile_options_allow_clearing_odometer_and_soc_outside_odometer_finalization():
    from types import SimpleNamespace

    for finalization in ("immediate", "manual"):
        config_entry = SimpleNamespace(
            data={
                "charging_entity": "binary_sensor.charging",
                "energy_entity": "sensor.energy",
                "odometer_entity": "sensor.odometer",
                "soc_entity": "sensor.soc",
                "finalization": finalization,
            },
            options={},
        )

        class TestOptionsFlow(EVChargeTrackerOptionsFlow):
            @property
            def config_entry(self):
                return config_entry

        flow = TestOptionsFlow()
        flow.async_create_entry = lambda **kwargs: kwargs
        result = asyncio.run(flow.async_step_profile({
            "charging_entity": "binary_sensor.charging",
            "energy_entity": "sensor.energy",
            "energy_mode": "session",
            "odometer_unit": "km",
            "finalization": finalization,
        }))

        assert "errors" not in result
        assert result["data"]["odometer_entity"] is None
        assert result["data"]["soc_entity"] is None

def test_profile_form_exposes_dc_energy_mode_parked_and_vampire_drain_settings():
    schema = EVChargeTrackerOptionsFlow._profile_schema({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.ac_energy",
    })

    fields = _field_names(schema)
    assert {
        "dc_energy_entity",
        "dc_energy_mode",
        "parked_entity",
        "vampire_drain_alert_threshold",
        "vampire_drain_alert_cooldown_hours",
    }.issubset(fields)


def test_profile_form_uses_session_dc_energy_as_default_and_preserves_saved_mode():
    from custom_components.ev_charge_tracker.const import ENERGY_MODE_CUMULATIVE

    schema = EVChargeTrackerOptionsFlow._profile_schema({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.ac_energy",
    })
    defaults = {key.schema: key.default() for key in schema.schema if callable(key.default)}
    assert defaults["dc_energy_mode"] == "session"

    saved_schema = EVChargeTrackerOptionsFlow._profile_schema({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.ac_energy",
        "dc_energy_mode": ENERGY_MODE_CUMULATIVE,
    })
    saved_defaults = {key.schema: key.default() for key in saved_schema.schema if callable(key.default)}
    assert saved_defaults["dc_energy_mode"] == ENERGY_MODE_CUMULATIVE


def test_profile_options_reject_using_same_entity_for_ac_and_dc_energy():
    from types import SimpleNamespace

    config_entry = SimpleNamespace(
        data={
            "charging_entity": "binary_sensor.charging",
            "energy_entity": "sensor.shared_energy",
            "finalization": "immediate",
        },
        options={},
    )

    class TestOptionsFlow(EVChargeTrackerOptionsFlow):
        @property
        def config_entry(self):
            return config_entry

    flow = TestOptionsFlow()
    result = asyncio.run(flow.async_step_profile({
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.shared_energy",
        "dc_energy_entity": "sensor.shared_energy",
        "dc_energy_mode": "session",
        "finalization": "immediate",
    }))

    assert result["errors"]["base"] == "dc_energy_source_conflict"



def _section_flow(data=None, options=None):
    """Provide an isolated config entry with representative shared sources."""
    from types import SimpleNamespace
    entry = SimpleNamespace(data={
        "charging_entity": "binary_sensor.charging",
        "energy_entity": "sensor.energy",
        "power_entity": "sensor.power",
        "plugged_entity": "binary_sensor.plugged",
        "soc_entity": "sensor.battery",
        "odometer_entity": "sensor.odometer",
        "range_entity": "sensor.range",
        "range_cltc_entity": "sensor.cltc",
        "finalization": "odometer",
        **(data or {}),
    }, options=dict(options or {}))

    class TestOptionsFlow(EVChargeTrackerOptionsFlow):
        @property
        def config_entry(self):
            return entry

    flow = TestOptionsFlow()
    flow.async_create_entry = lambda **kwargs: kwargs
    return flow, entry


def test_function_sections_are_disjoint_and_cover_all_profile_fields():
    flow, entry = _section_flow()
    full = _field_names(flow._profile_schema(entry.data))
    fields = [key for group in flow.PROFILE_SECTIONS.values() for key in group]
    assert set(fields) == full
    assert len(fields) == len(set(fields))
    for section, keys in flow.PROFILE_SECTIONS.items():
        result = asyncio.run(getattr(flow, "async_step_" + section)())
        assert result["step_id"] == section
        assert _field_names(result["data_schema"]) == set(keys)
    menu = asyncio.run(flow.async_step_init())
    assert set(menu["menu_options"]) == set(flow.PROFILE_SECTIONS) | {"tariffs", "units", "public_sensors"}


def test_group_saves_only_its_fields_and_clears_omitted_optional_source():
    flow, entry = _section_flow(options={
        "parked_entity": "binary_sensor.parked",
        "soc_target": 88,
        "public_charging_entity": "binary_sensor.public",
        "range_cltc_entity": "sensor.saved_cltc",
        "tariff_periods": [{"name": "Custom"}],
    })
    result = asyncio.run(flow.async_step_range_analytics({"range_entity": "sensor.new_range"}))
    assert result["data"] == {
        **entry.options, "range_entity": "sensor.new_range", "range_cltc_entity": None,
    }
    assert entry.data["soc_entity"] == "sensor.battery"
    assert entry.data["odometer_entity"] == "sensor.odometer"


def test_group_cross_dependencies_and_clearing_validation():
    flow, _ = _section_flow(options={"power_source_mode": "sensor"})
    result = asyncio.run(flow.async_step_charge_detection({
        "charging_entity": "binary_sensor.charging", "energy_entity": "sensor.energy",
        "finalization": "odometer", "power_entity": None,
    }))
    assert result["errors"]["base"] == "power_sensor_required"
    result = asyncio.run(flow.async_step_battery_forecast({"soc_entity": None}))
    assert result["errors"]["base"] == "odometer_soc_required"
    result = asyncio.run(flow.async_step_consumption_analytics({"odometer_entity": None}))
    assert result["errors"]["base"] == "odometer_soc_required"
    result = asyncio.run(flow.async_step_battery_health({"dc_energy_entity": "sensor.energy"}))
    assert result["errors"]["base"] == "dc_energy_source_conflict"
    # The current battery-side meter also cannot equal a newly selected AC meter.
    other, _ = _section_flow(options={"dc_energy_entity": "sensor.dc_energy"})
    result = asyncio.run(other.async_step_charge_detection({"energy_entity": "sensor.dc_energy"}))
    assert result["errors"]["base"] == "dc_energy_source_conflict"


def test_group_clear_soc_is_permitted_in_non_odometer_mode():
    flow, _ = _section_flow(options={"finalization": "manual", "soc_entity": "sensor.old_soc"})
    result = asyncio.run(flow.async_step_battery_forecast({"soc_entity": None, "soc_target": 85}))
    assert result["data"]["soc_entity"] is None
    assert result["data"]["soc_target"] == 85
    assert result["data"]["finalization"] == "manual"


def test_soc_target_helper_types_can_be_selected_in_integration():
    flow, _ = _section_flow()
    result = asyncio.run(flow.async_step_battery_forecast())
    schema = result["data_schema"]
    for entity in ("sensor.target", "number.target", "input_number.target"):
        assert schema({"soc_target_entity": entity})["soc_target_entity"] == entity


def test_public_refresh_is_opt_in_and_only_in_public_section():
    flow,entry=_section_flow(options={"public_power_entity":"sensor.public_power","public_soc_entity":"sensor.public_soc"})
    result=asyncio.run(flow.async_step_public_sensors())
    validators={marker.schema:(marker,validator) for marker,validator in result["data_schema"].schema.items()}
    enabled,_=validators["public_refresh_enabled"]
    interval,_=validators["public_refresh_interval_min"]
    assert enabled.default() is False
    assert interval.default()==3
    assert all("public_refresh_enabled" not in keys for keys in flow.PROFILE_SECTIONS.values())
    result=asyncio.run(flow.async_step_public_sensors({"public_power_entity":"sensor.public_power","public_soc_entity":"sensor.public_soc","public_refresh_enabled":True,"public_refresh_interval_min":5}))
    assert result["data"]["public_refresh_enabled"] is True
    assert result["data"]["public_refresh_interval_min"] == 5
    assert result["data"]["public_power_entity"]=="sensor.public_power"
    assert result["data"]["public_soc_entity"]=="sensor.public_soc"


def test_optional_bms_soh_sensor_can_be_set_and_cleared():
    flow, _ = _section_flow(options={"bms_soh_entity": "sensor.old_health"})
    result = asyncio.run(flow.async_step_battery_health())
    assert result["data_schema"]({"bms_soh_entity": "sensor.health"})["bms_soh_entity"] == "sensor.health"
    result = asyncio.run(flow.async_step_battery_health({"bms_soh_entity": "sensor.health"}))
    assert result["data"]["bms_soh_entity"] == "sensor.health"
    result = asyncio.run(flow.async_step_battery_health({}))
    assert result["data"]["bms_soh_entity"] is None
    result = asyncio.run(flow.async_step_battery_health({"bms_soh_entity": "sensor.battery"}))
    assert result["errors"]["base"] == "bms_soh_source_conflict"
