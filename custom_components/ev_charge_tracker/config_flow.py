"""Config flow for EV Charge Tracker."""

from __future__ import annotations


import voluptuous as vol
from voluptuous import All, Coerce, Range

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .tariff import default_periods, validate_periods
from .profile_registry import build_profile_identity, find_resource_conflicts

from .const import (
    CONF_CHARGER_NAME,
    CONF_PLUGGED_ENTITY,
    CONF_PARKED_ENTITY,
    CONF_VAMPIRE_DRAIN_ALERT_THRESHOLD,
    CONF_VAMPIRE_DRAIN_ALERT_COOLDOWN_HOURS,
    CONF_CHARGING_ENTITY,
    CONF_ENERGY_ENTITY,
    CONF_DC_ENERGY_ENTITY,
    CONF_DC_ENERGY_MODE,
    CONF_POWER_ENTITY,
    CONF_POWER_SOURCE_MODE,
    CONF_MANUAL_POWER_KW,
    CONF_ENERGY_MODE,
    CONF_FINALIZATION,
    CONF_ODOMETER_ENTITY,
    CONF_ODOMETER_UNIT,
    CONF_PRICE,
    CONF_PRICE_ENTITY,
    CONF_PRICE_MODE,
    CONF_SOC_ENTITY,
    CONF_BATTERY_REFERENCE_CAPACITY_KWH, CONF_BATTERY_CHARGING_EFFICIENCY, CONF_BMS_SOH_ENTITY,
    CONF_SOC_TARGET_ENTITY, CONF_SOC_TARGET, CONF_CHARGING_CONFIRM_ENTITY,
    CONF_RANGE_ENTITY,
    CONF_RANGE_CLTC_ENTITY,
    CONF_CONSUMPTION_TOTAL_ENERGY, CONF_CONSUMPTION_ENERGY_BASIS,
    CONF_CONSUMPTION_SIX_WEEK_AVERAGE,
    CONF_PUBLIC_CHARGING_ENTITY,
    CONF_PUBLIC_POWER_ENTITY,
    CONF_PUBLIC_ENERGY_ENTITY,
    CONF_PUBLIC_ENERGY_MODE,
    CONF_PUBLIC_VOLTAGE_ENTITY,
    CONF_PUBLIC_CURRENT_ENTITY,
    CONF_PUBLIC_AC_CABLE_ENTITY,
    CONF_PUBLIC_DC_CABLE_ENTITY,
    CONF_PUBLIC_SOC_ENTITY,
    CONF_PUBLIC_RANGE_ENTITY,
    CONF_PUBLIC_RANGE_CLTC_ENTITY,
    CONF_PUBLIC_REFRESH_ENABLED, CONF_PUBLIC_REFRESH_INTERVAL_MIN, DEFAULT_PUBLIC_REFRESH_INTERVAL_MIN,
    CONF_VEHICLE_NAME,
    DOMAIN,
    ENERGY_MODE_SESSION,
    ENERGY_MODE_CUMULATIVE,
    POWER_SOURCE_MANUAL,
    POWER_SOURCE_SENSOR,
    POWER_SOURCE_AUTOMATIC,
    FINALIZE_IMMEDIATE,
    FINALIZE_ODOMETER,
    FINALIZE_MANUAL,
    PRICE_MODE_MANUAL,
    PRICE_MODE_SENSOR,
    CONF_TARIFF_PERIODS,
    CONF_TARIFF_COUNT,
    CONF_UNIT_ENERGY, CONF_UNIT_DISTANCE, CONF_UNIT_POWER, CONF_UNIT_VOLTAGE,
    CONF_UNIT_CURRENT, CONF_UNIT_TEMPERATURE, CONF_UNIT_CONSUMPTION, CONF_CURRENCY,
)


class _OptionalEntitySelector(selector.EntitySelector):
    """Entity selector that also accepts an explicit cleared value."""

    def __call__(self, data):
        if data is None or data == "":
            return None
        return super().__call__(data)


class EVChargeTrackerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure one vehicle + charger profile."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return EVChargeTrackerOptionsFlow()

    async def async_step_user(self, user_input=None):
        """Collect entity mappings for one charging profile."""
        errors = {}

        if user_input is not None:
            vehicle_name = user_input[CONF_VEHICLE_NAME].strip()
            charger_name = user_input[CONF_CHARGER_NAME].strip()
            if not vehicle_name or not charger_name:
                errors["base"] = "name_required"
            elif user_input[CONF_PRICE_MODE] == PRICE_MODE_SENSOR and not user_input.get(CONF_PRICE_ENTITY):
                errors["base"] = "price_sensor_required"
            elif user_input.get(CONF_DC_ENERGY_ENTITY) and user_input.get(CONF_DC_ENERGY_ENTITY) == user_input.get(CONF_ENERGY_ENTITY):
                errors["base"] = "dc_energy_source_conflict"
            elif user_input.get(CONF_POWER_SOURCE_MODE, POWER_SOURCE_AUTOMATIC) == POWER_SOURCE_SENSOR and not user_input.get(CONF_POWER_ENTITY):
                errors["base"] = "power_sensor_required"
            elif (
                user_input.get(CONF_FINALIZATION, FINALIZE_ODOMETER) == FINALIZE_ODOMETER
                and (
                    not user_input.get(CONF_ODOMETER_ENTITY)
                    or not user_input.get(CONF_SOC_ENTITY)
                )
            ):
                errors["base"] = "odometer_soc_required"
            else:
                try:
                    identity = build_profile_identity(vehicle_name, charger_name)
                except ValueError:
                    errors["base"] = "name_required"
                else:
                    conflicts = find_resource_conflicts(
                        user_input,
                        (
                            {**entry.data, **entry.options}
                            for entry in self.hass.config_entries.async_entries(DOMAIN)
                        ),
                    )
                    if conflicts:
                        errors["base"] = "resource_conflict"
                    else:
                        await self.async_set_unique_id(
                            f"{identity['vehicle_id']}__{identity['charger_id']}"
                        )
                        self._abort_if_unique_id_configured()
                        return self.async_create_entry(
                            title=f"{vehicle_name} · {charger_name}",
                            data={**user_input, **identity},
                        )

        schema = vol.Schema(
            {
                vol.Required(CONF_VEHICLE_NAME): str,
                vol.Required(CONF_CHARGER_NAME): str,
                vol.Required(CONF_CHARGING_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="binary_sensor")
                ),
                vol.Required(CONF_ENERGY_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional(CONF_DC_ENERGY_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional(CONF_DC_ENERGY_MODE, default=ENERGY_MODE_SESSION): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": ENERGY_MODE_SESSION, "label": "Energía DC de la sesión"},
                            {"value": ENERGY_MODE_CUMULATIVE, "label": "Contador DC acumulativo"},
                        ],
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional(CONF_PLUGGED_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="binary_sensor")
                ),
                vol.Optional(CONF_POWER_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Required(CONF_POWER_SOURCE_MODE, default=POWER_SOURCE_AUTOMATIC): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": POWER_SOURCE_MANUAL, "label": "Manual — usar siempre la potencia introducida"},
                            {"value": POWER_SOURCE_SENSOR, "label": "Sensor — usar exclusivamente la potencia medida"},
                            {"value": POWER_SOURCE_AUTOMATIC, "label": "Automático — aprendizaje con respaldo manual"},
                        ],
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional(CONF_MANUAL_POWER_KW, default=7.4): All(Coerce(float), Range(min=0.1, max=500)),
                vol.Required(CONF_ENERGY_MODE, default=ENERGY_MODE_SESSION): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": ENERGY_MODE_SESSION, "label": "Energía de la sesión (se reinicia en cada carga)"},
                            {"value": ENERGY_MODE_CUMULATIVE, "label": "Contador acumulativo (lectura total que nunca se reinicia)"}
                        ],
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional(CONF_SOC_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional(CONF_SOC_TARGET_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["sensor", "input_number", "number"])
                ),
                vol.Optional(CONF_SOC_TARGET, default=90): All(Coerce(float), Range(min=0, max=100)),
                vol.Optional(CONF_CHARGING_CONFIRM_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="binary_sensor")
                ),
                vol.Optional(CONF_RANGE_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional(CONF_RANGE_CLTC_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional(CONF_ODOMETER_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Optional(CONF_ODOMETER_UNIT, default="km"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": "km", "label": "Kilómetros"},
                            {"value": "mi", "label": "Millas"},
                        ],
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(CONF_PRICE_MODE, default=PRICE_MODE_MANUAL): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": PRICE_MODE_MANUAL, "label": "Precio manual fijo"},
                            {"value": PRICE_MODE_SENSOR, "label": "Precio desde sensor de Home Assistant"},
                        ],
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional(CONF_PRICE, default=0.11): All(Coerce(float), Range(min=0)),
                vol.Optional(CONF_PRICE_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                ),
                vol.Required(CONF_FINALIZATION, default=FINALIZE_ODOMETER): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": FINALIZE_ODOMETER, "label": "Por odómetro — El cargador detecta el fin; el aumento del odómetro confirma el movimiento y consolida la sesión."},
                            {"value": FINALIZE_IMMEDIATE, "label": "Por cargador — Se consolida cuando el cargador comunica que la carga ha finalizado."},
                            {"value": FINALIZE_MANUAL, "label": "Manual — La sesión queda pendiente hasta que el usuario confirma que ha terminado."},
                        ],
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "power_help": "Elige cómo estimar la potencia para la previsión. Manual: valor fijo en kW. Sensor: requiere un sensor instantáneo en W o kW. Automático: aprende de sesiones válidas mediante energía/tiempo y utiliza el valor manual hasta disponer de aprendizaje. La media energía/tiempo es una estimación de sesión y puede incluir pausas.",
                "charging_help": "binary_sensor: on = cargando; off = no cargando. unknown/unavailable no finalizan una sesión.",
                "energy_help": "sensor en kWh o Wh. Debe representar la energía entregada en la sesión actual.",
                "soc_help": "sensor en %. Es opcional; si falta, los datos de batería quedarán pendientes.",
                "odometer_help": "sensor en km o mi. Necesario para finalizar usando el criterio de aumento del odómetro.",
                "price_help": "El precio manual o el sensor único se fija al inicio de cada carga. Para tarifas variables, configura periodos y sus sensores en Tarifas eléctricas; las lecturas no válidas dejan esa energía sin precio.",
            },
        )



