"""Sensors exposed by EV Charge Tracker."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import math

from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EVChargeConfigEntry
from .const import (
    CONF_PARKED_ENTITY, CONF_VEHICLE_NAME, DOMAIN, CONF_UNIT_ENERGY, CONF_CURRENCY, CONF_ENERGY_ENTITY,
    CONF_FINALIZATION,
    CONF_CHARGING_ENTITY, CONF_CHARGING_CONFIRM_ENTITY,
    CONF_SOC_ENTITY, CONF_SOC_TARGET_ENTITY, CONF_ODOMETER_ENTITY, CONF_POWER_ENTITY,
    CONF_PRICE_ENTITY, CONF_RANGE_ENTITY, CONF_RANGE_CLTC_ENTITY, CONF_PLUGGED_ENTITY,
    FORECAST_SOC_FRESH_SECONDS, FORECAST_TARGET_FRESH_SECONDS,
)
from .coordinator import EVChargeCoordinator
from .charging_analytics import build_charging_analytics
from .energy_efficiency import session_reported_energy
from .units import convert_unit
from .session_state import session_duration_summary
from .charging_forecast import confirmed_ac_rate


MAX_FRONTEND_CURVE_SAMPLES = 300


def _telemetry_rate_per_hour(samples: list | None, key: str, max_rate: float) -> float | None:
    """Estimate a positive telemetry slope from a fresh, sufficiently long window."""
    if not isinstance(samples, list):
        return None
    now = dt_util.utcnow()
    points = []
    for sample in samples:
        if not isinstance(sample, dict):
            continue
        try:
            value = float(sample.get(key))
            at_value = (
                sample.get("range_at") if key == "range_km"
                else sample.get("soc_at") or sample.get("at") if key == "soc_pct"
                else sample.get("at")
            )
            at = datetime.fromisoformat(at_value) if isinstance(at_value, str) else None
            if at is None or not math.isfinite(value):
                continue
            if at.tzinfo is None:
                at = at.replace(tzinfo=timezone.utc)
            age = (now - at).total_seconds()
            if age < -60 or age > 1800:
                continue
            points.append((at.timestamp(), value))
        except (TypeError, ValueError, OverflowError):
            continue
    unique_points = {timestamp: value for timestamp, value in points}
    points = sorted(unique_points.items())
    if len(points) < 3 or now.timestamp() - points[-1][0] > 600:
        return None
    points = [point for point in points if points[-1][0] - point[0] <= 1800]
    span = points[-1][0] - points[0][0]
    if len(points) < 3 or span < 300:
        return None
    mean_x = sum(point[0] for point in points) / len(points)
    mean_y = sum(point[1] for point in points) / len(points)
    denominator = sum((point[0] - mean_x) ** 2 for point in points)
    if denominator <= 0:
        return None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in points) / denominator * 3600
    if not math.isfinite(slope) or slope <= 0 or slope > max_rate:
        return None
    return round(slope, 2)


def _session_rate_per_hour(session: dict | None, key: str, domestic_limit: float, public_limit: float) -> float | None:
    """Use genuine public observations from the current uninterrupted charge window."""
    record = session or {}
    samples = record.get("curve_samples")
    if record.get("location_type") != "public":
        # The old rolling slope could join SOC from opposite sides of a
        # pause or count a recycled value at a collection timestamp. Limit
        # it to the latest active interval and real source reports.
        if not isinstance(samples, list):
            return None
        timestamp_key = "soc_at" if key == "soc_pct" else "range_at"
        def observed_at(value):
            if not isinstance(value, str):
                return None
            try:
                parsed = datetime.fromisoformat(value)
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            except ValueError:
                return None
        boundaries = [observed_at(record.get("started_at"))]
        for transition in record.get("state_transitions") or []:
            if isinstance(transition, dict):
                boundaries.append(observed_at(transition.get("at")))
        for point in record.get("learning_power_samples") or []:
            if isinstance(point, dict) and isinstance(point.get("power_kw"), (float, int)) and point["power_kw"] <= 0.05:
                boundaries.append(observed_at(point.get("at")))
        for point in samples:
            if isinstance(point, dict) and isinstance(point.get("power_kw"), (float, int)) and point["power_kw"] <= 0.05:
                boundaries.append(observed_at(point.get("at")))
        boundary = max((value for value in boundaries if value is not None), default=None)
        observations = {}
        for point in samples:
            if not isinstance(point, dict):
                continue
            at = observed_at(point.get(timestamp_key))
            if at is not None and (boundary is None or at >= boundary) and point.get(key) is not None:
                observations[at] = point
        contiguous = []
        last_at = None
        for at, point in sorted(observations.items()):
            if last_at is not None and (at - last_at).total_seconds() > 600:
                contiguous = []
            contiguous.append(point)
            last_at = at
        return _telemetry_rate_per_hour(contiguous, key, domestic_limit)
    segment = record.get("public_curve_segment", 0)
    if not isinstance(samples, list):
        return None
    # Public DC routinely exceeds domestic rate limits. Keep physical outlier
    # guards but use an appropriate wider range, and never bridge pauses or
    # restart boundaries in the slope.
    timestamp_key = "soc_at" if key == "soc_pct" else "range_at"
    current_samples = {}
    def as_utc(value):
        if not isinstance(value, str):
            return None
        try:
            parsed = datetime.fromisoformat(value)
            return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
        except ValueError:
            return None
    segment_start = as_utc(record.get("public_curve_segment_started_at") or record.get("started_at"))
    for sample in samples:
        if not isinstance(sample, dict) or sample.get("public_curve_segment") != segment or sample.get("status") != "charging" or sample.get(key) is None:
            continue
        at = as_utc(sample.get(timestamp_key))
        if at is not None and (segment_start is None or at >= segment_start):
            current_samples[at] = sample
    # A long OTA gap is also a break in the measurement window, not a basis
    # for extrapolating a rate over the disconnected time.
    contiguous = []
    last_at = None
    for at, sample in sorted(current_samples.items()):
        if last_at is not None and (at - last_at).total_seconds() > 600:
            contiguous = []
        contiguous.append(sample)
        last_at = at
    return _telemetry_rate_per_hour(contiguous, key, public_limit)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EVChargeConfigEntry,
    async_add_entities,
) -> None:
    """Set up profile sensors."""
    coordinator: EVChargeCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [
        EVChargeStatusSensor(coordinator, entry),
        EVChargeEnergySensor(coordinator, entry),
        EVChargeCostSensor(coordinator, entry),
        EVChargeSocStartSensor(coordinator, entry),
        EVChargeSocEndSensor(coordinator, entry),
        EVChargeSocIncreaseSensor(coordinator, entry),
        EVChargeDurationSensor(coordinator, entry),
        EVChargeHistorySensor(coordinator, entry),
        EVChargeBatteryHealthSohSensor(coordinator, entry),
        EVChargeBatteryHealthCapacitySensor(coordinator, entry),
        EVChargeBatteryHealthDegradationSensor(coordinator, entry),
        EVChargeBatteryHealthSamplesSensor(coordinator, entry),
        EVChargeBatteryHealthConfidenceSensor(coordinator, entry),
        EVChargeSocRateSensor(coordinator, entry),
        EVChargeVampireDrainSensor(coordinator, entry),
        EVChargeDcEnergySensor(coordinator, entry),
        EVChargeEnergyLossSensor(coordinator, entry),
        EVChargeEfficiencySensor(coordinator, entry),
        EVChargeCategorizedEfficiencySensor(coordinator, entry),
        EVChargeCategorizedInputEnergySensor(coordinator, entry),
        EVChargeCategoryEfficiencySensor(coordinator, entry, "domestic_ac"),
        EVChargeCategoryEfficiencySensor(coordinator, entry, "domestic_dc"),
        EVChargeCategoryEfficiencySensor(coordinator, entry, "public_ac"),
        EVChargeCategoryEfficiencySensor(coordinator, entry, "public_dc"),
    ]
    if coordinator.config.get(CONF_RANGE_ENTITY):
        entities.append(EVChargeRangeRateSensor(coordinator, entry))
    if coordinator.config.get(CONF_SOC_ENTITY) and coordinator.config.get(CONF_RANGE_ENTITY):
        entities.append(EVChargeEstimatedRangeSensor(coordinator, entry, CONF_RANGE_ENTITY, "range_estimated", "Autonomía real estimada"))
    if coordinator.config.get(CONF_SOC_ENTITY) and coordinator.config.get(CONF_RANGE_CLTC_ENTITY):
        entities.append(EVChargeEstimatedRangeSensor(coordinator, entry, CONF_RANGE_CLTC_ENTITY, "range_cltc_estimated", "Autonomía real estimada CLTC"))
    async_add_entities(entities)


class EVChargeBaseSensor(CoordinatorEntity, SensorEntity):
    """Base class for profile sensors."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key, name, icon):
        super().__init__(coordinator)
        self._key = key
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.data[CONF_VEHICLE_NAME],
            manufacturer="EV Charge Tracker",
            model="Charging profile",
        )

    @property
    def native_value(self):
        return self.coordinator.data.get(self._key)


