"""Constants for EV Charge Tracker."""

from datetime import timedelta

DOMAIN = "ev_charge_tracker"
PLATFORMS = ["sensor", "button"]

CONF_VEHICLE_NAME = "vehicle_name"
CONF_CHARGER_NAME = "charger_name"
CONF_PLUGGED_ENTITY = "plugged_entity"
CONF_PARKED_ENTITY = "parked_entity"
CONF_VAMPIRE_DRAIN_ALERT_THRESHOLD = "vampire_drain_alert_threshold"
CONF_VAMPIRE_DRAIN_ALERT_COOLDOWN_HOURS = "vampire_drain_alert_cooldown_hours"
CONF_CHARGING_ENTITY = "charging_entity"
CONF_ENERGY_ENTITY = "energy_entity"
CONF_DC_ENERGY_ENTITY = "dc_energy_entity"
CONF_DC_ENERGY_MODE = "dc_energy_mode"
CONF_POWER_ENTITY = "power_entity"
CONF_POWER_SOURCE_MODE = "power_source_mode"
CONF_MANUAL_POWER_KW = "manual_power_kw"
CONF_ENERGY_MODE = "energy_mode"
CONF_SOC_ENTITY = "soc_entity"
CONF_BATTERY_REFERENCE_CAPACITY_KWH = "battery_reference_capacity_kwh"
CONF_BATTERY_CHARGING_EFFICIENCY = "battery_charging_efficiency"
CONF_BMS_SOH_ENTITY = "bms_soh_entity"
CONF_SOC_TARGET_ENTITY = "soc_target_entity"
CONF_SOC_TARGET = "soc_target"
CONF_CHARGING_CONFIRM_ENTITY = "charging_confirm_entity"
CONF_RANGE_ENTITY = "range_entity"
CONF_RANGE_CLTC_ENTITY = "range_cltc_entity"
CONF_CONSUMPTION_TOTAL_ENERGY = "consumption_total_energy"
CONF_CONSUMPTION_ENERGY_BASIS = "consumption_energy_basis"
CONF_CONSUMPTION_SIX_WEEK_AVERAGE = "consumption_six_week_average"
CONF_ODOMETER_ENTITY = "odometer_entity"
CONF_ODOMETER_UNIT = "odometer_unit"
CONF_PRICE = "price_per_kwh"
CONF_PRICE_MODE = "price_mode"
CONF_PRICE_ENTITY = "price_entity"
CONF_FINALIZATION = "finalization"
CONF_TARIFF_PERIODS = "tariff_periods"
CONF_TARIFF_COUNT = "tariff_period_count"
CONF_TARIFF_ENABLED = "tariff_enabled"

ENERGY_MODE_SESSION = "session"
ENERGY_MODE_CUMULATIVE = "cumulative"
POWER_SOURCE_MANUAL = "manual"
POWER_SOURCE_SENSOR = "sensor"
POWER_SOURCE_AUTOMATIC = "automatic"
PRICE_MODE_MANUAL = "manual"
PRICE_MODE_SENSOR = "sensor"
FINALIZE_ODOMETER = "odometer"
FINALIZE_IMMEDIATE = "immediate"
FINALIZE_MANUAL = "manual"

STORAGE_VERSION = 1
UPDATE_INTERVAL = timedelta(seconds=15)

# Maximum cadence for power telemetry retained during an active session.
POWER_SAMPLE_INTERVAL_SECONDS = 10

DEFAULT_PRICE = 0.0
MAX_HISTORY = 500
MAX_PRICE_SEGMENTS = 100

# User-selected display units. Internal calculations remain canonical.
CONF_UNIT_ENERGY = "unit_energy"
CONF_UNIT_DISTANCE = "unit_distance"
CONF_UNIT_POWER = "unit_power"
CONF_UNIT_VOLTAGE = "unit_voltage"
CONF_UNIT_CURRENT = "unit_current"
CONF_UNIT_TEMPERATURE = "unit_temperature"
CONF_UNIT_CONSUMPTION = "unit_consumption"
CONF_CURRENCY = "currency"

# Independent telemetry mappings for public charging sessions.
CONF_PUBLIC_CHARGING_ENTITY = "public_charging_entity"
CONF_PUBLIC_POWER_ENTITY = "public_power_entity"
CONF_PUBLIC_ENERGY_ENTITY = "public_energy_entity"
CONF_PUBLIC_ENERGY_MODE = "public_energy_mode"
CONF_PUBLIC_VOLTAGE_ENTITY = "public_voltage_entity"
CONF_PUBLIC_CURRENT_ENTITY = "public_current_entity"
CONF_PUBLIC_AC_CABLE_ENTITY = "public_ac_cable_entity"
CONF_PUBLIC_DC_CABLE_ENTITY = "public_dc_cable_entity"
CONF_PUBLIC_SOC_ENTITY = "public_soc_entity"
CONF_PUBLIC_RANGE_ENTITY = "public_range_entity"
CONF_PUBLIC_RANGE_CLTC_ENTITY = "public_range_cltc_entity"
CONF_PUBLIC_REFRESH_ENABLED = "public_refresh_enabled"
CONF_PUBLIC_REFRESH_INTERVAL_MIN = "public_refresh_interval_min"
DEFAULT_PUBLIC_REFRESH_INTERVAL_MIN = 3


# Recency sets confidence, not whether an old numeric value can be displayed.
FORECAST_SOC_FRESH_SECONDS = 600
FORECAST_TARGET_FRESH_SECONDS = 300