class EVChargeTrackerOptionsFlow(config_entries.OptionsFlow):
    """Edit profile mappings and tariff periods without losing session history."""

    def __init__(self):
        self._period_count = 1
        self._period_index = 0
        self._period_drafts = []

    # Every shared source has exactly one editable home. The old all-in-one
    # form remains callable for backward compatibility, but is no longer in
    # the options menu. Modifying one section never clears another section.
    PROFILE_SECTIONS = {
        "charge_detection": (
            CONF_CHARGING_ENTITY, CONF_CHARGING_CONFIRM_ENTITY, CONF_PLUGGED_ENTITY,
            CONF_POWER_ENTITY, CONF_ENERGY_ENTITY, CONF_ENERGY_MODE, CONF_FINALIZATION,
        ),
        "battery_forecast": (
            CONF_SOC_ENTITY, CONF_SOC_TARGET_ENTITY, CONF_SOC_TARGET,
            CONF_POWER_SOURCE_MODE, CONF_MANUAL_POWER_KW,
        ),
        "range_analytics": (CONF_RANGE_ENTITY, CONF_RANGE_CLTC_ENTITY),
        "consumption_analytics": (
            CONF_ODOMETER_ENTITY, CONF_ODOMETER_UNIT, CONF_CONSUMPTION_TOTAL_ENERGY, CONF_CONSUMPTION_ENERGY_BASIS,
            CONF_CONSUMPTION_SIX_WEEK_AVERAGE,
        ),
        "battery_health": (
            CONF_BATTERY_REFERENCE_CAPACITY_KWH, CONF_BATTERY_CHARGING_EFFICIENCY, CONF_BMS_SOH_ENTITY,
            CONF_DC_ENERGY_ENTITY, CONF_DC_ENERGY_MODE,
        ),
        "vampire_drain": (
            CONF_PARKED_ENTITY, CONF_VAMPIRE_DRAIN_ALERT_THRESHOLD,
            CONF_VAMPIRE_DRAIN_ALERT_COOLDOWN_HOURS,
        ),
    }

    async def async_step_init(self, user_input=None):
        """Show sections matching the functional areas of the Lovelace card."""
        if user_input is not None:
            # Accept a previously open selector form during an integration upgrade.
            section = user_input.get("section")
            if section in (*self.PROFILE_SECTIONS, "profile", "public_sensors", "tariffs", "units"):
                return await getattr(self, f"async_step_{section}")()
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "charge_detection", "public_sensors", "battery_forecast", "range_analytics",
                "consumption_analytics", "battery_health", "vampire_drain", "tariffs", "units",
            ],
        )

    async def _async_step_profile_section(self, section, user_input=None):
        """Save only this form's fields, validating shared dependencies."""
        current = {**self.config_entry.data, **self.config_entry.options}
        keys = self.PROFILE_SECTIONS[section]
        full_schema = self._profile_schema(current)
        validators = {marker.schema: (marker, validator)
                      for marker, validator in full_schema.schema.items()}
        schema = vol.Schema({validators[key][0]: validators[key][1] for key in keys})
        errors = {}
        if user_input is not None:
            patch = {key: (None if user_input[key] == "" else user_input[key])
                     for key in keys if key in user_input}
            # HA omits a cleared optional entity picker. Never apply this
            # rule to a selector belonging to a different form.
            for key in keys:
                if isinstance(validators[key][1], _OptionalEntitySelector) and key not in patch:
                    patch[key] = None
            proposed = {**current, **patch}
            if section in ("charge_detection", "battery_health") and (
                proposed.get(CONF_DC_ENERGY_ENTITY)
                and proposed.get(CONF_DC_ENERGY_ENTITY) == proposed.get(CONF_ENERGY_ENTITY)
            ):
                errors["base"] = "dc_energy_source_conflict"
            elif proposed.get(CONF_BMS_SOH_ENTITY) and any(
                key != CONF_BMS_SOH_ENTITY and value == proposed[CONF_BMS_SOH_ENTITY]
                for key, value in proposed.items()
            ):
                errors["base"] = "bms_soh_source_conflict"
            elif section in ("charge_detection", "battery_forecast") and (
                proposed.get(CONF_POWER_SOURCE_MODE, POWER_SOURCE_AUTOMATIC) == POWER_SOURCE_SENSOR
                and not proposed.get(CONF_POWER_ENTITY)
            ):
                errors["base"] = "power_sensor_required"
            elif section in ("charge_detection", "battery_forecast", "consumption_analytics") and (
                proposed.get(CONF_FINALIZATION, FINALIZE_ODOMETER) == FINALIZE_ODOMETER
                and (not proposed.get(CONF_ODOMETER_ENTITY) or not proposed.get(CONF_SOC_ENTITY))
            ):
                errors["base"] = "odometer_soc_required"
            else:
                return self.async_create_entry(
                    title="", data={**self.config_entry.options, **patch}
                )
        return self.async_show_form(step_id=section, data_schema=schema, errors=errors)

    async def async_step_charge_detection(self, user_input=None):
        return await self._async_step_profile_section("charge_detection", user_input)

    async def async_step_battery_forecast(self, user_input=None):
        return await self._async_step_profile_section("battery_forecast", user_input)

    async def async_step_range_analytics(self, user_input=None):
        return await self._async_step_profile_section("range_analytics", user_input)

    async def async_step_consumption_analytics(self, user_input=None):
        return await self._async_step_profile_section("consumption_analytics", user_input)

    async def async_step_battery_health(self, user_input=None):
        return await self._async_step_profile_section("battery_health", user_input)

    async def async_step_vampire_drain(self, user_input=None):
        return await self._async_step_profile_section("vampire_drain", user_input)

    async def async_step_profile(self, user_input=None):
        """Edit sensor mappings and session finalization settings."""
        current = {**self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            # Por odómetro reproduces the original two-phase workflow and
            # therefore cannot be selected without both required vehicle signals.
            if user_input.get(CONF_DC_ENERGY_ENTITY) and user_input.get(CONF_DC_ENERGY_ENTITY) == user_input.get(CONF_ENERGY_ENTITY, current.get(CONF_ENERGY_ENTITY)):
                errors["base"] = "dc_energy_source_conflict"
            elif user_input.get(CONF_BMS_SOH_ENTITY) and any(
                key != CONF_BMS_SOH_ENTITY and value == user_input[CONF_BMS_SOH_ENTITY]
                for key, value in {**current, **user_input}.items()
            ):
                errors["base"] = "bms_soh_source_conflict"
            elif (
                user_input.get(CONF_POWER_SOURCE_MODE, current.get(CONF_POWER_SOURCE_MODE, POWER_SOURCE_AUTOMATIC)) == POWER_SOURCE_SENSOR
                and not user_input.get(CONF_POWER_ENTITY, current.get(CONF_POWER_ENTITY))
            ):
                errors["base"] = "power_sensor_required"
            elif (
                user_input.get(CONF_FINALIZATION, current.get(CONF_FINALIZATION, FINALIZE_ODOMETER)) == FINALIZE_ODOMETER
                and (
                    not user_input.get(CONF_ODOMETER_ENTITY, current.get(CONF_ODOMETER_ENTITY))
                    or not user_input.get(CONF_SOC_ENTITY, current.get(CONF_SOC_ENTITY))
                )
            ):
                errors["base"] = "odometer_soc_required"
            else:
                # Pricing remains managed in the tariff section.
                normalized_input = {
                    key: (None if value == "" else value)
                    for key, value in user_input.items()
                }
                persisted = {**self.config_entry.options, **normalized_input}
                # Odometer and SOC are required only by odometer-based
                # finalization. In charger/manual modes they remain optional
                # and must be clearable like the other optional selectors.
                selected_finalization = normalized_input.get(
                    CONF_FINALIZATION, current.get(CONF_FINALIZATION, FINALIZE_ODOMETER)
                )
                if selected_finalization == FINALIZE_ODOMETER:
                    for key in (CONF_ODOMETER_ENTITY, CONF_SOC_ENTITY):
                        if key not in normalized_input and current.get(key):
                            persisted[key] = current[key]

                # Optional selectors can be omitted from Home Assistant's
                # submitted payload when the user clears them with the X button.
                # Do not restore omitted values from ConfigEntry.data/options:
                # omission is an explicit clear for every optional entity field.
                for key in (
                    CONF_PLUGGED_ENTITY,
                    CONF_PARKED_ENTITY,
                    CONF_DC_ENERGY_ENTITY,
                    CONF_BMS_SOH_ENTITY,
                    CONF_POWER_ENTITY,
                    CONF_SOC_TARGET_ENTITY,
                    CONF_CHARGING_CONFIRM_ENTITY,
                    CONF_RANGE_ENTITY,
                    CONF_RANGE_CLTC_ENTITY,
                    CONF_CONSUMPTION_TOTAL_ENERGY,
                    CONF_CONSUMPTION_SIX_WEEK_AVERAGE,
                    *(
                        (CONF_ODOMETER_ENTITY, CONF_SOC_ENTITY)
                        if selected_finalization != FINALIZE_ODOMETER
                        else ()
                    ),
                ):
                    if key not in normalized_input:
                        persisted[key] = None
                return self.async_create_entry(title="", data=persisted)

        return self.async_show_form(
            step_id="profile", data_schema=self._profile_schema(current), errors=errors
        )

    @staticmethod
    def _profile_schema(current):
        """Build the sensor/behavior form without duplicate electricity pricing."""
        def optional_entity(key, domain):
            """Allow explicit clearing while retaining configured defaults."""
            marker = vol.Optional(key, default=current[key]) if current.get(key) else vol.Optional(key)
            # Keep the selector as the direct voluptuous validator. Wrapping
            # HA selectors in vol.Any prevents the options-flow schema from
            # being serialized by the config-flow API on current HA versions.
            entity_selector = _OptionalEntitySelector(selector.EntitySelectorConfig(domain=domain))
            return marker, entity_selector

        dc_energy_key, dc_energy_selector = optional_entity(CONF_DC_ENERGY_ENTITY, "sensor")
        bms_soh_key, bms_soh_selector = optional_entity(CONF_BMS_SOH_ENTITY, "sensor")
        plugged_key, plugged_selector = optional_entity(CONF_PLUGGED_ENTITY, "binary_sensor")
        parked_key, parked_selector = optional_entity(CONF_PARKED_ENTITY, "binary_sensor")
        power_key, power_selector = optional_entity(CONF_POWER_ENTITY, "sensor")
        soc_key, soc_selector = optional_entity(CONF_SOC_ENTITY, "sensor")
        target_key, target_selector = optional_entity(CONF_SOC_TARGET_ENTITY, ["sensor", "input_number", "number"])
        confirm_key, confirm_selector = optional_entity(CONF_CHARGING_CONFIRM_ENTITY, "binary_sensor")
        range_key, range_selector = optional_entity(CONF_RANGE_ENTITY, "sensor")
        range_cltc_key, range_cltc_selector = optional_entity(CONF_RANGE_CLTC_ENTITY, "sensor")
        consumption_energy_key, consumption_energy_selector = optional_entity(CONF_CONSUMPTION_TOTAL_ENERGY, "sensor")
        consumption_average_key, consumption_average_selector = optional_entity(CONF_CONSUMPTION_SIX_WEEK_AVERAGE, "sensor")
        odometer_key, odometer_selector = optional_entity(CONF_ODOMETER_ENTITY, "sensor")
        return vol.Schema({
            vol.Required(CONF_CHARGING_ENTITY, default=current[CONF_CHARGING_ENTITY]): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="binary_sensor")
            ),
            vol.Required(CONF_ENERGY_ENTITY, default=current[CONF_ENERGY_ENTITY]): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            ),
            dc_energy_key: dc_energy_selector,
            bms_soh_key: bms_soh_selector,
            vol.Optional(CONF_DC_ENERGY_MODE, default=current.get(CONF_DC_ENERGY_MODE, ENERGY_MODE_SESSION)): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": ENERGY_MODE_SESSION, "label": "Energía DC de la sesión"},
                        {"value": ENERGY_MODE_CUMULATIVE, "label": "Contador DC acumulativo"},
                    ],
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
            plugged_key: plugged_selector,
            parked_key: parked_selector,
            power_key: power_selector,
                vol.Required(CONF_POWER_SOURCE_MODE, default=current.get(CONF_POWER_SOURCE_MODE, POWER_SOURCE_AUTOMATIC)): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": POWER_SOURCE_MANUAL, "label": "Manual — usar siempre la potencia introducida"},
                            {"value": POWER_SOURCE_SENSOR, "label": "Sensor — usar exclusivamente la potencia medida"},
                            {"value": POWER_SOURCE_AUTOMATIC, "label": "Automático — aprendizaje con respaldo manual"},
                        ],
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional(CONF_MANUAL_POWER_KW, default=current.get(CONF_MANUAL_POWER_KW, 7.4)): All(Coerce(float), Range(min=0.1, max=500)),
            vol.Required(CONF_ENERGY_MODE, default=current.get(CONF_ENERGY_MODE, ENERGY_MODE_SESSION)): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": ENERGY_MODE_SESSION, "label": "Energía de sesión (se reinicia en cada carga)"},
                        {"value": ENERGY_MODE_CUMULATIVE, "label": "Contador acumulativo"},
                    ],
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
            soc_key: soc_selector,
            target_key: target_selector,
            vol.Optional(CONF_SOC_TARGET, default=current.get(CONF_SOC_TARGET, 90)): All(Coerce(float), Range(min=0, max=100)),
            confirm_key: confirm_selector,
            range_key: range_selector,
            range_cltc_key: range_cltc_selector,
            consumption_energy_key: consumption_energy_selector,
            vol.Optional(CONF_CONSUMPTION_ENERGY_BASIS, default=current.get(CONF_CONSUMPTION_ENERGY_BASIS, "unspecified")): selector.SelectSelector(
                selector.SelectSelectorConfig(options=[
                    {"value": "unspecified", "label": "Sin confirmar · contador acumulado"},
                    {"value": "vehicle", "label": "Consumo del vehículo · energía utilizada"},
                    {"value": "charger", "label": "Energía de recarga · contador del cargador"},
                ], mode=selector.SelectSelectorMode.LIST)
            ),
            consumption_average_key: consumption_average_selector,
            odometer_key: odometer_selector,
            vol.Optional(CONF_BATTERY_REFERENCE_CAPACITY_KWH, default=current.get(CONF_BATTERY_REFERENCE_CAPACITY_KWH, 0)): All(Coerce(float), Range(min=0, max=250)),
            vol.Optional(CONF_BATTERY_CHARGING_EFFICIENCY, default=current.get(CONF_BATTERY_CHARGING_EFFICIENCY, 0.90)): All(Coerce(float), Range(min=0.70, max=1.0)),
            vol.Optional(CONF_VAMPIRE_DRAIN_ALERT_THRESHOLD, default=current.get(CONF_VAMPIRE_DRAIN_ALERT_THRESHOLD, 1.0)): All(Coerce(float), Range(min=0, max=10)),
            vol.Optional(CONF_VAMPIRE_DRAIN_ALERT_COOLDOWN_HOURS, default=current.get(CONF_VAMPIRE_DRAIN_ALERT_COOLDOWN_HOURS, 24)): All(Coerce(int), Range(min=1, max=168)),
            vol.Required(CONF_ODOMETER_UNIT, default=current.get(CONF_ODOMETER_UNIT, "km")): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": "km", "label": "Kilómetros"},
                        {"value": "mi", "label": "Millas"},
                    ],
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
            vol.Required(CONF_FINALIZATION, default=current.get(CONF_FINALIZATION, FINALIZE_ODOMETER)): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": FINALIZE_ODOMETER, "label": "Por odómetro — El cargador detecta el fin; el aumento del odómetro confirma el movimiento y consolida la sesión."},
                        {"value": FINALIZE_IMMEDIATE, "label": "Por cargador — Se consolida cuando el cargador comunica que la carga ha finalizado."},
                        {"value": FINALIZE_MANUAL, "label": "Manual — La sesión queda pendiente hasta que el usuario confirma que ha terminado."}
                    ],
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
        })


    async def async_step_units(self, user_input=None):
        """Configure display units and currency independently of source units."""
        current = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            currency = user_input[CONF_CURRENCY].strip().upper()
            if len(currency) != 3 or not currency.isalpha() or not currency.isascii():
                return self.async_show_form(
                    step_id="units", data_schema=self._units_schema(current),
                    errors={"base": "invalid_currency"},
                )
            user_input[CONF_CURRENCY] = currency
            return self.async_create_entry(
                title="", data={**self.config_entry.options, **user_input}
            )
        return self.async_show_form(step_id="units", data_schema=self._units_schema(current))

    def _units_schema(self, current):
        """Build the international unit preference selector."""
        def choices(values):
            return selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[{"value": value, "label": label} for value, label in values],
                    mode=selector.SelectSelectorMode.LIST,
                )
            )
        return vol.Schema({
            vol.Required(CONF_UNIT_ENERGY, default=current.get(CONF_UNIT_ENERGY, "kWh")): choices([
                ("Wh", "Wh"), ("kWh", "kWh"), ("MWh", "MWh")]),
            vol.Required(CONF_UNIT_DISTANCE, default=current.get(CONF_UNIT_DISTANCE, "km")): choices([
                ("m", "m"), ("km", "km"), ("mi", "mi"), ("ft", "ft")]),
            vol.Required(CONF_UNIT_POWER, default=current.get(CONF_UNIT_POWER, "kW")): choices([
                ("W", "W"), ("kW", "kW"), ("MW", "MW")]),
            vol.Required(CONF_UNIT_VOLTAGE, default=current.get(CONF_UNIT_VOLTAGE, "V")): choices([
                ("mV", "mV"), ("V", "V"), ("kV", "kV")]),
            vol.Required(CONF_UNIT_CURRENT, default=current.get(CONF_UNIT_CURRENT, "A")): choices([
                ("mA", "mA"), ("A", "A"), ("kA", "kA")]),
            vol.Required(CONF_UNIT_TEMPERATURE, default=current.get(CONF_UNIT_TEMPERATURE, "°C")): choices([
                ("°C", "°C"), ("°F", "°F"), ("K", "K")]),
            vol.Required(CONF_UNIT_CONSUMPTION, default=current.get(CONF_UNIT_CONSUMPTION, "kWh/100km")): choices([
                ("kWh/100km", "kWh/100 km"), ("Wh/km", "Wh/km"),
                ("km/kWh", "km/kWh"), ("mi/kWh", "mi/kWh"), ("kWh/100mi", "kWh/100 mi")]),
            vol.Required(CONF_CURRENCY, default=current.get(CONF_CURRENCY, "EUR")): str,
        })

    async def async_step_public_sensors(self, user_input=None):
        """Configure the independent vehicle telemetry used for public sessions."""
        current = {**self.config_entry.data, **self.config_entry.options}
        keys = (
            CONF_PUBLIC_CHARGING_ENTITY,
            CONF_PUBLIC_POWER_ENTITY,
            CONF_PUBLIC_ENERGY_ENTITY,
            CONF_PUBLIC_ENERGY_MODE,
            CONF_PUBLIC_VOLTAGE_ENTITY,
            CONF_PUBLIC_CURRENT_ENTITY,
            CONF_PUBLIC_AC_CABLE_ENTITY,
            CONF_PUBLIC_DC_CABLE_ENTITY,
            CONF_PUBLIC_SOC_ENTITY,
            CONF_PUBLIC_RANGE_ENTITY,
            CONF_PUBLIC_RANGE_CLTC_ENTITY,
        )
        if user_input is not None:
            normalized = {key: (None if value == "" else value) for key, value in user_input.items()}
            persisted = {**self.config_entry.options, **normalized}
            # Omitted optional selectors represent an explicit clear in HA's
            # options-flow payload, matching the existing profile editor.
            for key in keys:
                if key not in normalized:
                    persisted[key] = None
            return self.async_create_entry(title="", data=persisted)

        def optional_entity(key, domain):
            marker = vol.Optional(key, default=current[key]) if current.get(key) else vol.Optional(key)
            return marker, _OptionalEntitySelector(selector.EntitySelectorConfig(filter=[{"domain": domain}]))

        charging_key, charging_selector = optional_entity(CONF_PUBLIC_CHARGING_ENTITY, "binary_sensor")
        power_key, power_selector = optional_entity(CONF_PUBLIC_POWER_ENTITY, "sensor")
        energy_key, energy_selector = optional_entity(CONF_PUBLIC_ENERGY_ENTITY, "sensor")
        voltage_key, voltage_selector = optional_entity(CONF_PUBLIC_VOLTAGE_ENTITY, "sensor")
        current_key, current_selector = optional_entity(CONF_PUBLIC_CURRENT_ENTITY, "sensor")
        ac_key, ac_selector = optional_entity(CONF_PUBLIC_AC_CABLE_ENTITY, "binary_sensor")
        dc_key, dc_selector = optional_entity(CONF_PUBLIC_DC_CABLE_ENTITY, "binary_sensor")
        soc_key, soc_selector = optional_entity(CONF_PUBLIC_SOC_ENTITY, "sensor")
        range_key, range_selector = optional_entity(CONF_PUBLIC_RANGE_ENTITY, "sensor")
        cltc_key, cltc_selector = optional_entity(CONF_PUBLIC_RANGE_CLTC_ENTITY, "sensor")
        schema = vol.Schema({
            charging_key: charging_selector,
            power_key: power_selector,
            energy_key: energy_selector,
            vol.Optional(CONF_PUBLIC_ENERGY_MODE, default=current.get(CONF_PUBLIC_ENERGY_MODE, ENERGY_MODE_SESSION)): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": ENERGY_MODE_SESSION, "label": "Energía de sesión del cargador (se reinicia en cada carga)"},
                        {"value": ENERGY_MODE_CUMULATIVE, "label": "Contador acumulativo del cargador"},
                    ],
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
            voltage_key: voltage_selector,
            current_key: current_selector,
            ac_key: ac_selector,
            dc_key: dc_selector,
            soc_key: soc_selector,
            range_key: range_selector,
            cltc_key: cltc_selector,
            vol.Optional(CONF_PUBLIC_REFRESH_ENABLED, default=current.get(CONF_PUBLIC_REFRESH_ENABLED, False)): selector.BooleanSelector(),
            vol.Optional(CONF_PUBLIC_REFRESH_INTERVAL_MIN, default=current.get(CONF_PUBLIC_REFRESH_INTERVAL_MIN, DEFAULT_PUBLIC_REFRESH_INTERVAL_MIN)): selector.NumberSelector(
                selector.NumberSelectorConfig(min=3,max=15,step=1,mode=selector.NumberSelectorMode.BOX,unit_of_measurement="min")
            ),
        })
        return self.async_show_form(step_id="public_sensors", data_schema=schema)

    async def async_step_tariffs(self, user_input=None):
        """Choose the number of tariff periods."""
        saved = self.config_entry.options.get(
            CONF_TARIFF_PERIODS, self.config_entry.data.get(CONF_TARIFF_PERIODS)
        ) or []
        current_count = len(saved) if saved else 1
        if user_input is not None:
            self._period_count = int(user_input[CONF_TARIFF_COUNT])
            self._period_drafts = self._build_period_drafts(saved, self._period_count)
            self._period_index = 0
            return await self.async_step_periods()
        schema = vol.Schema({
            vol.Required(CONF_TARIFF_COUNT, default=str(current_count)): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": "1", "label": "Un periodo (precio único)"},
                        {"value": "2", "label": "Dos periodos"},
                        {"value": "3", "label": "Tres periodos"},
                    ],
                    mode=selector.SelectSelectorMode.LIST,
                )
            )
        })
        return self.async_show_form(step_id="tariffs", data_schema=schema)

    @staticmethod
    def _build_period_drafts(saved, count):
        """Merge saved settings while refreshing default names when count changes."""
        defaults = default_periods(count)
        count_changed = len(saved) != count
        drafts = []
        for index in range(count):
            draft = {**defaults[index], **saved[index]} if index < len(saved) else defaults[index].copy()
            # "Único" is a valid label only for a one-period tariff. When the
            # user changes the number of periods, apply the matching defaults
            # (Valle/Punta or Valle/Llano/Punta) instead of carrying stale names.
            if count_changed:
                draft["name"] = defaults[index]["name"]
            drafts.append(draft)
        return drafts

    async def async_step_periods(self, user_input=None):
        """Collect schedule details and choose a price source for every period."""
        errors = {}
        if user_input is not None:
            drafts = []
            for index in range(1, self._period_count + 1):
                previous = self._period_drafts[index - 1]
                source = user_input[f"period_{index}_price_source"]
                period = {
                    "name": user_input[f"period_{index}_name"].strip(),
                    "start": user_input[f"period_{index}_start"],
                    "end": user_input[f"period_{index}_end"],
                    "days": [int(day) for day in user_input[f"period_{index}_days"]],
                    "_price_source": source,
                }
                # Retain the inactive source's previous value so switching
                # back later does not destroy the user's previous setting.
                if previous.get("price") is not None:
                    period["price"] = previous["price"]
                if previous.get("price_entity"):
                    period["price_entity"] = previous["price_entity"]
                if previous.get("price_entity_backup"):
                    period["price_entity_backup"] = previous["price_entity_backup"]
                drafts.append(period)
            self._period_drafts = drafts
            self._period_index = 0
            return await self.async_step_period_price()

        return self.async_show_form(
            step_id="periods",
            data_schema=self._period_details_schema(self._period_drafts),
            errors=errors,
        )

    async def async_step_period_price(self, user_input=None):
        """Ask only for the selected source: manual price or price sensor."""
        index = self._period_index
        period = self._period_drafts[index]
        source = period.get("_price_source", "sensor" if period.get("price_entity") else "manual")

        if user_input is not None:
            if source == "manual":
                period["price"] = float(user_input["price"])
                # Keep the previous sensor selection separately so switching
                # back to sensor pricing does not discard the user's choice.
                if period.get("price_entity"):
                    period["price_entity_backup"] = period["price_entity"]
                period.pop("price_entity", None)
            else:
                period["price_entity"] = user_input["price_entity"]
                period["price_entity_backup"] = user_input["price_entity"]
                # Keep a prior manual value hidden for a future source switch,
                # but tariff validation and calculation treat the active sensor as exclusive.
            self._period_drafts[index] = period
            if index + 1 < self._period_count:
                self._period_index += 1
                return await self.async_step_period_price()

            periods = []
            for draft in self._period_drafts:
                saved_period = {key: value for key, value in draft.items() if not key.startswith("_")}
                periods.append(saved_period)
            errors = validate_periods(periods)
            if errors:
                return self.async_show_form(
                    step_id="periods",
                    data_schema=self._period_details_schema(self._period_drafts),
                    errors={"base": "invalid_schedule"},
                    description_placeholders={"schedule_error": " ".join(errors)},
                )
            return self.async_create_entry(
                title="", data={**self.config_entry.options, CONF_TARIFF_PERIODS: periods}
            )

        return self.async_show_form(
            step_id="period_price",
            data_schema=self._period_price_schema(period, source),
            description_placeholders={
                "period_name": period.get("name", f"Periodo {index + 1}"),
                "period_number": str(index + 1),
            },
        )

    def _period_details_schema(self, existing):
        """Build the shared schedule/source form, without showing inactive price fields."""
        day_options = [
            {"value": "0", "label": "Lunes"},
            {"value": "1", "label": "Martes"},
            {"value": "2", "label": "Miércoles"},
            {"value": "3", "label": "Jueves"},
            {"value": "4", "label": "Viernes"},
            {"value": "5", "label": "Sábado"},
            {"value": "6", "label": "Domingo"},
        ]
        schema = {}
        for index in range(1, self._period_count + 1):
            period = existing[index - 1]
            source = period.get(
                "_price_source", "sensor" if period.get("price_entity") else "manual"
            )
            schema[vol.Required(f"period_{index}_name", default=period["name"])] = str
            schema[vol.Required(f"period_{index}_start", default=period["start"])] = str
            schema[vol.Required(f"period_{index}_end", default=period["end"])] = str
            schema[vol.Required(
                f"period_{index}_price_source", default=source
            )] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": "manual", "label": "Manual"},
                        {"value": "sensor", "label": "Sensor"},
                    ],
                    mode=selector.SelectSelectorMode.LIST,
                )
            )
            schema[vol.Required(
                f"period_{index}_days",
                default=[str(day) for day in period.get("days", list(range(7)))],
            )] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=day_options,
                    multiple=True,
                    mode=selector.SelectSelectorMode.LIST,
                )
            )
        return vol.Schema(schema)

    @staticmethod
    def _period_price_schema(period, source):
        """Return a form containing exactly one active price source field."""
        if source == "manual":
            key = (
                vol.Required("price", default=period["price"])
                if period.get("price") is not None
                else vol.Required("price")
            )
            return vol.Schema({key: All(Coerce(float), Range(min=0))})
        key = (
            vol.Required(
                "price_entity",
                default=period.get("price_entity") or period.get("price_entity_backup"),
            )
            if period.get("price_entity") or period.get("price_entity_backup")
            else vol.Required("price_entity")
        )
        return vol.Schema({
            key: selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))
        })