class EVChargeStatusSensor(EVChargeBaseSensor):
    """Current session status."""

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "status", "Estado de carga", "mdi:ev-station")


class EVChargeEnergySensor(EVChargeBaseSensor):
    """Energy delivered by the latest/current session."""

    _attr_suggested_display_precision = 2

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "energy", "Energía de la carga", "mdi:lightning-bolt")
        self._unit = coordinator.config.get(CONF_UNIT_ENERGY, "kWh")
        self._attr_native_unit_of_measurement = self._unit

    @property
    def native_value(self):
        session = self.coordinator.data.get("session")
        latest = self.coordinator.data.get("latest")
        record = session or latest
        if not record:
            return None
        # Preserve the domestic sensor contract; only public session accounting
        # replaces raw telemetry with a verified charger total or ticket.
        value = session_reported_energy(record)[0] if record.get("location_type") == "public" else record.get("energy_kwh")
        return convert_unit(value, "energy", "kWh", self._unit) if value is not None else None

    @property
    def extra_state_attributes(self):
        record = self.coordinator.data.get("session") or self.coordinator.data.get("latest")
        if not record or record.get("location_type") != "public":
            return {}
        return {
            "reported_energy_source": session_reported_energy(record)[1],
            "public_receipt_energy_kwh": record.get("public_receipt_energy_kwh"),
            "vehicle_telemetry_energy_kwh": record.get("energy_kwh") if record.get("energy_valid") is not False else None,
            "vehicle_telemetry_measurement_status": record.get("energy_measurement_status"),
            "estimated_battery_energy_kwh": record.get("public_estimated_battery_energy_kwh"),
            "estimated_battery_energy_at": record.get("public_estimated_battery_energy_at"),
            "estimated_battery_energy_status": record.get("public_estimated_battery_energy_status", "unavailable"),
            "estimate_reference_capacity_kwh": record.get("public_estimate_capacity_kwh"),
            "estimate_source": "soc_delta_reference_capacity",
        }


class EVChargeCostSensor(EVChargeBaseSensor):
    """Cost of latest/current session."""

    _attr_suggested_display_precision = 2

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "cost", "Coste de la carga", "mdi:cash")
        self._attr_native_unit_of_measurement = coordinator.config.get(CONF_CURRENCY, "EUR")

    def _record(self):
        return self.coordinator.data.get("session") or self.coordinator.data.get("latest") or {}

    def _known_cost(self, record):
        buckets = record.get("tariff_breakdown") or {}
        if buckets:
            return round(sum(item.get("cost", 0.0) for item in buckets.values()), 4)
        energy = record.get("energy_kwh")
        price = record.get("price_per_kwh")
        if record.get("energy_valid") and energy is not None and price is not None:
            return round(energy * price, 4)
        return record.get("known_cost")

    @property
    def native_value(self):
        record = self._record()
        if not record:
            return None
        if record.get("status") == "completed":
            return record.get("cost")
        energy = record.get("energy_kwh")
        complete = bool(
            record.get("cost_complete", True)
            and record.get("energy_valid")
            and energy is not None
            and record.get("priced_energy_kwh", 0.0) >= energy - 0.0001
        )
        known_cost = self._known_cost(record)
        return round(known_cost, 2) if complete and known_cost is not None else None

    @property
    def extra_state_attributes(self):
        record = self._record()
        energy = record.get("energy_kwh")
        complete = bool(
            record.get("cost_complete", True)
            and record.get("energy_valid")
            and energy is not None
            and record.get("priced_energy_kwh", 0.0) >= energy - 0.0001
        )
        known_cost = self._known_cost(record)
        if record.get("status") == "completed":
            cost_status = record.get("cost_status", "unknown")
        elif known_cost is not None:
            cost_status = "in_progress" if complete else "partial"
        else:
            cost_status = "unknown"
        return {
            "cost_status": cost_status,
            "known_cost": known_cost,
            "price_per_kwh": record.get("price_per_kwh"),
            "price_source": record.get("price_source"),
            "currency": record.get("currency", self.coordinator.config.get(CONF_CURRENCY, "EUR")),
            "priced_energy_kwh": record.get("priced_energy_kwh", 0.0),
            "unpriced_energy_kwh": record.get("unpriced_energy_kwh", 0.0),
            "cost_complete": complete,
            "tariff_breakdown": record.get("tariff_breakdown", {}),
            "tariff_estimated": record.get("tariff_estimated", False),
            "tariff_allocation_method": record.get("tariff_allocation_method"),
        }


class EVChargeSocRateSensor(EVChargeBaseSensor):
    """Live battery percentage increase per hour during active charging."""

    _attr_native_unit_of_measurement = "%/h"
    _attr_suggested_display_precision = 1
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "soc_rate", "Velocidad de carga · SOC por hora", "mdi:battery-clock")

    @property
    def native_value(self):
        if self.coordinator.data.get("status") != "charging":
            return None
        session = self.coordinator.data.get("session")
        return _session_rate_per_hour(session, "soc_pct", 100.0, 1200.0)


class EVChargeRangeRateSensor(EVChargeBaseSensor):
    """Live vehicle indicated-range increase per hour during active charging."""

    _attr_native_unit_of_measurement = "km/h"
    _attr_suggested_display_precision = 1
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "range_rate", "Velocidad de carga · Autonomía por hora", "mdi:map-marker-distance")

    @property
    def native_value(self):
        if self.coordinator.data.get("status") != "charging":
            return None
        session = self.coordinator.data.get("session")
        return _session_rate_per_hour(session, "range_km", 500.0, 10000.0)


class EVChargeVampireDrainSensor(EVChargeBaseSensor):
    """Conservative battery drain estimate while explicitly parked and unplugged."""

    _attr_native_unit_of_measurement = "kWh/d"
    _attr_suggested_display_precision = 3
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "vampire_drain", "Batería en reposo · Consumo estimado", "mdi:battery-clock-outline")

    @property
    def native_value(self):
        result = self.coordinator.data.get("vampire_drain") or {}
        return result.get("energy_kwh_per_day") if result.get("status") in ("available", "no_detectable_drain") else None

    @property
    def extra_state_attributes(self):
        result = self.coordinator.data.get("vampire_drain") or {}
        config = getattr(self.coordinator, "config", {}) or {}
        data = self.coordinator.data or {}
        return {
            **result,
            "alert_threshold_soc_percent_per_day": config.get("vampire_drain_alert_threshold", 1.0),
            "alert_cooldown_hours": config.get("vampire_drain_alert_cooldown_hours", 24),
            "alert_last_notified": data.get("vampire_drain_alert_last_notified"),
            "description": "Estimación basada en la caída observada del SOC durante un periodo explícitamente aparcado, desconectado y sin carga. La conversión a kWh/día requiere capacidad de batería configurada; no es una lectura directa del BMS y puede incluir temperatura o recalibración.",
        }


class EVChargeSocStartSensor(EVChargeBaseSensor):
    """SOC at session start."""

    _attr_native_unit_of_measurement = "%"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "soc_start", "Batería al inicio", "mdi:battery-arrow-up-outline")

    @property
    def native_value(self):
        record = self.coordinator.data.get("session") or self.coordinator.data.get("latest")
        return record.get("soc_start") if record else None


class EVChargeSocEndSensor(EVChargeBaseSensor):
    """SOC at session end."""

    _attr_native_unit_of_measurement = "%"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "soc_end", "Batería al final", "mdi:battery-check")

    @property
    def native_value(self):
        session = self.coordinator.data.get("session")
        # A live or paused session has no final SOC. The live reading is
        # exposed separately by current_soc; soc_end is reserved for a
        # consolidated completed record.
        if session is not None:
            return None
        latest = self.coordinator.data.get("latest")
        if not latest or latest.get("status") != "completed":
            return None
        return latest.get("soc_end")



class EVChargeSocIncreaseSensor(EVChargeBaseSensor):
    """SOC percentage increase during the charge."""

    _attr_native_unit_of_measurement = "%"
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "soc_increase", "Aumento de batería", "mdi:battery-plus")

    @property
    def native_value(self):
        session = self.coordinator.data.get("session")
        record = session or self.coordinator.data.get("latest")
        if not record or record.get("soc_start") is None:
            return None
        # soc_end is populated only when the session is finalized. While
        # charging, calculate the live delta from the latest observed SOC.
        if session and session.get("location_type") == "public":
            current_soc = session.get("public_live_soc_pct")
        else:
            current_soc = session.get("soc_last") if session else record.get("soc_end")
        if current_soc is None:
            return None
        return round(current_soc - record["soc_start"], 1)


def _duration_minutes(record, now=None):
    """Report effective charge time; preserve labelled elapsed legacy values."""
    seconds = session_duration_summary(record, now=now)["duration_seconds"]
    return None if seconds is None else round(seconds / 60, 1)


class EVChargeDurationSensor(EVChargeBaseSensor):
    """Duration of latest/current charge in minutes."""

    _attr_native_unit_of_measurement = "min"
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "duration", "Duración de la carga", "mdi:timer-outline")

    @property
    def native_value(self):
        record = self.coordinator.data.get("session") or self.coordinator.data.get("latest")
        return _duration_minutes(record, now=dt_util.utcnow())

    @property
    def extra_state_attributes(self):
        record = self.coordinator.data.get("session") or self.coordinator.data.get("latest") or {}
        summary = session_duration_summary(record, now=dt_util.utcnow())
        def minutes(key):
            value = summary[key]
            return None if value is None else round(value / 60, 1)
        return {
            "tiempo_efectivo_min": minutes("effective_duration_seconds"),
            "tiempo_total_min": minutes("session_elapsed_seconds"),
            "tiempo_pausa_min": minutes("paused_duration_seconds"),
            "tiempo_stop_min": minutes("stop_duration_seconds"),
            "duration_basis": summary["duration_basis"],
            "estado_normalizado": record.get("normalized_state", record.get("status")),
            "transiciones": record.get("state_transitions", [])[-20:],
            **({
                "fin_observado": record.get("public_end_observed_at"),
                "desconexion_observada": record.get("public_disconnect_observed_at"),
                "consolidado_en": record.get("completed_at"),
                "demora_consolidacion_min": round(record["public_consolidation_delay_seconds"] / 60, 1)
                if record.get("public_consolidation_delay_seconds") is not None else None,
            } if record.get("location_type") == "public" else {}),
        }


class EVChargeHistorySensor(EVChargeBaseSensor):
    """Persistent history as attributes."""

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "history", "Histórico de cargas", "mdi:history")
        self._profile_entry_id = entry.entry_id

    @property
    def native_value(self):
        return len(self.coordinator.data.get("history", []))

    def _configured_source_diagnostics(self):
        """Describe every configured vehicle/EVSE source without exposing credentials."""
        sources = (
            (CONF_CHARGING_ENTITY, "charging_state", "binary"),
            (CONF_CHARGING_CONFIRM_ENTITY, "vehicle_charging_state", "binary"),
            (CONF_SOC_ENTITY, "battery_soc", "soc"),
            (CONF_SOC_TARGET_ENTITY, "target_soc", "target_soc"),
            (CONF_ENERGY_ENTITY, "energy_counter", "energy"),
            (CONF_POWER_ENTITY, "instantaneous_power", "power"),
            (CONF_ODOMETER_ENTITY, "odometer", "odometer"),
            (CONF_PRICE_ENTITY, "electricity_price", "price"),
            (CONF_RANGE_ENTITY, "vehicle_range", "number"),
            (CONF_RANGE_CLTC_ENTITY, "vehicle_range_cltc", "number"),
            (CONF_PLUGGED_ENTITY, "plugged_state", "binary"),
            (CONF_PARKED_ENTITY, "parked_state", "binary"),
        )
        now = dt_util.utcnow()
        result = {}
        for config_key, role, kind in sources:
            entity_id = self.coordinator.config.get(config_key)
            if not entity_id:
                continue
            state = self.coordinator.hass.states.get(entity_id)
            if state is None:
                status, raw, unit, age = "missing_entity", None, "", None
            else:
                raw = state.state
                unit = str(state.attributes.get("unit_of_measurement") or "")
                updated = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
                age = None if updated is None else max(0, int((now - updated).total_seconds()))
                if raw in ("unknown", "unavailable", "none"):
                    status = "unavailable_state"
                elif kind == "binary":
                    status = "valid" if raw in ("on", "off") else "invalid_state"
                elif kind == "energy":
                    try:
                        convert_unit(float(raw), "energy", unit, "kWh")
                        status = "valid" if float(raw) >= 0 else "invalid_value"
                    except (TypeError, ValueError):
                        status = "invalid_value_or_unit"
                elif kind == "power":
                    try:
                        convert_unit(float(raw), "power", unit, "kW")
                        status = "valid" if float(raw) >= 0 else "invalid_value"
                    except (TypeError, ValueError):
                        status = "invalid_value_or_unit"
                elif kind in ("soc", "target_soc"):
                    try:
                        value = float(raw)
                        accepted_units = ("%",) if kind == "soc" else ("", "%")
                        status = "valid" if 0 <= value <= 100 and unit in accepted_units else "invalid_value_or_unit"
                    except (TypeError, ValueError):
                        status = "invalid_value"
                elif kind == "odometer":
                    try:
                        status = "valid" if float(raw) >= 0 else "invalid_value"
                    except (TypeError, ValueError):
                        status = "invalid_value"
                elif kind == "price":
                    try:
                        status = "valid" if float(raw) >= 0 else "invalid_value"
                    except (TypeError, ValueError):
                        status = "invalid_value"
                else:
                    try:
                        status = "valid" if float(raw) >= 0 else "invalid_value"
                    except (TypeError, ValueError):
                        status = "invalid_value"
                # Odometer values are event-driven and must not be flagged stale
                # just because the parked vehicle has not changed its mileage.
                max_age = {
                    "binary": 300,
                    "energy": 300,
                    "power": 180,
                    "target_soc": FORECAST_TARGET_FRESH_SECONDS,
                    "soc": FORECAST_SOC_FRESH_SECONDS,
                    "price": 600,
                    "number": 600,
                }.get(kind, 600)
                if (status == "valid" and kind != "odometer"
                        and not (kind == "target_soc" and entity_id.startswith("input_number."))
                        and age is not None and age > max_age):
                    status = "stale"
            result[entity_id] = {
                "role": role,
                "status": status,
                "state": raw,
                "unit": unit,
                "age_seconds": age,
            }
        return result

    def _energy_source_diagnostic(self):
        """Expose safe source metadata to diagnose unavailable EVSE energy sensors."""
        entity_id = self.coordinator.config.get(CONF_ENERGY_ENTITY)
        state = self.coordinator.hass.states.get(entity_id) if entity_id else None
        if not entity_id:
            return {"energy_source_status": "not_configured"}
        if state is None:
            return {"energy_source_entity": entity_id, "energy_source_status": "missing_entity"}
        raw = state.state
        unit = str(state.attributes.get("unit_of_measurement") or "")
        updated = getattr(state, "last_reported", None) or state.last_updated
        age = None if updated is None else max(0, int((dt_util.utcnow() - updated).total_seconds()))
        if raw in ("unknown", "unavailable", "none"):
            reason = "unavailable_state"
        elif age is None or age > 600:
            reason = "stale_or_missing_timestamp"
        else:
            try:
                value = float(raw)
                if value < 0:
                    reason = "negative_value"
                else:
                    convert_unit(value, "energy", unit, "kWh")
                    reason = "valid"
            except (TypeError, ValueError):
                reason = "invalid_value_or_unit"
        return {
            "energy_source_entity": entity_id,
            "energy_source_state": raw,
            "energy_source_unit": unit,
            "energy_source_last_updated": updated.isoformat() if updated else None,
            "energy_source_age_seconds": age,
            "energy_source_status": reason,
        }

    def _analytics_timezone(self):
        """Return the configured Home Assistant timezone for calendar buckets."""
        timezone_name = getattr(getattr(self.coordinator.hass, "config", None), "time_zone", None)
        if not timezone_name:
            return None
        try:
            return ZoneInfo(timezone_name)
        except (TypeError, ValueError, ZoneInfoNotFoundError):
            return None

    @property
    def extra_state_attributes(self):
        current = self.coordinator.data.get("session")
        latest = self.coordinator.data.get("latest")
        now = dt_util.utcnow()
        def with_duration(record):
            if not isinstance(record, dict):
                return record
            duration = session_duration_summary(record, now=now)
            rate = confirmed_ac_rate(record, duration["duration_seconds"], duration["duration_basis"]) if record.get("status") == "completed" else None
            return {**record, **duration, "forecast_ac_soc_rate": rate}
        # HA State attributes freeze the outer mapping only. Publishing references
        # to mutable coordinator records causes the old State to change in place;
        # the websocket then omits changed nested attributes from its state diff.
        # Publish detached snapshots so the live linked card gets every update.
        return deepcopy({
            # The history entity identifies the exact profile owning its records.
            # Legacy Lovelace cards may not contain the profile selector metadata.
            "profile_entry_id": getattr(self, "_profile_entry_id", None),
            "sessions": [
                {key: value for key, value in with_duration(record).items() if key != "curve_samples"}
                for record in self.coordinator.data.get("history", [])
                if isinstance(record, dict)
            ],
            "charging_analytics": build_charging_analytics(
                self.coordinator.data.get("history", []),
                local_timezone=self._analytics_timezone(),
            ),
            "vampire_drain": self.coordinator.data.get("vampire_drain", {}),
            "energy_efficiency": self.coordinator.data.get("energy_efficiency", {}),
            "current_session": with_duration(current),
            "latest_session": with_duration(latest),
            "diagnostic": self.coordinator.data.get("diagnostic"),
            "tariff_breakdown": (current or latest or {}).get("tariff_breakdown", {}),
            "tariff_estimated": (current or latest or {}).get("tariff_estimated", False),
            "configured_source_diagnostics": self._configured_source_diagnostics(),
            "forecast_freshness": {"soc_seconds": FORECAST_SOC_FRESH_SECONDS, "target_seconds": FORECAST_TARGET_FRESH_SECONDS},
            "finalization_mode": self.coordinator.config.get(CONF_FINALIZATION),
            "power_source_mode": self.coordinator.config.get("power_source_mode", "automatic"),
            "manual_power_kw": self.coordinator.config.get("manual_power_kw", 7.4),
            **self._energy_source_diagnostic(),
        })


class EVChargeEstimatedRangeSensor(EVChargeBaseSensor):
    """Estimate 100% range from the vehicle range and current battery SOC."""

    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "km"
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator, entry, range_config_key, unique_key, name):
        super().__init__(coordinator, entry, unique_key, name, "mdi:map-marker-distance")
        self._range_config_key = range_config_key

    @property
    def native_value(self):
        """Return a live 100%-SOC range estimate, without persisting duplicate data."""
        soc_entity = self.coordinator.config.get(CONF_SOC_ENTITY)
        range_entity = self.coordinator.config.get(self._range_config_key)
        if not soc_entity or not range_entity:
            return None

        soc_state = self.coordinator.hass.states.get(soc_entity)
        range_state = self.coordinator.hass.states.get(range_entity)
        if soc_state is None or range_state is None:
            return None
        if soc_state.state in ("unknown", "unavailable", "none") or range_state.state in ("unknown", "unavailable", "none"):
            return None

        try:
            soc = float(soc_state.state)
            remaining = float(range_state.state)
            soc_unit = str(soc_state.attributes.get("unit_of_measurement") or "")
            unit = str(range_state.attributes.get("unit_of_measurement") or "")
            if soc_unit != "%":
                return None
            if not math.isfinite(soc) or not math.isfinite(remaining) or not 0 < soc <= 100 or remaining <= 0:
                return None
            remaining_km = convert_unit(remaining, "distance", unit, "km")
            if not math.isfinite(remaining_km) or remaining_km <= 0:
                return None
        except (TypeError, ValueError, OverflowError):
            return None

        estimate = remaining_km / (soc / 100)
        return round(estimate, 0) if math.isfinite(estimate) else None


class EVChargeDcEnergySensor(EVChargeBaseSensor):
    """Energy stored in the traction battery during the session."""

    _attr_native_unit_of_measurement = "kWh"
    _attr_suggested_display_precision = 3

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "energy_dc", "Energía DC almacenada", "mdi:battery-arrow-up")

    @property
    def native_value(self):
        data = self.coordinator.data.get("energy_efficiency") or {}
        return data.get("dc_energy_kwh") if data.get("status") in ("available", "in_progress") else None

    @property
    def extra_state_attributes(self):
        return dict(self.coordinator.data.get("energy_efficiency") or {})


class EVChargeEnergyLossSensor(EVChargeBaseSensor):
    """Calculated energy difference between charger meter and battery storage."""

    _attr_native_unit_of_measurement = "kWh"
    _attr_suggested_display_precision = 3

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "energy_losses", "Pérdidas energéticas calculadas", "mdi:transmission-tower-export")

    @property
    def native_value(self):
        data = self.coordinator.data.get("energy_efficiency") or {}
        return data.get("losses_kwh") if data.get("status") in ("available", "in_progress") else None

    @property
    def extra_state_attributes(self):
        return dict(self.coordinator.data.get("energy_efficiency") or {})


class EVChargeEfficiencySensor(EVChargeBaseSensor):
    """Calculated AC-to-DC charging efficiency."""

    _attr_native_unit_of_measurement = "%"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "energy_efficiency", "Eficiencia de carga AC/DC", "mdi:percent-outline")

    @property
    def native_value(self):
        data = self.coordinator.data.get("energy_efficiency") or {}
        return data.get("efficiency_pct") if data.get("status") in ("available", "in_progress") else None

    @property
    def extra_state_attributes(self):
        return dict(self.coordinator.data.get("energy_efficiency") or {})


class EVChargeCategorizedEfficiencySensor(EVChargeBaseSensor):
    """Category-aware charger-to-battery efficiency."""

    _attr_native_unit_of_measurement = "%"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator, entry):
        super().__init__(
            coordinator, entry, "categorized_energy_efficiency",
            "Eficiencia de carga · Categoría", "mdi:chart-donut"
        )

    def _result(self):
        # While a new session is active, never fall back to the previous
        # completed session's result. The active session remains authoritative
        # even before its first valid efficiency sample is available.
        active = self.coordinator.data.get("session")
        if isinstance(active, dict):
            return active.get("categorized_energy_efficiency") or {}
        return (
            self.coordinator.data.get("categorized_energy_efficiency")
            or (self.coordinator.data.get("latest") or {}).get("categorized_energy_efficiency")
            or {}
        )

    @property
    def native_value(self):
        result = self._result()
        return result.get("efficiency_pct") if result.get("status") in ("available", "in_progress") else None

    @property
    def extra_state_attributes(self):
        return dict(self._result())




class EVChargeCategoryEfficiencySensor(EVChargeBaseSensor):
    """Latest efficiency for one charging category, with aggregate quality metadata."""

    _attr_native_unit_of_measurement = "%"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    _CATEGORY_NAMES = {
        "domestic_ac": "Eficiencia de carga doméstica AC",
        "domestic_dc": "Eficiencia de carga doméstica DC",
        "public_ac": "Eficiencia de carga pública AC",
        "public_dc": "Eficiencia de carga pública DC",
    }
    _ANALYTICS_KEYS = {
        "domestic_ac": "domestic_ac",
        "domestic_dc": "domestic_dc",
        "public_ac": "public_ac",
        "public_dc": "public_dc",
    }

    def __init__(self, coordinator, entry, category):
        if category not in self._CATEGORY_NAMES:
            raise ValueError(f"Unsupported efficiency category: {category}")
        super().__init__(
            coordinator,
            entry,
            f"categorized_efficiency_{category}",
            self._CATEGORY_NAMES[category],
            "mdi:percent-outline",
        )
        self._category = category

    def _record(self):
        candidates = []
        active = self.coordinator.data.get("session")
        if isinstance(active, dict):
            active_category = {
                ("domestic", "ac"): "domestic_ac",
                ("domestic", "dc"): "domestic_dc",
                ("public", "ac"): "public_ac",
                ("public", "dc"): "public_dc",
            }.get((active.get("location_type"), active.get("charging_type")))
            if active_category == self._category:
                return active
        candidates.extend(
            record for record in self.coordinator.data.get("history", [])
            if isinstance(record, dict)
        )
        latest = self.coordinator.data.get("latest")
        if isinstance(latest, dict):
            candidates.append(latest)
        for record in candidates:
            result = record.get("categorized_energy_efficiency")
            if isinstance(result, dict) and result.get("category") == self._category:
                return record
        return {}

    def _result(self):
        record = self._record()
        result = record.get("categorized_energy_efficiency")
        if isinstance(result, dict) and result.get("category") == self._category:
            return result
        return {}

    def _category_stats(self):
        history = self.coordinator.data.get("history", [])
        analytics = build_charging_analytics(history)
        breakdown = analytics.get("charging_breakdown", {})
        return breakdown.get(self._ANALYTICS_KEYS[self._category], {})

    @property
    def native_value(self):
        result = self._result()
        return (
            result.get("efficiency_pct")
            if result.get("status") in ("available", "in_progress")
            else None
        )

    @property
    def extra_state_attributes(self):
        record = self._record()
        result = self._result()
        stats = self._category_stats()
        return {
            **result,
            "efficiency_pct": result.get("efficiency_pct"),
            "input_energy_kwh": result.get("input_energy_kwh"),
            "battery_energy_kwh": result.get("battery_energy_kwh"),
            "losses_kwh": result.get("losses_kwh"),
            "category": self._category,
            "session_status": record.get("status"),
            "session_id": record.get("session_id") or record.get("started_at"),
            "started_at": record.get("started_at"),
            "valid_session_count": stats.get("efficiency_weighted_sessions", 0),
            "sessions_with_efficiency": stats.get("efficiency_sessions", 0),
            "sessions_without_energy_pair": stats.get("efficiency_sessions_without_energy_pair", 0),
        }


class EVChargeCategorizedInputEnergySensor(EVChargeBaseSensor):
    """Measured charger-side input energy used by categorized efficiency."""

    _attr_native_unit_of_measurement = "kWh"
    _attr_suggested_display_precision = 3

    def __init__(self, coordinator, entry):
        super().__init__(
            coordinator, entry, "categorized_input_energy",
            "Energía de entrada medida · Categoría", "mdi:meter-electric"
        )

    def _result(self):
        # While a new session is active, never fall back to the previous
        # completed session's result. The active session remains authoritative
        # even before its first valid efficiency sample is available.
        active = self.coordinator.data.get("session")
        if isinstance(active, dict):
            return active.get("categorized_energy_efficiency") or {}
        return (
            self.coordinator.data.get("categorized_energy_efficiency")
            or (self.coordinator.data.get("latest") or {}).get("categorized_energy_efficiency")
            or {}
        )

    @property
    def native_value(self):
        result = self._result()
        return result.get("input_energy_kwh") if result.get("status") in ("available", "in_progress") else None

    @property
    def extra_state_attributes(self):
        return dict(self._result())


class EVChargeBatteryHealthSohSensor(EVChargeBaseSensor):
    """Estimated battery state of health; withheld until enough valid sessions exist."""
    _attr_native_unit_of_measurement = "%"
    _attr_suggested_display_precision = 1
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "battery_health_soh", "Salud de batería · SOH estimado", "mdi:battery-heart-variant")

    @property
    def native_value(self):
        return (self.coordinator.data.get("battery_health") or {}).get("soh")

    @property
    def extra_state_attributes(self):
        health = self.coordinator.data.get("battery_health") or {}
        return {
            **{key: value for key, value in health.items() if key != "soh"},
            "description": "SoH comunicado por el BMS si se configura; en otro caso, estimación con incertidumbre respecto a la capacidad útil nominal.",
        }


class EVChargeBatteryHealthCapacitySensor(EVChargeBaseSensor):
    """Estimated usable battery capacity."""
    _attr_native_unit_of_measurement = "kWh"
    _attr_suggested_display_precision = 2
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "battery_health_capacity", "Salud de batería · Capacidad estimada", "mdi:battery-sync-outline")

    @property
    def native_value(self):
        return (self.coordinator.data.get("battery_health") or {}).get("capacity_kwh")

    @property
    def extra_state_attributes(self):
        health = self.coordinator.data.get("battery_health") or {}
        return {
            "description": "Capacidad útil derivada del método disponible, sin confundir una hipótesis de eficiencia con una medición.",
            "method": health.get("method"),
            "capacity_range_kwh": health.get("capacity_range_kwh"),
            "reference_capacity_kwh": health.get("reference_capacity_kwh"),
            "capacity_above_reference": health.get("capacity_above_reference", False),
            "total_sessions": health.get("total_sessions", 0),
        }


class EVChargeBatteryHealthDegradationSensor(EVChargeBaseSensor):
    """Estimated capacity loss against the configured reference."""
    _attr_native_unit_of_measurement = "kWh"
    _attr_suggested_display_precision = 2
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "battery_health_degradation", "Salud de batería · Pérdida estimada", "mdi:battery-minus-outline")

    @property
    def native_value(self):
        return (self.coordinator.data.get("battery_health") or {}).get("degradation_kwh")

    @property
    def extra_state_attributes(self):
        health = self.coordinator.data.get("battery_health") or {}
        return {
            "description": "Diferencia orientativa respecto a la capacidad nominal; no demuestra degradación cuando depende de una hipótesis.",
            "nominal_within_range": health.get("nominal_within_range"),
            "reference_capacity_kwh": health.get("reference_capacity_kwh"),
            "estimated_capacity_kwh": health.get("capacity_kwh"),
        }


class EVChargeBatteryHealthSamplesSensor(EVChargeBaseSensor):
    """Number of valid completed charging sessions used by the estimate."""
    _attr_native_unit_of_measurement = "sesiones"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "battery_health_samples", "Salud de batería · Sesiones válidas", "mdi:counter")

    @property
    def native_value(self):
        return (self.coordinator.data.get("battery_health") or {}).get("samples", 0)

    @property
    def extra_state_attributes(self):
        health = self.coordinator.data.get("battery_health") or {}
        return {
            "description": "Número de sesiones completas que han superado los filtros de validez y se usan en la estimación.",
            "total_sessions": health.get("total_sessions", 0),
            "rejected_sessions": health.get("rejected_sessions", {}),
        }


class EVChargeBatteryHealthConfidenceSensor(EVChargeBaseSensor):
    """Confidence label for the battery-health estimate."""

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry, "battery_health_confidence", "Salud de batería · Confianza", "mdi:shield-check-outline")

    @property
    def native_value(self):
        return (self.coordinator.data.get("battery_health") or {}).get("confidence", "insufficient")

    @property
    def extra_state_attributes(self):
        return {
            "description": "Confianza según método, dispersión, número y separación temporal de muestras; una hipótesis de eficiencia nunca obtiene confianza alta.",
            "valid_sessions": (self.coordinator.data.get("battery_health") or {}).get("samples", 0),
        }
