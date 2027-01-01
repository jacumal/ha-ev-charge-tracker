"""Session coordinator and persistent state machine."""

from __future__ import annotations

from copy import deepcopy
import asyncio
from datetime import datetime, timedelta, timezone
from homeassistant.util import dt as dt_util
import logging

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .tariff import allocate_energy_by_time, validate_periods
from .power import allocate_energy_by_power, allocate_energy_by_dynamic_price, confirmed_inactive_intervals
from .units import convert_unit, normalize_currency_code
from .battery_health import estimate_battery_health
from .energy_efficiency import calculate_session_efficiency, calculate_categorized_session_efficiency
from .public_energy_meter import capture_public_meter_reading, finalize_public_meter_measurement
from .charging_classification import (
    classify_charging_type,
    classify_environment,
    normalize_connection_state,
)
from .public_session import (
    public_session_metadata,
    public_start_is_confirmed,
    public_stop_is_confirmed,
    public_stop_is_stable,
)
from .session_state import normalize_session_state, session_duration_summary
from .charging_forecast import measured_power_average, observed_dc_bands, MAX_POWER_KW
from .public_charging import (
    add_public_power_sample,
    estimate_public_battery_gain_kwh,
    mark_public_power_discontinuity,
    public_energy_quality,
    observed_public_end,
    update_public_end_observation,
)

from .const import (
    CONF_CHARGING_ENTITY,
    CONF_PLUGGED_ENTITY,
    CONF_PARKED_ENTITY,
    CONF_VAMPIRE_DRAIN_ALERT_THRESHOLD,
    CONF_VAMPIRE_DRAIN_ALERT_COOLDOWN_HOURS,
    CONF_DC_ENERGY_ENTITY,
    CONF_DC_ENERGY_MODE,
    CONF_ENERGY_ENTITY,
    CONF_ENERGY_MODE,
    CONF_FINALIZATION,
    CONF_ODOMETER_ENTITY,
    CONF_ODOMETER_UNIT,
    CONF_PRICE,
    CONF_PRICE_ENTITY,
    CONF_POWER_ENTITY,
    CONF_POWER_SOURCE_MODE,
    POWER_SOURCE_AUTOMATIC,
    CONF_PRICE_MODE,
    CONF_SOC_ENTITY,
    CONF_BATTERY_REFERENCE_CAPACITY_KWH, CONF_BATTERY_CHARGING_EFFICIENCY, CONF_BMS_SOH_ENTITY,
    CONF_SOC_TARGET_ENTITY, CONF_SOC_TARGET, CONF_CHARGING_CONFIRM_ENTITY,
    CONF_RANGE_ENTITY, CONF_RANGE_CLTC_ENTITY,
    DOMAIN,
    ENERGY_MODE_CUMULATIVE, ENERGY_MODE_SESSION,
    FINALIZE_IMMEDIATE,
    FINALIZE_ODOMETER,
    FINALIZE_MANUAL,
    MAX_HISTORY,
    MAX_PRICE_SEGMENTS,
    PRICE_MODE_SENSOR,
    CONF_CURRENCY,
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
    STORAGE_VERSION,
    UPDATE_INTERVAL,
    POWER_SAMPLE_INTERVAL_SECONDS,
    FORECAST_SOC_FRESH_SECONDS, FORECAST_TARGET_FRESH_SECONDS,
)

_LOGGER = logging.getLogger(__name__)


def _number(value: str | None) -> float | None:
    """Parse a finite numeric state."""
    if value in (None, "", "unknown", "unavailable", "none"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def _valid_soc(value: float | None) -> bool:
    """Return whether a parsed SOC is a valid percentage, including 0%."""
    return value is not None and 0 <= value <= 100


def _soc_from_state(state) -> float | None:
    """Parse a Home Assistant SOC state, requiring percentage units and 0–100."""
    if state is None or state.state in ("unknown", "unavailable", "none"):
        return None
    if (state.attributes.get("unit_of_measurement") or "").strip() != "%":
        return None
    value = _number(state.state)
    return value if _valid_soc(value) else None


def _normalize_energy(value: str | float | None, unit: str) -> float | None:
    """Normalize a valid Wh/kWh sensor reading to kWh."""
    number = _number(str(value)) if value is not None else None
    if number is None or number < 0:
        return None
    try:
        return convert_unit(number, "energy", unit, "kWh")
    except ValueError:
        return None


def _energy_delta(previous: float | None, current: float) -> float | None:
    """Return a non-negative counter increase; None signals a reset/new baseline."""
    if previous is None or current < previous:
        return None
    return current - previous


def _state_is_fresh(state, now: datetime, max_age_seconds: int = 600) -> bool:
    """Return whether a Home Assistant state has a recent observation timestamp."""
    if state is None or state.state in ("unknown", "unavailable"):
        return False
    # last_reported is refreshed even when an entity reports the same value.
    # last_updated alone can incorrectly make a stable EVSE counter look stale.
    updated = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
    if updated is None:
        return False
    age = (now - updated).total_seconds()
    return 0 <= age <= max_age_seconds


# Session curve storage is bounded without dropping the beginning of a long charge.
# Limit compaction to occasional batches; retain recent samples at full resolution.
_CURVE_LIMIT = 1500


def _compact_curve(samples: list) -> list:
    if len(samples) <= _CURVE_LIMIT:
        return samples
    recent = samples[-300:]
    older = samples[:-300]
    stride = max(8, (len(older) + 149) // 150)
    selected = []
    for offset in range(0, len(older), stride):
        bucket = older[offset:offset + stride]
        indices = {0, len(bucket) - 1}
        # Preserve local power extremes (especially zero-power pauses), SOC
        # extremes and energy endpoints using original, not synthetic samples.
        for field in ("power_kw", "soc_pct", "energy_kwh"):
            valid = [(i, _number(point.get(field))) for i, point in enumerate(bucket) if isinstance(point, dict)]
            valid = [(i, value) for i, value in valid if value is not None]
            if valid:
                indices.add(min(valid, key=lambda pair: pair[1])[0])
                indices.add(max(valid, key=lambda pair: pair[1])[0])
        selected.extend(bucket[i] for i in sorted(indices))
    return selected + recent


def _timestamp(value):
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _domestic_transfer_end_soc_evidence(record: dict, capacity) -> tuple[datetime, datetime] | None:
    """Corroborate an already observed final SOC at the last actual transfer stop.

    A long connected pause is not a new charging interval. Require a recorded
    charging-to-pause edge, measured zero power, and a real matching SOC
    report near that edge (including bounded delayed vehicle telemetry).
    Never use a target, a reconstructed clock, or a reading after unplugging.
    """
    if record.get("location_type") != "domestic":
        return None
    started, ended = _timestamp(record.get("started_at")), _timestamp(record.get("ended_at"))
    soc = _number(record.get("soc_end"))
    initial = _number(record.get("soc_start"))
    energy = _number(record.get("energy_kwh"))
    capacity = _number(capacity)
    if (not started or not ended or ended <= started or not _valid_soc(soc)
            or not _valid_soc(initial) or soc <= initial
            or not record.get("energy_valid") or not energy or energy <= 0
            or not capacity or capacity <= 0 or capacity > 500
            or (soc - initial) * capacity / 100 > energy + capacity / 100):
        return None
    pause = None
    for edge in record.get("state_transitions") or []:
        if not isinstance(edge, dict):
            continue
        at = _timestamp(edge.get("at"))
        if at is None or not started <= at <= ended:
            continue
        if edge.get("to") == "charging":
            pause = None
        elif (edge.get("from") == "charging" and edge.get("to") in ("paused", "stop")
                and edge.get("reason") == "zero_power_or_charging_off"):
            pause = at
    # Keep the existing short closing/grace policy for immediate unplugging.
    if pause is None or (ended - pause).total_seconds() < 600:
        return None
    start_window = max(started, pause - timedelta(seconds=120))
    finish_window = min(ended, pause + timedelta(minutes=20))
    zero_times = []
    last_positive_before_pause = None
    observed_soc = []
    for sample in record.get("curve_samples") or []:
        if not isinstance(sample, dict):
            continue
        at = _timestamp(sample.get("at"))
        if at is None or not started <= at <= ended:
            continue
        power = _number(sample.get("power_kw"))
        if power is not None:
            if at >= pause and power > 0.05:
                # A subsequent actual transfer contradicts this being the
                # final pause, even if the state transition was not retained.
                return None
            if power > 0.05 and at < pause:
                last_positive_before_pause = max(last_positive_before_pause or at, at)
            if (start_window <= at <= pause + timedelta(minutes=5)
                    and 0 <= power <= 0.05):
                zero_times.append(at)
        value, reported = _number(sample.get("soc_pct")), _timestamp(sample.get("soc_at"))
        if (_valid_soc(value) and reported is not None
                and start_window <= reported <= finish_window
                and 0 <= (at - reported).total_seconds() <= 600):
            observed_soc.append((reported, value))
    if last_positive_before_pause is not None:
        zero_times = [at for at in zero_times if at > last_positive_before_pause]
    if not zero_times or not observed_soc:
        return None
    observed, value = max(observed_soc, key=lambda pair: pair[0])
    if abs(value - soc) > 0.01:
        return None
    mileage_before, mileage_after = _number(record.get("odometer_start_km")), _number(record.get("odometer_last_km"))
    mileage_at = _timestamp(record.get("odometer_last_at"))
    if (mileage_before is not None and mileage_after is not None
            and mileage_after > mileage_before and mileage_at is not None
            and pause <= mileage_at <= observed):
        return None
    # A sampled zero at or just before the confirmed pause is closer to the
    # physical cessation than the 30-second state-confirmation edge.
    transfer_end = min(pause, min(zero_times))
    return transfer_end, observed


def _state_updated_at_or_after(state, moment: datetime) -> bool:
    """Return whether the entity's state value changed at/after a lifecycle boundary.

    Home Assistant's last_reported also advances for repeated reports of an
    unchanged value. That is useful for freshness checks, but it must not be
    mistaken for the odometer state-change trigger used by the domestic charger workflow.
    Prefer last_changed; last_updated is retained only for lightweight test
    doubles and older state-like objects that do not expose last_changed.
    """
    updated = (
        getattr(state, "last_changed", None)
        or getattr(state, "last_updated", None)
    )
    if updated is None:
        return False
    if updated.tzinfo is None and moment.tzinfo is not None:
        updated = updated.replace(tzinfo=moment.tzinfo)
    elif updated.tzinfo is not None and moment.tzinfo is None:
        moment = moment.replace(tzinfo=updated.tzinfo)
    return updated >= moment


def _session_recovery_action(charging_state: str | None, session: dict | None) -> str:
    """Classify a charger observation against the persisted session lifecycle."""
    if charging_state not in ("on", "off"):
        return "preserve"
    if charging_state == "on":
        if session is None:
            return "start"
        return "resume" if session.get("ended_at") is not None else "continue"
    if session is not None and session.get("ended_at") is None:
        return "stop"
    return "idle"


def _should_capture_power_sample(samples: list, power_kw: float, observed_at: datetime) -> bool:
    """Limit routine power samples while preserving charging/pause boundaries."""
    if not samples or not isinstance(samples[-1], dict):
        return True

    previous = samples[-1]
    previous_power = _number(previous.get("power_kw"))
    try:
        previous_at = datetime.fromisoformat(previous.get("at") or "")
    except (TypeError, ValueError):
        return True

    # Normalize legacy naive timestamps before comparing with current UTC time.
    if previous_at.tzinfo is None:
        previous_at = previous_at.replace(tzinfo=timezone.utc)
    else:
        previous_at = previous_at.astimezone(timezone.utc)
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    else:
        observed_at = observed_at.astimezone(timezone.utc)

    # Always retain transitions into/out of a pause. Repeated zero/low-power
    # reports are redundant and are covered by the normal sampling interval.
    if previous_power is not None:
        was_charging = previous_power > 0.05
        is_charging = power_kw > 0.05
        if was_charging != is_charging:
            return True

    elapsed = (observed_at - previous_at).total_seconds()
    return elapsed >= POWER_SAMPLE_INTERVAL_SECONDS


def _normalize_odometer(value: float | None, sensor_unit: str, configured_unit: str = "km") -> float | None:
    """Normalize odometer readings to km, preferring an explicit HA unit.

    The configured unit is a fallback for sensors that do not publish a unit.
    """
    if value is None or value < 0:
        return None
    unit = (sensor_unit or "").strip()
    if unit:
        try:
            return convert_unit(value, "distance", unit, "km")
        except ValueError:
            return None
    try:
        return convert_unit(value, "distance", configured_unit or "km", "km")
    except ValueError:
        return None


class EVChargeCoordinator(DataUpdateCoordinator):
    """Track one configured vehicle/charger profile."""

    def __init__(self, hass: HomeAssistant, entry):
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=UPDATE_INTERVAL,
        )
        self.entry = entry
        self.config = {**entry.data, **entry.options}
        self.store = Store(hass, STORAGE_VERSION, f"{DOMAIN}_{entry.entry_id}")
        self._unsub = []
        self._configured_source_entities = set()
        self._public_refresh_task = None
        self._public_refresh_next_at = None
        self._public_refresh_session_id = None
        self._public_refresh_failures = 0
        self._public_refresh_last_failed_at = None
        self._public_refresh_last_target = None
        self.data = {
            "status": "idle",
            "session": None,
            "latest": None,
            "history": [],
            "battery_health": {"soh": None, "capacity_kwh": None, "degradation_kwh": None, "samples": 0, "confidence": "insufficient"},
            "diagnostic": "Esperando una nueva carga",
        }

    async def async_setup(self) -> None:
        """Restore saved state and subscribe to source entities."""
        saved = await self.store.async_load()
        if isinstance(saved, dict):
            self.data.update(saved)
        persisted_state_changed = self._bound_persisted_data()
        history_reclassified = self._repair_domestic_end_soc_quality()
        history_reclassified = self._migrate_historical_efficiency_metadata() or history_reclassified
        self._refresh_battery_health()
        vampire_drain_before = {
            key: deepcopy(self.data[key])
            for key in ("vampire_drain_samples", "vampire_drain_last_valid", "vampire_drain")
            if key in self.data
        }
        self._refresh_vampire_drain()
        # Do not persist a newly materialized default state when no Vampire
        # Drain data existed before startup. A real cleanup/update of persisted
        # keys must still be saved so removed sources cannot resurrect stale data.
        vampire_drain_changed = any(
            key in vampire_drain_before and vampire_drain_before[key] != self.data.get(key)
            for key in ("vampire_drain_samples", "vampire_drain_last_valid", "vampire_drain")
        )
        self.data.setdefault("source_diagnostics", {})
        # Migrate the single-string diagnostic used by Beta 11. Keep it only
        # while the referenced source is still genuinely unavailable.
        legacy_diagnostic = self.data.get("diagnostic", "")
        prefix = "Lectura no disponible: "
        if isinstance(legacy_diagnostic, str) and legacy_diagnostic.startswith(prefix):
            legacy_entity = legacy_diagnostic[len(prefix):].strip()
            legacy_state = self.hass.states.get(legacy_entity) if legacy_entity else None
            if legacy_state is None or legacy_state.state in ("unknown", "unavailable"):
                self.data["source_diagnostics"][legacy_entity] = legacy_diagnostic
            else:
                self.data["diagnostic"] = "Telemetría recuperada"
        if str(self.data.get("diagnostic", "")).startswith(prefix):
            self.data.setdefault("diagnostic_before_source", "Telemetría recuperada")
        else:
            self.data.setdefault("diagnostic_before_source", self.data.get("diagnostic"))
        entities = [
            self.config[CONF_CHARGING_ENTITY],
            self.config[CONF_ENERGY_ENTITY],
            *([self.config[CONF_PLUGGED_ENTITY]] if self.config.get(CONF_PLUGGED_ENTITY) else []),
            *([self.config[CONF_DC_ENERGY_ENTITY]] if self.config.get(CONF_DC_ENERGY_ENTITY) else []),
            *[self.config[key] for key in (CONF_CHARGING_CONFIRM_ENTITY, CONF_SOC_TARGET_ENTITY) if self.config.get(key)],
        ]
        for key in (
            CONF_PUBLIC_CHARGING_ENTITY,
            CONF_PUBLIC_POWER_ENTITY,
            CONF_PUBLIC_ENERGY_ENTITY,
            CONF_PUBLIC_VOLTAGE_ENTITY,
            CONF_PUBLIC_CURRENT_ENTITY,
            CONF_PUBLIC_AC_CABLE_ENTITY,
            CONF_PUBLIC_DC_CABLE_ENTITY,
            CONF_PUBLIC_SOC_ENTITY,
            CONF_PUBLIC_RANGE_ENTITY,
            CONF_PUBLIC_RANGE_CLTC_ENTITY,
        ):
            if self.config.get(key):
                entities.append(self.config[key])
        for period in self.config.get("tariff_periods", []):
            if period.get("price_entity"):
                entities.append(period["price_entity"])
        for key in (CONF_SOC_ENTITY, CONF_RANGE_ENTITY, CONF_RANGE_CLTC_ENTITY, CONF_ODOMETER_ENTITY, CONF_PRICE_ENTITY, CONF_POWER_ENTITY, CONF_PARKED_ENTITY, CONF_DC_ENERGY_ENTITY, CONF_BMS_SOH_ENTITY):
            if self.config.get(key):
                entities.append(self.config[key])
        # A tariff price sensor can also be the primary price sensor. Subscribe
        # only once per entity to avoid duplicate state callbacks and Store work.
        entities = list(dict.fromkeys(entity_id for entity_id in entities if entity_id))
        self._configured_source_entities = set(entities)
        self._unsub.append(
            async_track_state_change_event(self.hass, entities, self._handle_state_change)
        )
        # Repeated reports matter for both OTA integration and public start
        # detection: charging/cable snapshots can become fresh without changing
        # state. A domestic meter's first valid report may also be unchanged.
        report_entities = list(dict.fromkeys([
            *self._public_report_entity_ids(),
            *[self.config[key] for key in (CONF_ENERGY_ENTITY, CONF_DC_ENERGY_ENTITY) if self.config.get(key)],
        ]))
        if report_entities:
            self._unsub.append(
                async_track_state_report_event(
                    self.hass, report_entities, self._handle_state_report
                )
            )
        # Reconcile persisted source warnings against the current HA state on
        # startup so a warning from before a restart cannot remain indefinitely.
        for entity_id in entities:
            state = self.hass.states.get(entity_id)
            if state is None or state.state in ("unknown", "unavailable"):
                self._set_source_diagnostic(entity_id)
            else:
                self._clear_source_diagnostic(entity_id)
        diagnostics_changed = self._reconcile_source_diagnostics()

        # Reconcile the restored session against all explicit vehicle/EVSE signals.
        had_restored_session = self.data.get("session") is not None
        restored_session_before = deepcopy(self.data.get("session"))
        # Mirror the user's recovery automation: after HA starts, allow
        # integrations to settle before interpreting an OFF/zero-power sample.
        # The grace period is process-local and never survives another restart.
        if had_restored_session and not (
            isinstance(restored_session_before, dict)
            and restored_session_before.get("location_type") == "public"
        ):
            if self.config.get(CONF_FINALIZATION, FINALIZE_ODOMETER) == FINALIZE_ODOMETER:
                # domestic charger recovery owns its full 5-minute availability window and
                # subsequent 30-second stabilization period. Do not layer the
                # generic startup grace on top of it.
                self._startup_v2c_recovery_started_at = dt_util.utcnow()
                self._startup_v2c_recovery_pending = True
            else:
                self._startup_reconcile_until = dt_util.utcnow() + timedelta(seconds=30)
        # A restart invalidates any in-progress stability window.
        if had_restored_session and self.data.get("session") is not None:
            self.data["session"].pop("evse_disconnect_since", None)
            # A public stop candidate must be observed again after restart;
            # time spent offline is not proof that the unplug state was stable.
            if self.data["session"].get("location_type") == "public":
                self.data["session"].pop("public_stop_candidate_at", None)
                # Reboot is an observation boundary, even if the outage is
                # shorter than the normal OTA integration gap threshold.
                mark_public_power_discontinuity(
                    self.data["session"], dt_util.utcnow(), reason="restart"
                )
                self._advance_public_curve_segment(self.data["session"])
        # Give an explicitly confirmed public snapshot the first chance to
        # resume/start; generic domestic strategies may also see the vehicle's
        # charging flag as a secondary source.
        # Recover an already-active public charge after HA restart when all
        # required domestic charger and vehicle signals are explicitly available.
        public_charging_entity = self.config.get(CONF_PUBLIC_CHARGING_ENTITY)
        public_charging_state = (
            self.hass.states.get(public_charging_entity)
            if public_charging_entity else None
        )
        if (
            public_charging_state is not None
            and public_charging_state.state not in ("unknown", "unavailable")
            and (
                self.data.get("session") is None
                or self._public_session_active()
            )
        ):
            # Reconcile both a newly detected public charge and a restored
            # public session. This restores charging/paused UI state from the
            # explicit vehicle signal while retaining the existing session ID.
            self._handle_public_state_change(
                public_charging_entity, public_charging_state
            )
        if not self._public_session_active():
            self._reconcile_charging_state()
        # Reconcile a restored public meter immediately. State-change listeners
        # do not fire when an integration republishes the same numeric value;
        # capture the current fresh reading so a restart cannot leave the last
        # charger-side observation stale until the next energy increment.
        if self._public_session_active():
            meter_entity = self.config.get(CONF_PUBLIC_ENERGY_ENTITY)
            meter_state = self.hass.states.get(meter_entity) if meter_entity else None
            if meter_state is not None:
                # Keep the source identity captured at session start. A restart
                # must not silently rebind a persisted baseline to current options.
                self._capture_public_energy_meter(self.data["session"], meter_state)
        observations = (
            []
            if self._public_session_active()
            else self._charging_observations()
        )
        if "on" in observations:
            self.data["diagnostic"] = (
                "Sesión recuperada tras reiniciar Home Assistant"
                if had_restored_session else "Carga detectada al iniciar Home Assistant"
            )
        self._try_finalize()
        self._refresh_source_diagnostic()
        if (
            had_restored_session
            and self.data.get("session") is not None
            and self.data["session"].get("location_type") != "public"
        ):
            # A restart is a new observation point: do not carry a pre-restart
            # dynamic price forward if its source is now unavailable. Public
            # sessions use independent OTA telemetry and must not inherit
            # domestic tariff samples.
            self._capture_initial_tariff_prices(
                self.data["session"], dt_util.utcnow().isoformat()
            )
        # Persist only when startup produced a meaningful session change or an
        # explicit charging observation. Unknown/unavailable telemetry alone
        # must not rewrite a restored active session on every HA restart.
        session_changed = self.data.get("session") != restored_session_before
        if observations or session_changed or diagnostics_changed or persisted_state_changed or history_reclassified or vampire_drain_changed:
            await self._async_save()

    def _bound_persisted_data(self) -> bool:
        """Trim legacy telemetry and compact old tariff detail before exposing it."""
        changed = False
        history = self.data.get("history")
        if isinstance(history, list) and len(history) > MAX_HISTORY:
            del history[MAX_HISTORY:]
            changed = True
        records = [self.data.get("session"), self.data.get("latest")]
        if isinstance(history, list):
            records.extend(history)
            for index, record in enumerate(history):
                if not isinstance(record, dict):
                    continue
                samples = record.get("curve_samples")
                if index >= 20 and "curve_samples" in record:
                    record.pop("curve_samples", None)
                    changed = True
                elif isinstance(samples, list) and len(samples) > 1500:
                    record["curve_samples"] = _compact_curve(samples)
                    record["curve_compacted"] = True
                    changed = True

        seen = set()
        for record in records:
            if not isinstance(record, dict) or id(record) in seen:
                continue
            seen.add(id(record))
            curve_samples = record.get("curve_samples")
            if isinstance(curve_samples, list) and len(curve_samples) > 1500:
                record["curve_samples"] = _compact_curve(curve_samples)
                record["curve_compacted"] = True
                changed = True

            if record is not self.data.get("session"):
                if record.get("location_type") == "public" and record.get("status") == "completed" and "dc_forecast_bands" not in record and record.get("curve_samples"):
                    record["dc_forecast_bands"] = observed_dc_bands(record)
                    changed = True
                # Raw samples are allocation inputs only while a session is
                # active. Completed records keep their compact tariff totals.
                for key in ("power_samples", "price_samples"):
                    if key in record:
                        record.pop(key, None)
                        changed = True
            else:
                for key, limit in (
                    ("power_samples", 2000),
                    ("learning_power_samples", 4000),
                    ("price_samples", 5000),
                ):
                    samples = record.get(key)
                    if isinstance(samples, list) and len(samples) > limit:
                        del samples[:-limit]
                        changed = True

            breakdown = record.get("tariff_breakdown")
            if not isinstance(breakdown, dict):
                continue
            for bucket in breakdown.values():
                if not isinstance(bucket, dict):
                    continue
                segments = bucket.get("price_segments")
                if not isinstance(segments, list) or not segments:
                    continue

                compact = {}
                for segment in segments:
                    if not isinstance(segment, dict):
                        continue
                    price = _number(segment.get("price_per_kwh"))
                    energy = _number(segment.get("energy_kwh")) or 0.0
                    cost = _number(segment.get("cost")) or 0.0
                    target = compact.get(price)
                    if target is None and (price is None or len(compact) >= MAX_PRICE_SEGMENTS):
                        if None not in compact and len(compact) >= MAX_PRICE_SEGMENTS:
                            # Collapse the last detailed price into the mixed-price
                            # bucket, preserving its energy and cost totals.
                            last_key = next(reversed(compact))
                            target = compact.pop(last_key)
                            target["price_per_kwh"] = None
                            compact[None] = target
                        target = compact.get(None)
                    if target is None:
                        target = {
                            "price_per_kwh": price,
                            "energy_kwh": 0.0,
                            "cost": 0.0,
                        }
                        compact[price] = target
                    target["energy_kwh"] += energy
                    target["cost"] += cost

                compacted = [
                    {
                        **segment,
                        "energy_kwh": round(segment["energy_kwh"], 6),
                        "cost": round(segment["cost"], 6),
                    }
                    for segment in compact.values()
                ]
                if compacted != segments:
                    bucket["price_segments"] = compacted
                    changed = True
                prices = {segment["price_per_kwh"] for segment in compacted}
                compact_price = next(iter(prices)) if len(prices) == 1 else None
                if bucket.get("price_per_kwh") != compact_price:
                    bucket["price_per_kwh"] = compact_price
                    changed = True

        return changed

    async def _async_update_data(self):
        """Expose current state and retry eligible session finalization."""
        previous_session = self.data.get("session")
        diagnostics_changed = self._reconcile_source_diagnostics()
        started_public = previous_session is None and self._reconcile_public_start()
        if started_public:
            previous_session = self.data.get("session")
        normalized_changed = self._update_normalized_session_state()

        # A public session has its own OTA lifecycle and must never pass through
        # domestic SOC, curve, vampire-drain or domestic charger finalization routines.
        if previous_session and previous_session.get("location_type") == "public":
            live_changed = self._refresh_public_live_telemetry(previous_session)
            curve_changed = self._capture_public_curve_sample(previous_session)
            self._check_public_stop_timeout()
            normalized_changed = self._update_normalized_session_state() or normalized_changed
            if started_public or diagnostics_changed or normalized_changed or live_changed or curve_changed or self.data.get("session") is None:
                await self._async_save()
            self._refresh_source_diagnostic()
            self._maybe_request_public_refresh()
            return self.data

        soc_updated = self._capture_soc_observation()
        soc_updated = self._reconcile_recent_domestic_end_soc() or soc_updated
        curve_updated = self._capture_curve_sample()
        drain_updated = self._capture_vampire_drain_observation()
        self._try_finalize()
        # A previous domestic charge may have occupied the session slot when
        # the vehicle first reported a public charge. Once safely consolidated,
        # recheck the fresh vehicle snapshot even if no state changes again.
        if previous_session is not None and self.data.get("session") is None and self._reconcile_public_start():
            self._update_normalized_session_state()
            self._refresh_source_diagnostic()
            await self._async_save()
            return self.data
        self._check_public_stop_timeout()
        normalized_changed = self._update_normalized_session_state() or normalized_changed
        previous_efficiency = self.data.get("energy_efficiency")
        self._refresh_energy_efficiency()
        efficiency_changed = previous_efficiency != self.data.get("energy_efficiency")
        alert_changed = await self._async_check_vampire_drain_alert()
        if diagnostics_changed or normalized_changed or soc_updated or curve_updated or drain_updated or efficiency_changed or alert_changed or (previous_session is not None and self.data.get("session") is None):
            await self._async_save()
        self._refresh_source_diagnostic()
        return self.data

    def _set_source_diagnostic(self, entity_id: str) -> None:
        """Keep an entity-specific warning active only while its source is unavailable."""
        diagnostics = self.data.setdefault("source_diagnostics", {})
        if not diagnostics:
            self.data["diagnostic_before_source"] = self.data.get("diagnostic")
        diagnostics[entity_id] = f"Lectura no disponible: {entity_id}"
        self._refresh_source_diagnostic()

    def _clear_source_diagnostic(self, entity_id: str) -> None:
        """Clear only the recovered source and preserve warnings for other entities."""
        diagnostics = self.data.setdefault("source_diagnostics", {})
        diagnostics.pop(entity_id, None)
        self._refresh_source_diagnostic()

    def _reconcile_source_diagnostics(self) -> bool:
        """Clear stale warnings and report whether persistent diagnostics changed."""
        diagnostics = self.data.setdefault("source_diagnostics", {})
        previous = dict(diagnostics)
        previous_message = self.data.get("diagnostic")
        configured = getattr(self, "_configured_source_entities", None)
        for entity_id in list(diagnostics):
            state = self.hass.states.get(entity_id)
            if configured is not None and entity_id not in configured:
                diagnostics.pop(entity_id, None)
            elif state is not None and state.state not in ("unknown", "unavailable"):
                diagnostics.pop(entity_id, None)
        self._refresh_source_diagnostic()
        return previous != diagnostics or previous_message != self.data.get("diagnostic")

    def _refresh_source_diagnostic(self) -> None:
        """Expose active source warnings, otherwise restore the operational diagnostic."""
        diagnostics = self.data.setdefault("source_diagnostics", {})
        if diagnostics:
            self.data["diagnostic"] = " · ".join(diagnostics.values())
        elif str(self.data.get("diagnostic", "")).startswith("Lectura no disponible:"):
            previous = self.data.pop("diagnostic_before_source", None)
            self.data["diagnostic"] = previous or "Telemetría recuperada"

    @callback
    def _handle_state_change(self, event) -> None:
        """Process source changes without treating unavailable as off."""
        if getattr(self, "_charge_tracker_shutdown", False):
            return
        entity_id = event.data["entity_id"]
        new_state = event.data.get("new_state")
        # A BMS health report is informational, never a charging lifecycle input.
        if entity_id == self.config.get(CONF_BMS_SOH_ENTITY) and not any(
                key != CONF_BMS_SOH_ENTITY and value == entity_id for key, value in self.config.items()):
            self._refresh_battery_health()
            self.async_set_updated_data(self.data)
            return
        if new_state is None or new_state.state in ("unknown", "unavailable"):
            # A temporarily unavailable price sensor does not invalidate its
            # last known valid tariff. Keep the last price sample for this period.
            if (
                entity_id == self.config.get(CONF_PUBLIC_ENERGY_ENTITY)
                and self._public_session_active()
            ):
                self.data["session"]["energy_input_valid"] = False
                self.data["session"]["public_energy_valid"] = False
                self.data["session"]["measurement_quality"] = "partial"
            if (
                entity_id == self.config.get(CONF_PUBLIC_POWER_ENTITY)
                and self._public_session_active()
            ):
                session = self.data["session"]
                mark_public_power_discontinuity(
                    session, observed_public_end(session, dt_util.utcnow()) or dt_util.utcnow(), reason="unavailable"
                )
                self._advance_public_curve_segment(session)
                self._refresh_public_live_telemetry(session)
                self._capture_public_curve_sample(session, force=True)
            self._set_source_diagnostic(entity_id)
            self._refresh_categorized_energy_efficiency()
            self.async_set_updated_data(self.data)
            self._schedule_save()
            return

        self._clear_source_diagnostic(entity_id)

        # Public sessions are isolated from the domestic charger lifecycle.
        if self._handle_public_state_change(entity_id, new_state):
            self._update_normalized_session_state()
            self.async_set_updated_data(self.data)
            self._schedule_save()
            self._maybe_request_public_refresh()
            return

        # domestic charger strategy mirrors the two HA automations: only the primary
        # binary sensor's OFF -> ON transition may start a session.
        old_state = event.data.get("old_state")
        is_v2c = self.config.get(CONF_FINALIZATION, FINALIZE_ODOMETER) == FINALIZE_ODOMETER
        primary_entity = self.config.get(CONF_CHARGING_ENTITY)
        if (
            is_v2c
            and entity_id == primary_entity
            and old_state is not None
            and old_state.state == "off"
            and new_state.state == "on"
            and self.data.get("session") is None
        ):
            self._start_session()
        # Por odómetro: either the original domestic charger OFF edge or a physical
        # cable-disconnect edge may mark the session pending. The cable signal
        # wins when the vehicle's charging sensor is delayed or remains ON.
        session = self.data.get("session")
        unplugged_entity = self.config.get(CONF_PLUGGED_ENTITY)
        unplugged_edge = (
            entity_id == unplugged_entity
            and old_state is not None
            and old_state.state == "on"
            and new_state.state == "off"
        )
        primary_stopped_edge = (
            entity_id == primary_entity
            and old_state is not None
            and old_state.state == "on"
            and new_state.state == "off"
        )
        if (
            is_v2c
            and unplugged_edge
            and session is not None
            and session.get("ended_at") is None
        ):
            self._stop_session(reason="cable_disconnected")
            session["finalization_reason"] = "cable_disconnected"
            session["finalization_detected_at"] = dt_util.utcnow().isoformat()

        # Por cargador uses the charger's own OFF transition as its sole
        # finalization trigger. Other vehicle signals are never alternative reasons.
        if (
            not is_v2c
            and self.config.get(CONF_FINALIZATION) == FINALIZE_IMMEDIATE
            and entity_id == primary_entity
            and old_state is not None
            and old_state.state == "on"
            and new_state.state == "off"
            and self.data.get("session") is not None
            and self.data["session"].get("ended_at") is None
            and (
                not self.config.get(CONF_PLUGGED_ENTITY)
                or self._public_entity_value_from_id(self.config.get(CONF_PLUGGED_ENTITY)) is False
            )
        ):
            self._stop_session(reason="charger_stopped")
            self.data["session"]["finalization_reason"] = "charger_stopped"
            self.data["session"]["finalization_detected_at"] = dt_util.utcnow().isoformat()

        # A fresh primary ON after a charger stop means charging resumed.
        if (
            not is_v2c
            and self.config.get(CONF_FINALIZATION) == FINALIZE_IMMEDIATE
            and entity_id == primary_entity
            and old_state is not None
            and old_state.state == "off"
            and new_state.state == "on"
            and self.data.get("session") is not None
            and self.data["session"].get("ended_at") is not None
        ):
            session = self.data["session"]
            session["ended_at"] = None
            session["status"] = "charging"
            session.pop("finalization_reason", None)
            session.pop("finalization_detected_at", None)
            self.data["status"] = "charging"
            self.data["diagnostic"] = "Carga reanudada según el cargador"

        if entity_id in self._charging_entity_ids() or entity_id == self.config.get(CONF_POWER_ENTITY):
            self._reconcile_charging_state()

        if self.data.get("session") is not None:
            session = self.data["session"]
            if self._is_tariff_price_entity(entity_id):
                self._append_tariff_price_sample(entity_id)
            elif (
                entity_id == self.config.get(CONF_PRICE_ENTITY)
                and self.config.get(CONF_PRICE_MODE) == PRICE_MODE_SENSOR
            ):
                # Keep the fixed-price sensor live during the session too.
                # Each valid state change applies to subsequent energy deltas;
                # unavailable/invalid readings never erase the last known price.
                price = self._read_session_price()
                if price is not None:
                    session["price_per_kwh"] = price
            self._capture_measurements(entity_id, new_state.state)
            if self.config.get(CONF_DC_ENERGY_ENTITY) == entity_id:
                self._capture_dc_energy_measurement()

        session = self.data.get("session")
        self._capture_curve_sample(force=bool(session and session.get("ended_at")))
        self._try_finalize()
        if entity_id == self.config.get(CONF_SOC_ENTITY):
            self._reconcile_recent_domestic_end_soc()
        self._refresh_energy_efficiency()
        self._update_normalized_session_state()
        self._refresh_source_diagnostic()
        self.async_set_updated_data(self.data)
        self._schedule_save()

    def _public_report_entity_ids(self) -> list[str]:
        """Subscribe to unchanged observations needed by the public lifecycle."""
        return list(dict.fromkeys(
            self.config[key] for key in (
                CONF_PUBLIC_POWER_ENTITY, CONF_PUBLIC_ENERGY_ENTITY,
                CONF_PUBLIC_CHARGING_ENTITY, CONF_PUBLIC_AC_CABLE_ENTITY,
                CONF_PUBLIC_DC_CABLE_ENTITY, CONF_PUBLIC_SOC_ENTITY,
                CONF_PUBLIC_RANGE_ENTITY, CONF_PUBLIC_RANGE_CLTC_ENTITY,
                CONF_PUBLIC_VOLTAGE_ENTITY, CONF_PUBLIC_CURRENT_ENTITY,
            ) if self.config.get(key)
        ))

    @callback
    def _handle_state_report(self, event) -> None:
        """Capture repeated public reports and initial domestic meter observations."""
        if getattr(self, "_charge_tracker_shutdown", False):
            return
        entity_id = event.data.get("entity_id")
        new_state = event.data.get("new_state")
        if new_state is None or new_state.state in ("unknown", "unavailable"):
            return
        session = self.data.get("session")
        if isinstance(session, dict) and session.get("location_type") != "public" and session.get("ended_at") is None:
            # A charger can republish the same reset value after the charging
            # flag. HA emits state_reported, not state_changed for that update.
            # Establish the first valid counter baseline now, including zero,
            # without inventing any energy before the first usable observation.
            energy_pending = entity_id == self.config.get(CONF_ENERGY_ENTITY) and session.get("last_energy_sample_kwh") is None
            dc_pending = entity_id == self.config.get(CONF_DC_ENERGY_ENTITY) and session.get("last_dc_energy_sample_kwh") is None
            if energy_pending or dc_pending:
                if energy_pending:
                    self._capture_measurements(entity_id, new_state.state)
                if dc_pending:
                    self._capture_dc_energy_measurement()
                self._refresh_energy_efficiency()
                self.async_set_updated_data(self.data)
                self._schedule_save()
                return
        if entity_id not in self._public_report_entity_ids():
            return
        if self._handle_public_state_change(entity_id, new_state):
            self._update_normalized_session_state()
            self.async_set_updated_data(self.data)
            self._schedule_save()
            self._maybe_request_public_refresh()

    def _update_normalized_session_state(self) -> bool:
        """Normalize domestic and public telemetry into one persistent state timeline."""
        session = self.data.get("session")
        if not isinstance(session, dict) or session.get("ended_at") is not None:
            return False

        now = dt_util.utcnow()
        is_public = session.get("location_type") == "public"
        if is_public:
            # Older/restored public sessions may not have optional telemetry
            # mappings configured. Do not infer OFF/zero from missing mappings.
            # Missing optional public mappings must preserve the previous
            # state, but must not disable accounting for an already-known
            # state interval.
            has_public_sources = any(self.config.get(key) for key in (
                CONF_PUBLIC_POWER_ENTITY,
                CONF_PUBLIC_CHARGING_ENTITY,
                CONF_PUBLIC_AC_CABLE_ENTITY,
                CONF_PUBLIC_DC_CABLE_ENTITY,
            ))
            power_entity = self.config.get(CONF_PUBLIC_POWER_ENTITY)
            charging_entity = self.config.get(CONF_PUBLIC_CHARGING_ENTITY)
            charging_state = self.hass.states.get(charging_entity) if charging_entity else None
            charging = self._public_entity_value(CONF_PUBLIC_CHARGING_ENTITY, now) if has_public_sources else None
            has_public_cable_sources = any(self.config.get(key) for key in (
                CONF_PUBLIC_AC_CABLE_ENTITY,
                CONF_PUBLIC_DC_CABLE_ENTITY,
            ))
            ac = self._public_cable_state(CONF_PUBLIC_AC_CABLE_ENTITY, now) if has_public_sources else None
            dc = self._public_cable_state(CONF_PUBLIC_DC_CABLE_ENTITY, now) if has_public_sources else None
            cable_connected = (
                True if ac is True or dc is True else
                False if has_public_cable_sources and ac is False and dc is False else
                None
            )
        else:
            power_entity = self.config.get(CONF_POWER_ENTITY)
            charging_entity = self.config.get(CONF_CHARGING_ENTITY)
            charging_state = self.hass.states.get(charging_entity) if charging_entity else None
            charging = (
                True if _state_is_fresh(charging_state, now, 180) and charging_state.state == "on"
                else False if _state_is_fresh(charging_state, now, 180) and charging_state.state == "off"
                else None
            )
            cable_entity = self.config.get(CONF_PLUGGED_ENTITY)
            cable_state = self.hass.states.get(cable_entity) if cable_entity else None
            cable_connected = (
                True if _state_is_fresh(cable_state, now, 180) and cable_state.state == "on"
                else False if _state_is_fresh(cable_state, now, 180) and cable_state.state == "off"
                else None
            )

        power_state = self.hass.states.get(power_entity) if power_entity else None
        power_available = _state_is_fresh(power_state, now, 180)
        power_kw = None
        if power_available and power_state is not None:
            raw_power = _number(power_state.state)
            unit = power_state.attributes.get("unit_of_measurement") or ""
            if raw_power is not None and raw_power >= 0:
                try:
                    power_kw = convert_unit(raw_power, "power", unit, "kW")
                except ValueError:
                    power_available = False

        previous = session.get("normalized_state") or session.get("status") or "charging"
        old_state = session.get("normalized_state")
        accounted_at = session.get("state_last_accounted_at")
        elapsed = 0.0
        accounting_anchor_valid = False
        if accounted_at:
            try:
                last_at = datetime.fromisoformat(accounted_at)
                if last_at.tzinfo is None:
                    last_at = last_at.replace(tzinfo=timezone.utc)
                # The last accounted timestamp is persisted with the duration
                # buckets on every coordinator refresh. A bounded catch-up avoids
                # counting a long Home Assistant outage as active charging time.
                raw_elapsed = (now - last_at).total_seconds()
                accounting_anchor_valid = raw_elapsed >= 0
                elapsed = max(0.0, min(120.0, raw_elapsed))
            except (TypeError, ValueError):
                elapsed = 0.0

        pause_at_before = session.get("pause_started_at")
        # A previously confirmed public cessation remains a valid time
        # boundary even when repeated zero/OFF telemetry becomes old. It is
        # cleared by the existing public lifecycle only on a real resumption.
        public_end = observed_public_end(session, now) if is_public else None
        if public_end is not None:
            power_at = self._report_time(power_state)
            if power_kw is not None and power_kw > 0.05 and power_at is not None and power_at > public_end:
                public_end = None
            elif power_kw is None or power_kw > 0.05:
                # A retained positive observation from before cessation is not
                # evidence of a resume. Keep it out of normalized power.
                power_available = False
                power_kw = None
                charging = False
        state, pause_at = normalize_session_state(
            now=now,
            previous_state=previous,
            power_kw=power_kw,
            charging=charging,
            cable_connected=cable_connected,
            pause_started_at=pause_at_before,
            power_available=power_available,
        )

        # No configured power sensor (or a new explicit charging edge after
        # a pause) is a valid resume signal; an unchanged ON report alongside
        # previously measured zero power is not.
        if (charging is True and cable_connected is not False and power_kw is None
                and public_end is None and (previous in ("paused", "stop", "pending_finalization") or pause_at_before)):
            changed_at = _timestamp(getattr(charging_state, "last_changed", None))
            pause_boundary = _timestamp(pause_at_before)
            if pause_boundary is None and previous == "pending_finalization":
                pause_boundary = _timestamp(session.get("state_last_accounted_at"))
            if not power_entity or (changed_at and pause_boundary and changed_at > pause_boundary):
                state, pause_at = "charging", None

        buckets = session.setdefault("state_durations_seconds", {
            "charging": 0.0, "paused": 0.0, "stop": 0.0,
        })
        pending_pause = max(0.0, _number(session.get("pause_pending_seconds")) or 0.0)
        if elapsed > 0:
            if previous == "charging" and pause_at_before:
                # The 30-second pause confirmation window is provisional. Hold
                # its duration aside until the signal either confirms a pause
                # or clears, instead of incorrectly counting it as charging.
                pending_pause += elapsed
            elif previous in buckets:
                # The public stop observation can predate our callback. Do not
                # add time after that observed end to the charging bucket.
                active_elapsed = elapsed
                if previous == "charging" and public_end is not None:
                    active_elapsed = min(elapsed, max(0.0, elapsed - (now - public_end).total_seconds()))
                    pending_pause += elapsed - active_elapsed
                buckets[previous] = round(
                    float(buckets.get(previous, 0.0)) + active_elapsed, 3
                )

        if previous == "charging" and pause_at_before:
            if state in ("paused", "stop", "pending_finalization"):
                buckets["paused"] = round(
                    float(buckets.get("paused", 0.0)) + pending_pause, 3
                )
                pending_pause = 0.0
            elif state == "charging" and pause_at is None:
                # Power resumed before the pause was confirmed: the provisional
                # interval was still part of the charging session.
                buckets["charging"] = round(
                    float(buckets.get("charging", 0.0)) + pending_pause, 3
                )
                pending_pause = 0.0
        elif state in ("paused", "stop", "pending_finalization") and pending_pause > 0:
            buckets["paused"] = round(
                float(buckets.get("paused", 0.0)) + pending_pause, 3
            )
            pending_pause = 0.0

        session["pause_pending_seconds"] = round(pending_pause, 3)
        session["state_last_accounted_at"] = now.isoformat()
        # A normalized STOP is deliberately not a finalization signal.
        # Only the existing, source-specific finalization rules may close a session.
        # Persist elapsed time even when the normalized state is unchanged;
        # otherwise a restart would restore an old accounting timestamp and
        # silently discard the intervals accumulated since the last transition.
        # Persist the first or a repaired accounting anchor even when the
        # normalized state itself did not change.
        changed = state != old_state or not accounting_anchor_valid or bool(accounted_at and elapsed > 0)
        if state != old_state:
            session.setdefault("state_transitions", []).append({
                "at": now.isoformat(),
                "from": old_state or previous,
                "to": state,
                "reason": (
                    "positive_power" if state == "charging" and power_kw is not None and power_kw > 0.05
                    else "cable_disconnected" if state == "pending_finalization"
                    else "zero_power_or_charging_off"
                ),
            })
            session["state_transitions"] = session["state_transitions"][-200:]
        session["normalized_state"] = state
        session["pause_started_at"] = pause_at
        session["status"] = state
        self.data["status"] = state
        if state in ("paused", "stop"):
            session["charging_power_kw"] = 0.0 if power_available and power_kw is not None else None
        elif power_kw is not None:
            session["charging_power_kw"] = power_kw
        return changed

    @staticmethod
    def _report_time(state):
        return (getattr(state, "last_reported", None) or getattr(state, "last_updated", None)) if state is not None else None

    def _public_finishing_refresh(self, session, now) -> bool:
        """Bounded lifecycle refresh after an observed cessation, never a new poller."""
        end = observed_public_end(session, now)
        return bool(end is not None and (now - end).total_seconds() <= 1200
                    and (session.get("public_finish_refresh_attempts") or 0) < 3
                    and not (self._public_stop_snapshot_is_fresh(now)
                             and self._public_stop_is_confirmed()))

    @callback
    def _maybe_request_public_refresh(self) -> None:
        """Optionally ask HA for one stale vehicle sensor, using the existing tick.

        No new timer or polling when disabled, idle or domestic. A short
        observed finishing window permits up to three lifecycle refreshes;
        an extended pause does not continue polling. Share provider cooldown.
        """
        if self.config.get(CONF_PUBLIC_REFRESH_ENABLED) is not True or getattr(self, "_charge_tracker_shutdown", False):
            return
        session = self.data.get("session")
        if not session or session.get("location_type") != "public" or session.get("ended_at"):
            return
        now = dt_util.utcnow()
        end = observed_public_end(session, now)
        finishing = self._public_finishing_refresh(session, now)
        if (end is not None and not finishing) or (end is None and session.get("status") != "charging"):
            return
        task = getattr(self, "_public_refresh_task", None)
        if task is not None and not task.done():
            return
        if not self.hass.services.has_service("homeassistant", "update_entity"):
            return
        now = dt_util.utcnow()
        # If the vehicle has not even reported a lifecycle signal within an
        # hour, suspend extra cloud requests rather than keep polling a lost session.
        lifecycle_states = [self.hass.states.get(self.config[key]) for key in
            (CONF_PUBLIC_CHARGING_ENTITY,CONF_PUBLIC_AC_CABLE_ENTITY,CONF_PUBLIC_DC_CABLE_ENTITY) if self.config.get(key)]
        if not finishing and not any(_state_is_fresh(state,now,3600) for state in lifecycle_states):
            return
        session_id = session.get("started_at")
        if getattr(self,"_public_refresh_session_id",None) != session_id:
            self._public_refresh_session_id = session_id
            self._public_refresh_failures = 0
            self._public_refresh_last_failed_at = None
            self._public_refresh_last_target = None
            # Keep the existing per-profile cooldown across session boundaries.
        interval = int(max(3,min(15,_number(self.config.get(CONF_PUBLIC_REFRESH_INTERVAL_MIN)) or DEFAULT_PUBLIC_REFRESH_INTERVAL_MIN))) * 60
        refresh_keys = ((CONF_PUBLIC_CHARGING_ENTITY, CONF_PUBLIC_AC_CABLE_ENTITY, CONF_PUBLIC_DC_CABLE_ENTITY)
                        if finishing else (CONF_PUBLIC_POWER_ENTITY, CONF_PUBLIC_SOC_ENTITY))
        domains = ("sensor.", "binary_sensor.") if finishing else ("sensor.",)
        entity_ids = list(dict.fromkeys(
            self.config[key] for key in refresh_keys
            if isinstance(self.config.get(key), str) and self.config[key].startswith(domains)
        ))
        states = [(entity,self.hass.states.get(entity)) for entity in entity_ids]
        failed_at = getattr(self,"_public_refresh_last_failed_at",None)
        evidence_states = [state for _, state in states]
        if finishing:
            evidence_states.extend(self.hass.states.get(self.config[key]) for key in
                (CONF_PUBLIC_POWER_ENTITY, CONF_PUBLIC_SOC_ENTITY) if self.config.get(key))
        if failed_at and any(_state_is_fresh(state,now,interval) and self._report_time(state) > failed_at for state in evidence_states):
            self._public_refresh_failures = 0
            self._public_refresh_last_failed_at = None
        if getattr(self,"_public_refresh_failures",0) >= 3:
            return  # resume only after natural fresh telemetry or another session
        next_at = getattr(self,"_public_refresh_next_at",None)
        if next_at and now < next_at:
            return
        registry = er.async_get(self.hass)
        limits = self.hass.data.setdefault(DOMAIN,{}).setdefault("_public_refresh_limits",{})
        candidates = []
        for entity,state in states:
            reported = self._report_time(state)
            # Do not query unloaded sensors or fresh/implausibly future reports.
            if reported is None or (now-reported).total_seconds() < interval:
                continue
            try:
                reg_entry = registry.async_get(entity)
            except (RuntimeError, AttributeError):
                return  # do not request before HA's registry is initialized
            if reg_entry is not None and reg_entry.platform == DOMAIN:
                continue  # never recursively request a ChargeTrack output
            scope = (reg_entry.config_entry_id if reg_entry is not None else None) or entity
            if limits.get(scope,now) > now:
                continue
            candidates.append((entity,reported,scope))
        if not candidates:
            return
        # Alternate stale sources when possible; a shared provider coordinator
        # commonly updates both from a single request.
        target, reported, scope = min(candidates,key=lambda item:(item[0]==getattr(self,"_public_refresh_last_target",None),item[1]))
        self._public_refresh_last_target = target
        self._public_refresh_next_at = now + timedelta(seconds=interval)
        limits[scope] = self._public_refresh_next_at
        self._public_refresh_task = self.entry.async_create_background_task(
            self.hass,self._async_request_public_refresh(target,reported,scope,session_id,interval,finishing),
            "chargetrack public vehicle refresh",eager_start=False
        )

    async def _async_request_public_refresh(self, target, previous_report, scope, session_id, interval, finishing=False):
        """One bounded read-refresh; never invent observations or vehicle controls."""
        session = self.data.get("session")
        if (getattr(self,"_charge_tracker_shutdown",False) or not session
                or session.get("location_type")!="public"
                or session.get("started_at")!=session_id or session.get("ended_at")):
            return
        now = dt_util.utcnow()
        if finishing:
            if not self._public_finishing_refresh(session, now):
                return
        elif observed_public_end(session, now) is not None or session.get("status") != "charging":
            return
        # A normal OTA batch may have arrived after we queued the task.
        # Recheck just before I/O, avoiding a redundant request.
        current_report = self._report_time(self.hass.states.get(target))
        if current_report is None or current_report > previous_report or (dt_util.utcnow()-current_report).total_seconds()<interval:
            return
        if finishing:
            session["public_finish_refresh_attempts"] = (session.get("public_finish_refresh_attempts") or 0) + 1
            self._schedule_save()
        success = False
        try:
            async with asyncio.timeout(30):
                await self.hass.services.async_call("homeassistant","update_entity",{"entity_id":target},blocking=True)
            state = self.hass.states.get(target)
            report = self._report_time(state)
            success = bool(report and report > previous_report and _state_is_fresh(state,dt_util.utcnow(),interval))
        except asyncio.CancelledError:
            raise
        except Exception as err:
            _LOGGER.debug("Optional public sensor refresh failed for %s: %s",target,type(err).__name__)
        if success:
            self._public_refresh_failures = 0
            self._public_refresh_last_failed_at = None
        else:
            now = dt_util.utcnow()
            self._public_refresh_failures += 1
            self._public_refresh_last_failed_at = now
            self._public_refresh_next_at = now + timedelta(seconds=min(1800,interval * (2**self._public_refresh_failures)))
            limits = self.hass.data.setdefault(DOMAIN,{}).setdefault("_public_refresh_limits",{})
            limits[scope] = self._public_refresh_next_at

    def _public_entity_value(
        self, config_key: str, now: datetime | None = None
    ) -> bool | None:
        """Read a configured public sensor as a tri-state connection/charging value.

        The shared session timeline passes now so stale observations are
        treated as unknown, never as evidence of OFF. Other lifecycle paths
        retain their dedicated freshness checks.
        """
        entity_id = self.config.get(config_key)
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        if now is not None and not _state_is_fresh(state, now, 180):
            return None
        return normalize_connection_state(state.state)

    def _public_session_active(self) -> bool:
        session = self.data.get("session")
        return bool(session and session.get("location_type") == "public")

    def _reconcile_public_start(self) -> bool:
        """Retry a confirmed public start after a missed event or session handoff."""
        if self.data.get("session") is not None:
            return False
        entity_id = self.config.get(CONF_PUBLIC_CHARGING_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None or normalize_connection_state(state.state) is not True:
            return False
        return self._handle_public_state_change(entity_id, state)

    def _handle_public_state_change(self, entity_id, new_state) -> bool:
        """Own public-session start, telemetry and stop without domestic charger measurements."""
        public_keys = (
            CONF_PUBLIC_CHARGING_ENTITY,
            CONF_PUBLIC_POWER_ENTITY,
            CONF_PUBLIC_ENERGY_ENTITY,
            CONF_PUBLIC_VOLTAGE_ENTITY,
            CONF_PUBLIC_CURRENT_ENTITY,
            CONF_PUBLIC_AC_CABLE_ENTITY,
            CONF_PUBLIC_DC_CABLE_ENTITY,
            CONF_PUBLIC_SOC_ENTITY,
            CONF_PUBLIC_RANGE_ENTITY,
            CONF_PUBLIC_RANGE_CLTC_ENTITY,
        )
        public_entities = {self.config.get(key) for key in public_keys if self.config.get(key)}
        domestic_cable_entity = self.config.get(CONF_PLUGGED_ENTITY)
        session = self.data.get("session")
        if session is not None and session.get("location_type") != "public":
            return False

        if session is None:
            if entity_id not in public_entities and entity_id != domestic_cable_entity:
                return False
            # Require recent positive vehicle observations; the domestic cable
            # must be explicitly disconnected, but a stable OFF is sufficient.
            if not self._public_start_snapshot_is_fresh():
                return False
            # Only fresh vehicle connector reports may establish the
            # public start signature. A stale ON value must not be reused.
            ac = self._public_start_cable_state(CONF_PUBLIC_AC_CABLE_ENTITY)
            dc = self._public_start_cable_state(CONF_PUBLIC_DC_CABLE_ENTITY)
            vehicle_cable = True if ac is True or dc is True else (
                False if ac is False and dc is False else None
            )
            if not public_start_is_confirmed(
                vehicle_charging=self._public_entity_value(CONF_PUBLIC_CHARGING_ENTITY),
                vehicle_cable_connected=vehicle_cable,
                domestic_cable_connected=self._public_entity_value_from_id(domestic_cable_entity),
            ):
                return False
            started_at = dt_util.utcnow()
            now = started_at.isoformat()
            metadata = public_session_metadata(
                ac_cable_connected=ac,
                dc_cable_connected=dc,
                started_at=now,
            )
            soc_state = self.hass.states.get(
                self.config.get(CONF_PUBLIC_SOC_ENTITY)
            ) if self.config.get(CONF_PUBLIC_SOC_ENTITY) else None
            soc = (
                _soc_from_state(soc_state)
                if _state_is_fresh(soc_state, dt_util.utcnow(), 600)
                else None
            )
            self.data["session"] = {
                "started_at": now,
                "ended_at": None,
                "state_last_accounted_at": now,
                "state_durations_seconds": {"charging": 0.0, "paused": 0.0, "stop": 0.0},
                "status": "charging",
                "soc_start": soc if _valid_soc(soc) else None,
                "soc_end": None,
                "energy_kwh": 0.0,
                "energy_valid": False,
                "cost": None,
                "cost_complete": False,
                "currency": self._currency_code(),
                "public_voltage_v": self._public_number(CONF_PUBLIC_VOLTAGE_ENTITY, "voltage", "V"),
                "public_current_a": self._public_number(CONF_PUBLIC_CURRENT_ENTITY, "current", "A"),
                "public_soc_start": soc,
                "public_soc_end": None,
                "public_estimate_capacity_kwh": _number(self.config.get(CONF_BATTERY_REFERENCE_CAPACITY_KWH)),
                **metadata,
            }
            self.data["status"] = "charging"
            self.data["diagnostic"] = "Carga pública detectada"
            session = self.data["session"]
            # Providers may publish power before the charging flag in the same
            # OTA batch. Keep that fresh positive observation as the session's
            # first baseline, without attributing energy before confirmation.
            self._seed_public_power_baseline(session, started_at)
            # Capture a charger-side baseline at the confirmed session start.
            # The first reading is never counted as delivered session energy.
            meter_entity = self.config.get(CONF_PUBLIC_ENERGY_ENTITY)
            meter_state = self.hass.states.get(meter_entity) if meter_entity else None
            if meter_state is not None:
                self._capture_public_energy_meter(
                    session, meter_state, allow_initial_baseline=True
                )
            elif meter_entity:
                session["public_meter_baseline_missing"] = True

        if entity_id in public_entities and session is not None:
            if entity_id == self.config.get(CONF_PUBLIC_ENERGY_ENTITY):
                self._capture_public_energy_meter(session, new_state)
            if entity_id == self.config.get(CONF_PUBLIC_POWER_ENTITY):
                unit = (new_state.attributes.get("unit_of_measurement") or "").strip().lower()
                power = _number(new_state.state)
                if power is not None:
                    if unit in ("w", "watt", "watts"):
                        power /= 1000.0
                    elif unit not in ("kw", "kilowatt", "kilowatts"):
                        power = None
                observed_at = (
                    getattr(new_state, "last_reported", None)
                    or getattr(new_state, "last_updated", None)
                )
                if power is not None and observed_at is not None:
                    if (_number(session.get("public_last_power_kw")) or 0) > 0.05:
                        session["public_had_positive_power"] = True
                    observed_end = observed_public_end(session, dt_util.utcnow())
                    if observed_end and observed_at > observed_end:
                        if power > 0.05:
                            # Keep genuine bracketing zero/positive observations
                            # under the existing bounded integration rule. Any
                            # explicit OFF/restart already broke the baseline.
                            self._advance_public_curve_segment(session)
                        else:
                            # Repeated zero reports during closure are not charging intervals.
                            power = None
                if power is not None and observed_at is not None:
                    covered_before = session.get("public_covered_seconds", 0) or 0
                    if add_public_power_sample(session, power, observed_at):
                        session["energy_kwh"] = session["public_energy_kwh"]
                        covered_after = session.get("public_covered_seconds", 0) or 0
                        session["energy_valid"] = covered_after > 0
                        if covered_after > covered_before:
                            session["public_energy_observed_at"] = observed_at.isoformat()
            if entity_id == self.config.get(CONF_PUBLIC_VOLTAGE_ENTITY):
                session["public_voltage_v"] = self._public_number(CONF_PUBLIC_VOLTAGE_ENTITY, "voltage", "V")
            if entity_id == self.config.get(CONF_PUBLIC_CURRENT_ENTITY):
                session["public_current_a"] = self._public_number(CONF_PUBLIC_CURRENT_ENTITY, "current", "A")
            ac = self._public_cable_state(CONF_PUBLIC_AC_CABLE_ENTITY)
            dc = self._public_cable_state(CONF_PUBLIC_DC_CABLE_ENTITY)
            charging = self._public_entity_value(CONF_PUBLIC_CHARGING_ENTITY)
            self._refresh_public_live_telemetry(session)
            # OTA reports may arrive in different callbacks. Resolve an unknown
            # type, or upgrade a provisional AC classification if fresh DC
            # evidence arrives. Never downgrade a confirmed DC session.
            if charging is True and _state_is_fresh(
                self.hass.states.get(self.config.get(CONF_PUBLIC_CHARGING_ENTITY)),
                dt_util.utcnow(), 600,
            ):
                observed_type = classify_charging_type(
                    ac_cable_connected=self._public_start_cable_state(CONF_PUBLIC_AC_CABLE_ENTITY),
                    dc_cable_connected=self._public_start_cable_state(CONF_PUBLIC_DC_CABLE_ENTITY),
                )
                if observed_type == "dc" or (
                    session.get("charging_type") in (None, "unknown") and observed_type == "ac"
                ):
                    session["charging_type"] = observed_type
            # Distinguish a genuine pause from a completed unplug. A vehicle
            # that reports charging OFF while either connector remains present
            # keeps the same session open and exposes its paused state to UI.
            if charging is True:
                if session.get("public_power_pause_started_at") and observed_public_end(session, dt_util.utcnow()) is None:
                    mark_public_power_discontinuity(
                        session, dt_util.utcnow(), reason="resume"
                    )
                    self._advance_public_curve_segment(session)
                session["status"] = "charging"
                self.data["status"] = "charging"
            elif charging is False:
                # Do not integrate OTA power across a pause or unplug boundary.
                # The next fresh power report becomes a new baseline.
                if not session.get("public_power_pause_started_at"):
                    mark_public_power_discontinuity(
                        session, observed_public_end(session, dt_util.utcnow()) or dt_util.utcnow(), reason="pause"
                    )
                if ac is True or dc is True:
                    session["status"] = "paused"
                    self.data["status"] = "paused"
            if (
                self._public_stop_snapshot_is_fresh()
                and self._public_stop_is_confirmed()
            ):
                # Arm the stability window only from a complete, fresh OFF
                # snapshot. Stale OFF values must never start the timer.
                session.setdefault(
                    "public_stop_candidate_at", dt_util.utcnow().isoformat()
                )
                session["status"] = "pending_finalization"
                self.data["status"] = "pending_finalization"
            else:
                session.pop("public_stop_candidate_at", None)
            self._capture_public_curve_sample(session)
            self._check_public_stop_timeout()
            self._refresh_categorized_energy_efficiency()
            return True
        return session is not None and session.get("location_type") == "public"

    def _seed_public_power_baseline(self, session: dict, started_at: datetime) -> None:
        """Keep a positive power observation from the start's same OTA batch.

        A cached reading older than five seconds cannot establish a first
        baseline. Clip the integration anchor to the confirmed start boundary
        so no energy from before the public session is counted.
        """
        entity_id = self.config.get(CONF_PUBLIC_POWER_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        if not _state_is_fresh(state, started_at, 5):
            return
        raw_power = _number(state.state)
        if raw_power is None or raw_power <= 0.05:
            return
        try:
            power_kw = convert_unit(raw_power, "power", state.attributes.get("unit_of_measurement") or "", "kW")
        except ValueError:
            return
        if power_kw > 0.05:
            session["public_had_positive_power"] = True
            add_public_power_sample(session, power_kw, started_at)

    def _public_curve_observation(self, key: str, dimension: str, now: datetime, *, require_fresh: bool = True):
        """Return a valid public observation; stale values are display-only."""
        entity_id = self.config.get(key)
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None or (require_fresh and not _state_is_fresh(state, now, FORECAST_SOC_FRESH_SECONDS)):
            return None, None
        at = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
        if at is None or at > now:
            return None, None
        if dimension == "soc":
            value = _soc_from_state(state)
        else:
            value = _number(state.state)
            if value is not None and value >= 0:
                try:
                    value = convert_unit(value, dimension, state.attributes.get("unit_of_measurement") or "", "km" if dimension == "distance" else "kW")
                except ValueError:
                    value = None
            else:
                value = None
        return (value, at.isoformat()) if value is not None and at is not None else (None, None)

    @staticmethod
    def _advance_public_curve_segment(session: dict) -> None:
        """Keep observations across pause/restart, but never join separate rate windows."""
        segment = session.get("public_curve_segment", 0)
        session["public_curve_segment"] = (segment if isinstance(segment, int) and segment >= 0 else 0) + 1
        session["public_curve_segment_started_at"] = dt_util.utcnow().isoformat()

    def _capture_public_curve_sample(self, session: dict, force: bool = False) -> bool:
        """Capture bounded public SOC/power/energy/range with actual report times.

        The live snapshots are independent of domestic mappings and only
        measured OTA intervals contribute to the energy series. Every source
        carries its own timestamp; the chart/rate sensors deduplicate reports.
        """
        if session.get("location_type") != "public" or (session.get("ended_at") and not force):
            return False
        now = dt_util.utcnow()
        observed_end = observed_public_end(session, now)
        if observed_end is not None and (now - observed_end).total_seconds() > 60:
            # Never append a gap or later driving observations just because
            # the cloud confirmed unplug long after charging ended.
            return False
        samples = session.get("curve_samples")
        samples = samples if isinstance(samples, list) else []
        sample = {"at": now.isoformat(), "public_curve_segment": session.get("public_curve_segment", 0), "status": session.get("status")}
        if samples and not force:
            try:
                previous_at = datetime.fromisoformat(samples[-1].get("at") or "")
                if previous_at.tzinfo is None:
                    previous_at = previous_at.replace(tzinfo=timezone.utc)
                if ((now - previous_at).total_seconds() < POWER_SAMPLE_INTERVAL_SECONDS
                        and samples[-1].get("status") == sample["status"]
                        and samples[-1].get("public_curve_segment", 0) == sample["public_curve_segment"]):
                    return False
            except (TypeError, ValueError):
                pass
        segment_started_at = session.get("public_curve_segment_started_at")
        def observed_in_segment(observed_at):
            if not isinstance(observed_at, str):
                return False
            try:
                observed = datetime.fromisoformat(observed_at)
                if observed.tzinfo is None:
                    observed = observed.replace(tzinfo=timezone.utc)
                if not segment_started_at:
                    return True
                segment_start = datetime.fromisoformat(segment_started_at)
                if segment_start.tzinfo is None:
                    segment_start = segment_start.replace(tzinfo=timezone.utc)
                return observed >= segment_start
            except (TypeError, ValueError):
                return False

        for value_key, time_key, live_key, live_at, digits in (
            ("soc_pct", "soc_at", "public_live_soc_pct", "public_live_soc_at", 2),
            ("power_kw", "power_at", "public_live_power_kw", "public_live_power_at", 3),
            ("range_km", "range_at", "public_live_range_km", "public_live_range_at", 2),
            ("range_cltc_km", "range_cltc_at", "public_live_range_cltc_km", "public_live_range_cltc_at", 2),
        ):
            value, observed_at = _number(session.get(live_key)), session.get(live_at)
            if (value is not None and value >= 0 and observed_in_segment(observed_at)
                    and (observed_end is None or value_key == "soc_pct"
                         or observed_at <= observed_end.isoformat()
                         or (value_key == "power_kw" and value <= 0.05
                             and observed_at == session.get("public_end_zero_at")))):
                sample[value_key] = round(value, digits)
                sample[time_key] = observed_at
        # A separate SOC-derived series: never merge it into the integrated
        # power series. Draw points only at the actual SOC report timestamp.
        estimate = _number(session.get("public_estimated_battery_energy_kwh"))
        estimate_at = session.get("public_estimated_battery_energy_at")
        if estimate is not None and estimate > 0 and observed_in_segment(estimate_at):
            sample["estimated_battery_energy_kwh"] = round(estimate, 4)
            sample["estimated_battery_energy_at"] = estimate_at
        energy = _number(session.get("public_energy_kwh"))
        covered = _number(session.get("public_covered_seconds"))
        # The cumulative OTA observation remains known across a pause; anchor
        # it to the last actual integrated observation, never to the poll time.
        energy_at = session.get("public_energy_observed_at") or session.get("public_last_power_sample_at")
        if energy is not None and energy >= 0 and covered is not None and covered > 0 and observed_in_segment(energy_at):
            sample["energy_kwh"] = round(energy, 4)
            sample["energy_at"] = energy_at
        if not any(key in sample for key in ("soc_pct", "power_kw", "range_km", "range_cltc_km", "energy_kwh")):
            if not samples or observed_end is not None:
                return False
            sample["gap"] = True
        # Do not generate repeated samples when the provider has not reported
        # new data, even if the Home Assistant coordinator polls every 15 s.
        if samples:
            previous = samples[-1]
            if {k: v for k, v in previous.items() if k != "at"} == {k: v for k, v in sample.items() if k != "at"}:
                return False
        samples.append(sample)
        session["curve_samples"] = _compact_curve(samples)
        if len(samples) > _CURVE_LIMIT:
            session["curve_compacted"] = True
        return True

    def _refresh_public_live_telemetry(self, session: dict) -> bool:
        """Expose vehicle cable and power for the public session card.

        Never substitute domestic charger readings. Use the same freshness
        window as public start; unknown is distinct from disconnected/zero.
        """
        now = dt_util.utcnow()
        cable_keys = (CONF_PUBLIC_AC_CABLE_ENTITY, CONF_PUBLIC_DC_CABLE_ENTITY)
        configured = [key for key in cable_keys if self.config.get(key)]
        cables = [self._public_start_cable_state(key, now) for key in configured]
        connected = (True if True in cables else
                     False if cables and all(value is False for value in cables) else None)
        power_kw, power_at = self._public_curve_observation(CONF_PUBLIC_POWER_ENTITY, "power", now)
        soc, soc_at = self._public_curve_observation(CONF_PUBLIC_SOC_ENTITY, "soc", now)
        indicated_range, range_at = self._public_curve_observation(CONF_PUBLIC_RANGE_ENTITY, "distance", now)
        cltc_range, cltc_at = self._public_curve_observation(CONF_PUBLIC_RANGE_CLTC_ENTITY, "distance", now)
        # Separate informational snapshots from operational live samples.
        # Neither the curve, energy accumulator nor finalization reads these.
        display_soc, display_soc_at = self._public_curve_observation(CONF_PUBLIC_SOC_ENTITY, "soc", now, require_fresh=False)
        display_range, display_range_at = self._public_curve_observation(CONF_PUBLIC_RANGE_ENTITY, "distance", now, require_fresh=False)
        display_power, display_power_at = self._public_curve_observation(CONF_PUBLIC_POWER_ENTITY, "power", now, require_fresh=False)
        # Keep the last actually reported power separately from operational
        # power. Invalid/old data must never be treated as flowing energy.
        if display_power is None:
            display_power, display_power_at = session.get("public_display_power_kw"), session.get("public_display_power_at")
        charging_state = self.hass.states.get(self.config.get(CONF_PUBLIC_CHARGING_ENTITY)) if self.config.get(CONF_PUBLIC_CHARGING_ENTITY) else None
        charging_at = self._report_time(charging_state) if _state_is_fresh(charging_state, now, 600) else None
        charging = normalize_connection_state(charging_state.state) if charging_at is not None else None
        end_changed = update_public_end_observation(
            session, now=now, power=power_kw, power_at=power_at,
            charging=charging, charging_at=charging_at, soc=soc, soc_at=soc_at,
        )
        observed_end = observed_public_end(session, now)
        values = {
            "public_display_power_kw": display_power, "public_display_power_at": display_power_at,
            "public_display_soc_pct": display_soc, "public_display_soc_at": display_soc_at,
            "public_display_range_km": display_range, "public_display_range_at": display_range_at,
            "public_vehicle_cable_connected": connected,
            "public_live_power_kw": power_kw, "public_live_power_at": power_at,
            "public_live_soc_pct": soc, "public_live_soc_at": soc_at,
            "public_live_range_km": indicated_range, "public_live_range_at": range_at,
            "public_live_range_cltc_km": cltc_range, "public_live_range_cltc_at": cltc_at,
            "public_range_configured": bool(self.config.get(CONF_PUBLIC_RANGE_ENTITY)),
        }
        if soc is not None and soc_at:
            # Keep the generic live SOC sensor in sync, without changing the
            # fixed initial or unset final SOC. Retain the latest observation
            # separately from the nullable live reading when OTA becomes stale.
            previous_at = session.get("public_soc_last_at")
            if not previous_at or soc_at >= previous_at:
                values.update(public_soc_last=soc, public_soc_last_at=soc_at, soc_last=soc, soc_last_at=soc_at)
            # OTA batches are not atomic: the connector/start flags may arrive
            # before an unchanged SOC report refreshes its timestamp. Accept the
            # missing initial SOC only within the confirmed start batch, never
            # rewrite a known start or retrospectively use later charging SOC.
            if session.get("soc_start") is None:
                try:
                    started = datetime.fromisoformat(session.get("started_at") or "")
                    observed = datetime.fromisoformat(soc_at)
                    if started.tzinfo is None:
                        started = started.replace(tzinfo=timezone.utc)
                    if observed.tzinfo is None:
                        observed = observed.replace(tzinfo=timezone.utc)
                    same_batch = 0 <= (observed - started).total_seconds() <= 10 and 0 <= (now - started).total_seconds() <= 10
                except (TypeError, ValueError):
                    same_batch = False
                if same_batch:
                    values.update(soc_start=soc, public_soc_start=soc)
                    samples = session.get("curve_samples")
                    if isinstance(samples, list) and samples and "soc_pct" not in samples[0]:
                        samples[0].update(soc_pct=round(soc, 2), soc_at=soc_at)
        # A session restored from an earlier version can have a valid OTA
        # accumulator but a stale generic energy value. Reuse its proven
        # coverage; do not manufacture a reading from an empty accumulator.
        covered = _number(str(session.get("public_covered_seconds")))
        integrated = _number(str(session.get("public_energy_kwh")))
        if covered is not None and covered > 0 and integrated is not None and integrated >= 0:
            values.update(energy_kwh=integrated, energy_valid=True)
        # Freeze the reference capacity for the session, including resumed
        # sessions from older versions that did not have this field yet.
        if "public_estimate_capacity_kwh" not in session:
            values["public_estimate_capacity_kwh"] = _number(self.config.get(CONF_BATTERY_REFERENCE_CAPACITY_KWH))
        capacity = values.get("public_estimate_capacity_kwh", session.get("public_estimate_capacity_kwh"))
        initial = values.get("soc_start", session.get("soc_start"))
        previous_estimate_at = session.get("public_estimated_battery_energy_at")
        if (soc is not None and soc_at and (not previous_estimate_at or soc_at >= previous_estimate_at)
                and (observed_end is None or soc_at <= (observed_end + timedelta(seconds=60)).isoformat())):
            estimate = estimate_public_battery_gain_kwh(capacity, initial, soc)
            values.update(
                public_estimated_battery_energy_kwh=estimate,
                public_estimated_battery_energy_at=soc_at,
                public_estimated_battery_energy_status="in_progress" if estimate is not None else "unavailable",
            )
        changed = any(key not in session or session[key] != value for key, value in values.items())
        session.update(values)
        return changed or end_changed

    def _public_cable_state(
        self, key: str, now: datetime | None = None
    ) -> bool | None:
        """Return a configured cable state; an unconfigured cable type is absent."""
        if not self.config.get(key):
            return None
        return self._public_entity_value(key, now)

    def _public_stop_is_confirmed(self) -> bool:
        """Confirm unplug using every configured cable signal, never missing telemetry."""
        if not any(self.config.get(key) for key in (
            CONF_PUBLIC_AC_CABLE_ENTITY,
            CONF_PUBLIC_DC_CABLE_ENTITY,
        )):
            return False

        # A fresh positive vehicle-side power reading vetoes an OFF/unplug
        # snapshot: the session must not consolidate while transfer is proven.
        power_entity = self.config.get(CONF_PUBLIC_POWER_ENTITY)
        power_state = self.hass.states.get(power_entity) if power_entity else None
        now = dt_util.utcnow()
        if _state_is_fresh(power_state, now, 180):
            raw_power = _number(power_state.state)
            unit = (power_state.attributes.get("unit_of_measurement") or "").strip()
            if raw_power is not None and raw_power >= 0:
                try:
                    power_kw = convert_unit(raw_power, "power", unit, "kW")
                except ValueError:
                    power_kw = None
                if power_kw is not None and power_kw > 0.05:
                    return False

        # An unconfigured connector type is not missing telemetry: it is
        # outside this installation's signal set. Treat it as absent for the
        # stop signature, while preserving None for configured-but-unavailable
        # sensors so they can never confirm an unplug.
        ac_configured = bool(self.config.get(CONF_PUBLIC_AC_CABLE_ENTITY))
        dc_configured = bool(self.config.get(CONF_PUBLIC_DC_CABLE_ENTITY))
        return public_stop_is_confirmed(
            vehicle_charging=self._public_entity_value(CONF_PUBLIC_CHARGING_ENTITY),
            ac_cable_connected=(
                self._public_cable_state(CONF_PUBLIC_AC_CABLE_ENTITY)
                if ac_configured else False
            ),
            dc_cable_connected=(
                self._public_cable_state(CONF_PUBLIC_DC_CABLE_ENTITY)
                if dc_configured else False
            ),
        )

    def _public_start_cable_state(self, key: str, now=None) -> bool | None:
        """Return a connector state only when its report is recent and usable."""
        entity_id = self.config.get(key)
        if not entity_id:
            return False
        now = now or dt_util.utcnow()
        state = self.hass.states.get(entity_id)
        if not _state_is_fresh(state, now, 600):
            return None
        return normalize_connection_state(state.state)

    def _public_start_snapshot_is_fresh(self, now=None) -> bool:
        """Require fresh primary signals and at least one fresh cable report."""
        now = now or dt_util.utcnow()
        # Vehicle telemetry must be fresh, and the domestic charger cable must
        # explicitly report disconnected to distinguish a public session.
        # domestic charger charging/power/energy telemetry is never part of this gate.
        charging_entity = self.config.get(CONF_PUBLIC_CHARGING_ENTITY)
        charging_state = self.hass.states.get(charging_entity) if charging_entity else None
        if not _state_is_fresh(charging_state, now, 600):
            return False
        domestic_entity = self.config.get(CONF_PLUGGED_ENTITY)
        domestic_state = self.hass.states.get(domestic_entity) if domestic_entity else None
        # A stable disconnected wallbox may publish only when its state changes.
        # Do not require repeated OFF reports, or depend on unrelated charger
        # telemetry. Still reject missing, invalid, connected or restored states.
        if (domestic_state is None
                or normalize_connection_state(domestic_state.state) is not False
                or getattr(domestic_state, "attributes", {}).get("restored")):
            return False

        cable_keys = [
            key for key in (CONF_PUBLIC_AC_CABLE_ENTITY, CONF_PUBLIC_DC_CABLE_ENTITY)
            if self.config.get(key)
        ]
        if not cable_keys:
            return False
        # AC/DC classification may remain unknown when one connector entity
        # is unavailable. A fresh report from the other connector is enough
        # to establish that the public cable is present.
        return any(
            _state_is_fresh(self.hass.states.get(self.config.get(key)), now, 600)
            for key in cable_keys
        )

    def _public_stop_snapshot_is_fresh(self, now=None) -> bool:
        """Require fresh reports from charging and each configured cable sensor."""
        now = now or dt_util.utcnow()
        keys = [CONF_PUBLIC_CHARGING_ENTITY]
        cable_keys = [
            key for key in (CONF_PUBLIC_AC_CABLE_ENTITY, CONF_PUBLIC_DC_CABLE_ENTITY)
            if self.config.get(key)
        ]
        if not cable_keys:
            return False
        keys.extend(cable_keys)
        for key in keys:
            entity_id = self.config.get(key)
            state = self.hass.states.get(entity_id) if entity_id else None
            if not _state_is_fresh(state, now, 600):
                return False
        return True

    def _check_public_stop_timeout(self) -> bool:
        """Finalize only after a fresh public stop signature stays stable for 30s."""
        session = self.data.get("session")
        if session is None or session.get("location_type") != "public":
            return False
        now = dt_util.utcnow()
        candidate = session.get("public_stop_candidate_at")
        if not candidate:
            # After a restart the old candidate is deliberately discarded.
            # Re-arm it only from a complete, recently reported OFF snapshot.
            if (
                self._public_stop_snapshot_is_fresh(now)
                and self._public_stop_is_confirmed()
            ):
                session["public_stop_candidate_at"] = now.isoformat()
            return False
        if not public_stop_is_stable(candidate, now=now, confirmation_seconds=30):
            # Invalid persisted timestamps are discarded rather than blocking
            # the session lifecycle indefinitely.
            try:
                datetime.fromisoformat(candidate)
            except (TypeError, ValueError):
                session.pop("public_stop_candidate_at", None)
            return False
        if (
            not self._public_stop_snapshot_is_fresh(now)
            or not self._public_stop_is_confirmed()
        ):
            session.pop("public_stop_candidate_at", None)
            return False
        self._finalize_public_session()
        return True

    def _capture_public_energy_meter(
        self, session: dict, state, *, allow_initial_baseline: bool = False
    ) -> bool:
        """Capture a fresh public charger-output energy counter observation."""
        meter_entity = self.config.get(CONF_PUBLIC_ENERGY_ENTITY)
        meter_mode = self.config.get(CONF_PUBLIC_ENERGY_MODE, "session")

        if allow_initial_baseline:
            # Bind the baseline to the exact entity and counter semantics used
            # when this session began. A later options change must never reuse
            # the old numeric baseline against a different meter.
            session["public_meter_source_entity"] = meter_entity
            session["public_meter_mode"] = meter_mode
        elif (
            session.get("public_meter_source_changed")
            or session.get("public_meter_source_entity") != meter_entity
            or session.get("public_meter_mode") != meter_mode
        ):
            session["energy_input_valid"] = False
            session["public_energy_valid"] = False
            session["measurement_quality"] = "partial"
            session["public_meter_source_changed"] = True
            return False

        if state is None or state.state in ("unknown", "unavailable"):
            if allow_initial_baseline:
                session["public_meter_baseline_missing"] = True
            session["energy_input_valid"] = False
            session["public_energy_valid"] = False
            session["measurement_quality"] = "partial"
            return False
        observed_at = (
            getattr(state, "last_reported", None)
            or getattr(state, "last_updated", None)
        )
        accepted = capture_public_meter_reading(
            session,
            state.state,
            state.attributes.get("unit_of_measurement"),
            observed_at,
            mode=meter_mode,
            now=dt_util.utcnow(),
            allow_initial_baseline=allow_initial_baseline,
        )
        if not accepted:
            if allow_initial_baseline:
                session["public_meter_baseline_missing"] = True
            session["energy_input_valid"] = False
            session["public_energy_valid"] = False
            session["measurement_quality"] = "partial"
        return accepted

    def _public_entity_value_from_id(self, entity_id: str | None) -> bool | None:
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        return normalize_connection_state(state.state)

    def _public_number(self, config_key: str, dimension: str, target_unit: str) -> float | None:
        """Normalize fresh public electrical telemetry independently of brand and units."""
        entity_id = self.config.get(config_key)
        state = self.hass.states.get(entity_id) if entity_id else None
        if not _state_is_fresh(state, dt_util.utcnow(), 600):
            return None
        value = _number(state.state)
        if value is None or (dimension == "voltage" and value < 0):
            return None
        try:
            return convert_unit(value, dimension, getattr(state, "attributes", {}).get("unit_of_measurement") or "", target_unit)
        except ValueError:
            return None

    def _finalize_public_session(self) -> None:
        """Commit a public session without invoking domestic charger finalization."""
        session = self.data.get("session")
        if session is None or session.get("location_type") != "public":
            return
        now = dt_util.utcnow()
        completed_at = now.isoformat()
        self._refresh_public_live_telemetry(session)
        if session.get("state_last_accounted_at"):
            self._update_normalized_session_state()
        observed_end = observed_public_end(session, now)
        ended_at = observed_end.isoformat() if observed_end is not None else completed_at
        # Force the final observed snapshot before clearing the OTA baseline.
        self._capture_public_curve_sample(session, force=True)
        # Close the final OTA interval at the lifecycle boundary and clear any
        # persisted pause marker; never leave an open interval in session data.
        mark_public_power_discontinuity(session, ended_at, reason="stop")
        session["ended_at"] = ended_at
        session["completed_at"] = completed_at
        if observed_end is not None:
            session["public_consolidation_delay_seconds"] = round((now - observed_end).total_seconds(), 1)
            session["public_disconnect_observed_at"] = session.get("public_stop_candidate_at")
        session["status"] = "completed"
        # A retained numeric SOC is not necessarily a current endpoint.
        # Only accept a final vehicle SOC observation when its own report
        # timestamp is fresh; otherwise efficiency must remain unavailable.
        public_soc_entity = self.config.get(CONF_PUBLIC_SOC_ENTITY)
        public_soc_state = (
            self.hass.states.get(public_soc_entity)
            if public_soc_entity else None
        )
        public_soc_end = (
            _soc_from_state(public_soc_state)
            if _state_is_fresh(public_soc_state, dt_util.utcnow(), 600)
            else None
        )
        if observed_end is not None:
            # Do not replace endpoint SOC with a later report after unplug/driving.
            public_soc_end = session.get("public_end_soc")
        session["public_soc_end"] = public_soc_end
        session["soc_end"] = public_soc_end
        # Only label this as a final estimate when the final SOC itself is
        # available. Otherwise retain the last observed net gain as partial.
        if public_soc_end is not None:
            estimate = estimate_public_battery_gain_kwh(
                session.get("public_estimate_capacity_kwh"), session.get("soc_start"), public_soc_end
            )
            session["public_estimated_battery_energy_kwh"] = estimate
            session["public_estimated_battery_energy_status"] = "final" if estimate is not None else "unavailable"
        elif session.get("public_estimated_battery_energy_kwh") is not None:
            session["public_estimated_battery_energy_status"] = "partial"
        session.update(public_energy_quality(session, ended_at=ended_at))
        session["energy_kwh"] = session["energy_kwh"]
        # A first OTA sample is only an integration baseline, not measured energy.
        session["energy_valid"] = float(session.get("public_covered_seconds", 0.0) or 0.0) > 0
        session["energy_source"] = "vehicle_ota_power_integration"
        # Vehicle-side OTA power remains separate from the charger-side meter.
        # A configured public meter is the only accepted denominator for
        # public efficiency. OTA power remains a separate vehicle-side metric.
        finalize_public_meter_measurement(session, now=dt_util.utcnow())
        if not session.get("energy_measurement_point_verified"):
            session["energy_measurement_point"] = None
        session["categorized_energy_efficiency"] = calculate_categorized_session_efficiency(
            session,
            getattr(self, "config", {}).get(CONF_BATTERY_REFERENCE_CAPACITY_KWH),
        )
        self.data["categorized_energy_efficiency"] = session["categorized_energy_efficiency"]
        session["dc_forecast_bands"] = observed_dc_bands(session)
        record = dict(session)
        record["session_id"] = record["started_at"]
        self.data["latest"] = record
        # The Store persists the active session and history as one snapshot,
        # but a restored/legacy snapshot may already contain the committed
        # session while still carrying its active copy. Use the stable start
        # timestamp as the idempotency key and replace, never append twice.
        history = self.data.get("history", [])
        if not isinstance(history, list):
            history = []
        session_id = record["session_id"]
        history = [
            old_record for old_record in history
            if not isinstance(old_record, dict)
            or old_record.get("session_id") != session_id
        ]
        self.data["history"] = ([record] + history)[:MAX_HISTORY]
        for old_record in self.data["history"][20:]:
            if isinstance(old_record, dict):
                old_record.pop("curve_samples", None)
        self.data["session"] = None
        self.data["status"] = "idle"
        self.data["diagnostic"] = "Carga pública consolidada"
        self._refresh_battery_health()
        refresh_task = getattr(self,"_public_refresh_task",None)
        if refresh_task is not None and not refresh_task.done() and refresh_task is not asyncio.current_task():
            refresh_task.cancel()

    async def async_correct_session_location(self, session_id: str, location_type: str) -> bool:
        """Manually correct a completed session's domestic/public classification."""
        if location_type not in ("domestic", "public"):
            raise ValueError("location_type must be domestic or public")
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("session_id is required")

        matches = [
            record for record in self.data.get("history", [])
            if isinstance(record, dict) and (record.get("session_id") or record.get("started_at")) == session_id
        ]
        if not matches:
            return False

        record = matches[0]
        record.setdefault("session_id", session_id)
        if record.get("ended_at") is None:
            return False
        previous = record.get("location_type")
        if previous == location_type and record.get("classification_source") == "manual":
            return True

        if previous not in ("domestic", "public"):
            previous = "unknown"
        corrected_at = dt_util.utcnow().isoformat()
        record.setdefault("original_location_type", previous)
        record["location_type"] = location_type
        record["classification_source"] = "manual"
        record["location_manually_corrected"] = True
        record["location_corrected_at"] = corrected_at
        # Location correction must not rewrite the independently observed
        # connector type (AC/DC). Missing category evidence stays unknown.
        # Recalculate from the session's own persisted measurements only. The
        # calculator rejects missing/invalid charger-side energy and unknown
        # measurement boundaries; public OTA energy is never promoted.
        record["categorized_energy_efficiency"] = calculate_categorized_session_efficiency(
            record, getattr(self, "config", {}).get(CONF_BATTERY_REFERENCE_CAPACITY_KWH)
        )

        latest = self.data.get("latest")
        if isinstance(latest, dict) and (latest.get("session_id") or latest.get("started_at")) == session_id:
            latest.update({
                "original_location_type": record["original_location_type"],
                "location_type": location_type,
                "charging_type": record.get("charging_type"),
                "classification_source": "manual",
                "location_manually_corrected": True,
                "location_corrected_at": corrected_at,
                "categorized_energy_efficiency": record["categorized_energy_efficiency"],
            })
            # Keep the coordinator-level compatibility snapshot in sync.
            # Generic efficiency sensors prefer this field over the latest record.
            self.data["categorized_energy_efficiency"] = record["categorized_energy_efficiency"]

        self._refresh_battery_health()
        self.async_set_updated_data(self.data)
        await self._async_save()
        return True

    async def async_correct_session_charging_type(self, session_id: str, charging_type: str) -> bool:
        """Correct AC/DC on a closed domestic or public session, without changing its location."""
        if charging_type not in ("ac", "dc", "unknown"):
            raise ValueError("charging_type must be ac, dc or unknown")
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("session_id is required")
        active = self.data.get("session")
        if isinstance(active, dict) and (active.get("session_id") or active.get("started_at")) == session_id:
            return False
        records = [
            item for item in self.data.get("history", [])
            if isinstance(item, dict) and (item.get("session_id") or item.get("started_at")) == session_id
        ]
        if len(records) != 1:
            return False
        record = records[0]
        if (record.get("status") != "completed" or not record.get("ended_at")
                or record.get("location_type") not in ("domestic", "public")):
            return False
        previous = record.get("charging_type")
        previous = previous if previous in ("ac", "dc") else "unknown"
        if previous == charging_type:
            return True

        # User classification alone never establishes or changes a meter's
        # physical measurement boundary. Keep raw energy, cost, ticket, SOC
        # and curve untouched, and require independent evidence for efficiency.
        record.setdefault("session_id", session_id)
        record.setdefault("original_charging_type", previous)
        record.update(
            charging_type=charging_type,
            charging_type_classification_source="manual",
            charging_type_manually_corrected=True,
            charging_type_corrected_at=dt_util.utcnow().isoformat(),
        )
        result = calculate_categorized_session_efficiency(
            record, getattr(self, "config", {}).get(CONF_BATTERY_REFERENCE_CAPACITY_KWH)
        )
        record["categorized_energy_efficiency"] = result
        latest = self.data.get("latest")
        if isinstance(latest, dict) and (latest.get("session_id") or latest.get("started_at")) == session_id:
            latest.update({key: record[key] for key in (
                "session_id", "original_charging_type", "charging_type",
                "charging_type_classification_source", "charging_type_manually_corrected",
                "charging_type_corrected_at", "categorized_energy_efficiency",
            )})
            if not self.data.get("session"):
                self.data["categorized_energy_efficiency"] = result
        self._refresh_battery_health()
        self.async_set_updated_data(self.data)
        await self._async_save()
        return True

    def _confirm_domestic_transfer_end_soc(self, record: dict) -> bool:
        """Upgrade quality only from retained session evidence; never change SOC itself."""
        if record.get("soc_end_quality") not in ("provisional", "confirmed"):
            return False
        reference = getattr(self, "config", {}).get(CONF_BATTERY_REFERENCE_CAPACITY_KWH)
        evidence = _domestic_transfer_end_soc_evidence(record, reference)
        if evidence is None:
            return False
        transfer_end, observed = evidence
        record.update(
            domestic_transfer_end_at=transfer_end.isoformat(),
            soc_end_quality="confirmed",
            soc_end_observed_at=observed.isoformat(),
            soc_end_confirmation_basis="observed_transfer_end",
        )
        return True

    def _repair_domestic_end_soc_quality(self) -> bool:
        """Repair provisional historical endpoints only when the stored curve proves them."""
        changed = False
        latest = self.data.get("latest")
        records = [*self.data.get("history", []), latest]
        capacity = getattr(self, "config", {}).get(CONF_BATTERY_REFERENCE_CAPACITY_KWH)
        for record in records:
            if (not isinstance(record, dict) or record.get("status") != "completed"
                    or record.get("soc_end_quality") != "provisional"):
                continue
            if not self._confirm_domestic_transfer_end_soc(record):
                continue
            record["energy_efficiency"] = calculate_session_efficiency(record, capacity)
            record["categorized_energy_efficiency"] = calculate_categorized_session_efficiency(record, capacity)
            changed = True
        if (changed and isinstance(latest, dict) and self.data.get("session") is None
                and latest.get("soc_end_confirmation_basis") == "observed_transfer_end"):
            self.data["energy_efficiency"] = latest["energy_efficiency"]
            self.data["categorized_energy_efficiency"] = latest["categorized_energy_efficiency"]
        return changed

    def _migrate_historical_efficiency_metadata(self) -> bool:
        """Backfill only category metadata proven by persisted session evidence."""
        changed = False
        records = list(self.data.get("history", []))
        latest = self.data.get("latest")
        if isinstance(latest, dict):
            records.append(latest)
        for record in records:
            if not isinstance(record, dict):
                continue
            location = record.get("location_type")
            charging_type = record.get("charging_type")
            # A domestic wallbox is AC. Never infer public AC/DC from power,
            # duration, cost, or OTA vehicle telemetry.
            # Leave genuinely legacy/unclassified records byte-for-byte intact.
            # Backfill only when category and physical charger-side boundary
            # are both explicit in the persisted session.
            if (location, charging_type) not in (
                ("domestic", "ac"), ("domestic", "dc"), ("public", "ac"), ("public", "dc")
            ):
                continue
            expected_points = {
                ("domestic", "ac"): "domestic_ac_meter",
                ("domestic", "dc"): "domestic_dc_output",
                ("public", "ac"): "public_ac_output",
                ("public", "dc"): "public_dc_output",
            }
            if record.get("energy_measurement_point") != expected_points[(location, charging_type)]:
                continue
            # Migration is a metadata backfill, not a way to rewrite an
            # unverified historical measurement as a categorized result.
            # Leave records with absent/false verification untouched.
            if record.get("energy_measurement_point_verified") is not True:
                continue
            result = calculate_categorized_session_efficiency(
                record, getattr(self, "config", {}).get(CONF_BATTERY_REFERENCE_CAPACITY_KWH)
            )
            if result != record.get("categorized_energy_efficiency"):
                record["categorized_energy_efficiency"] = result
                changed = True
            # Keep the generic HA efficiency entity aligned when the migrated
            # record is also the latest completed session, even if the latest
            # snapshot already had an equivalent result of its own.
            latest_record = self.data.get("latest")
            record_id = record.get("session_id") or record.get("started_at")
            latest_id = (
                latest_record.get("session_id") or latest_record.get("started_at")
                if isinstance(latest_record, dict) else None
            )
            if record_id and record_id == latest_id:
                if latest_record.get("categorized_energy_efficiency") != result:
                    latest_record["categorized_energy_efficiency"] = result
                    changed = True
                if self.data.get("categorized_energy_efficiency") != result:
                    self.data["categorized_energy_efficiency"] = result
                    changed = True
        if changed:
            self.data["historical_efficiency_migration_version"] = 1
        return changed

    async def async_set_public_session_cost(self, session_id: str, cost_eur: float | None) -> bool:
        """Set or clear the manually entered cost of a consolidated public session."""
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("session_id is required")
        if cost_eur is not None:
            try:
                cost_eur = float(cost_eur)
            except (TypeError, ValueError):
                raise ValueError("cost_eur must be a non-negative number or None") from None
            if not (cost_eur == cost_eur and abs(cost_eur) != float("inf")) or cost_eur < 0:
                raise ValueError("cost_eur must be a finite non-negative number")

        matches = [
            record for record in self.data.get("history", [])
            if isinstance(record, dict)
            and (record.get("session_id") or record.get("started_at")) == session_id
        ]
        if not matches:
            return False
        record = matches[0]
        if record.get("ended_at") is None or record.get("location_type") != "public":
            return False

        previous = record.get("public_cost_eur")
        if previous is not None:
            try:
                previous = float(previous)
            except (TypeError, ValueError):
                previous = None
        if previous == cost_eur:
            return True

        record["public_cost_eur"] = cost_eur
        if cost_eur is None:
            record.pop("public_cost_entered_at", None)
        else:
            record["public_cost_entered_at"] = dt_util.utcnow().isoformat()

        latest = self.data.get("latest")
        if isinstance(latest, dict) and (
            (latest.get("session_id") or latest.get("started_at")) == session_id
        ):
            latest["public_cost_eur"] = cost_eur
            if cost_eur is None:
                latest.pop("public_cost_entered_at", None)
            else:
                latest["public_cost_entered_at"] = record["public_cost_entered_at"]

        self.async_set_updated_data(self.data)
        await self._async_save()
        return True

    async def async_set_public_session_receipt_energy(self, session_id: str, energy_kwh: float | None) -> bool:
        """Set or clear a completed public charge's independent ticket kWh."""
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("session_id is required")
        if energy_kwh is not None:
            if isinstance(energy_kwh, bool):
                raise ValueError("energy_kwh must be a positive number or None")
            value = _number(energy_kwh)
            if value is None or value <= 0:
                raise ValueError("energy_kwh must be a finite positive number")
            energy_kwh = value
        record = next((
            item for item in self.data.get("history", [])
            if isinstance(item, dict) and (item.get("session_id") or item.get("started_at")) == session_id
        ), None)
        if (record is None or record.get("location_type") != "public"
                or record.get("status") != "completed" or not record.get("ended_at")):
            return False
        if record.get("public_receipt_energy_kwh") == energy_kwh:
            return True

        record["public_receipt_energy_kwh"] = energy_kwh
        if energy_kwh is None:
            record.pop("public_receipt_energy_entered_at", None)
        else:
            record["public_receipt_energy_entered_at"] = dt_util.utcnow().isoformat()
        result = calculate_categorized_session_efficiency(
            record, self.config.get(CONF_BATTERY_REFERENCE_CAPACITY_KWH)
        )
        record["categorized_energy_efficiency"] = result
        latest = self.data.get("latest")
        if isinstance(latest, dict) and (latest.get("session_id") or latest.get("started_at")) == session_id:
            latest["public_receipt_energy_kwh"] = energy_kwh
            if energy_kwh is None:
                latest.pop("public_receipt_energy_entered_at", None)
            else:
                latest["public_receipt_energy_entered_at"] = record["public_receipt_energy_entered_at"]
            latest["categorized_energy_efficiency"] = result
            if not self.data.get("session"):
                self.data["categorized_energy_efficiency"] = result
        self._refresh_battery_health()
        self.async_set_updated_data(self.data)
        await self._async_save()
        return True

    def _domestic_efficiency_metadata(self) -> dict:
        """Capture domestic environment and connector classification without guessing.

        A confirmed domestic charger home-wallbox session is AC by construction. Public
        sessions still require the vehicle's dedicated AC/DC cable signals;
        unknown public connector telemetry is never inferred.
        """
        location = classify_environment(
            domestic_charging=self._public_entity_value_from_id(
                self.config.get(CONF_CHARGING_ENTITY)
            ),
            vehicle_charging=self._public_entity_value(CONF_PUBLIC_CHARGING_ENTITY),
            domestic_cable_connected=self._public_entity_value_from_id(
                self.config.get(CONF_PLUGGED_ENTITY)
            ),
            vehicle_cable_connected=(
                True
                if self._public_entity_value(CONF_PUBLIC_AC_CABLE_ENTITY) is True
                or self._public_entity_value(CONF_PUBLIC_DC_CABLE_ENTITY) is True
                else False
                if self._public_entity_value(CONF_PUBLIC_AC_CABLE_ENTITY) is False
                and self._public_entity_value(CONF_PUBLIC_DC_CABLE_ENTITY) is False
                else None
            ),
        )
        charging_type = (
            "ac" if location == "domestic" else classify_charging_type(
                ac_cable_connected=self._public_entity_value(CONF_PUBLIC_AC_CABLE_ENTITY),
                dc_cable_connected=self._public_entity_value(CONF_PUBLIC_DC_CABLE_ENTITY),
            )
        )
        return {
            "location_type": location,
            "charging_type": charging_type,
            "classification_source": "automatic",
            "location_manually_corrected": False,
            "energy_source": "configured_energy_entity",
            "energy_source_entity": self.config.get(CONF_ENERGY_ENTITY),
            "energy_input_method": (
                "domestic_charger_cumulative_counter"
                if self.config.get(CONF_ENERGY_MODE) == ENERGY_MODE_CUMULATIVE
                else "domestic_charger_session_counter"
            ),
            # The user confirmed this configured domestic charger entity measures energy
            # delivered by the wallbox to the vehicle (charger-side AC boundary).
            "energy_measurement_point": "domestic_ac_meter",
            "energy_measurement_point_verified": True,
        }

    def _start_session(self) -> None:
        """Start a session with only valid available baselines."""
        now = dt_util.utcnow().isoformat()
        # Session baseline uses the latest valid SOC retained by Home Assistant,
        # even if the vehicle has not refreshed it recently. Freshness remains
        # relevant for live/final observations, but must not erase a known start.
        soc = self._read_soc(require_fresh=False)
        soc_entity = self.config.get(CONF_SOC_ENTITY)
        soc_state = self.hass.states.get(soc_entity) if soc_entity else None
        soc_at = _timestamp(getattr(soc_state, "last_reported", None) or getattr(soc_state, "last_updated", None))
        fresh_start = bool(soc_at and 0 <= (datetime.fromisoformat(now) - soc_at).total_seconds() <= 300
                           and not soc_state.attributes.get("restored"))
        # Capture the last-known odometer even if the vehicle has not recently
        # reported it. Mileage entities commonly remain unchanged while parked;
        # rejecting a retained numeric value leaves odometer_start_km unset and
        # makes later increases impossible to validate.
        odo = self._read_odometer(require_fresh=False)
        energy_reading = self._read_energy_kwh()
        dc_energy_reading = self._read_dc_energy_kwh()
        energy_baseline = (
            energy_reading
            if self.config.get(CONF_ENERGY_MODE) == ENERGY_MODE_CUMULATIVE
            else 0.0
        )
        self.data["session"] = {
            "started_at": now,
            "ended_at": None,
            "state_last_accounted_at": now,
            "state_durations_seconds": {"charging": 0.0, "paused": 0.0, "stop": 0.0},
            **self._domestic_efficiency_metadata(),
            "soc_start": soc if _valid_soc(soc) else None,
            "soc_start_quality": ("confirmed" if fresh_start else "provisional") if _valid_soc(soc) else "missing",
            "soc_start_observed_at": soc_at.isoformat() if soc_at and _valid_soc(soc) else None,
            "soc_max": soc if _valid_soc(soc) else None,
            "soc_last": None,
            "soc_last_at": None,
            "soc_end": None,
            "energy_kwh": 0.0,
            "energy_valid": False,
            "energy_meter_complete": energy_reading is not None,
            "energy_baseline_kwh": energy_baseline,
            "odometer_start_km": odo,
            "odometer_end_km": None,
            "price_per_kwh": self._read_session_price(),
            "price_source": self.config.get(CONF_PRICE_MODE, "manual"),
            "currency": self._currency_code(),
            "cost": None,
            "cost_complete": bool(self.config.get("tariff_periods")) or self._read_session_price() is not None,
            "unpriced_energy_kwh": 0.0,
            "priced_energy_kwh": 0.0,
            "known_cost": None,
            "status": "charging",
            "tariff_breakdown": {},
            "tariff_estimated": False,
            # Cumulative counters start from their current total. A fresh
            # session counter already includes energy delivered since its reset,
            # so count it from zero; if unavailable at start, the first later
            # reading remains a baseline and is not guessed retroactively.
            "last_energy_sample_kwh": (
                energy_reading
                if self.config.get(CONF_ENERGY_MODE) == ENERGY_MODE_CUMULATIVE
                else (0.0 if energy_reading is not None else None)
            ),
            "last_energy_sample_at": now if energy_reading is not None else None,
            "dc_energy_kwh": 0.0,
            "dc_energy_valid": False,
            "dc_energy_complete": dc_energy_reading is not None,
            "dc_energy_source_entity": self.config.get(CONF_DC_ENERGY_ENTITY),
            "dc_energy_baseline_kwh": (
                dc_energy_reading
                if self.config.get(CONF_DC_ENERGY_MODE, "session") == ENERGY_MODE_CUMULATIVE
                else 0.0
            ),
            "last_dc_energy_sample_kwh": (
                dc_energy_reading
                if self.config.get(CONF_DC_ENERGY_MODE, "session") == ENERGY_MODE_CUMULATIVE
                else (0.0 if dc_energy_reading is not None else None)
            ),
            "last_dc_energy_sample_at": now if dc_energy_reading is not None else None,
            "power_samples": [],
            # Independent telemetry stream: tariff allocation consumes and trims
            # power_samples, while learning needs the full session timeline.
            "learning_power_samples": [],
            "price_samples": [],
        }
        self._capture_initial_tariff_prices(self.data["session"], now)
        self.data["status"] = "charging"
        self.data["diagnostic"] = "Sesión iniciada"
        power_entity = self.config.get(CONF_POWER_ENTITY)
        power_state = self.hass.states.get(power_entity) if power_entity else None
        initial_power = (
            self._read_power_kw()
            if _state_is_fresh(power_state, dt_util.utcnow(), 180)
            else None
        )
        if initial_power is not None:
            initial_sample = {"at": now, "power_kw": initial_power}
            self.data["session"]["power_samples"].append(initial_sample)
            self.data["session"]["learning_power_samples"].append(initial_sample.copy())
        if (
            self.config.get(CONF_ENERGY_MODE) != ENERGY_MODE_CUMULATIVE
            and energy_reading is not None
        ):
            self._capture_measurements(
                self.config[CONF_ENERGY_ENTITY],
                str(energy_reading * 1000 if self._energy_unit_is_wh() else energy_reading),
            )
        if (
            self.config.get(CONF_DC_ENERGY_ENTITY)
            and dc_energy_reading is not None
            and self.config.get(CONF_DC_ENERGY_MODE, "session") != ENERGY_MODE_CUMULATIVE
        ):
            self._capture_dc_energy_measurement(dc_energy_reading)
        self._capture_curve_sample(force=True)
        # If the trigger-time snapshot was unavailable but the forced first
        # curve sample contains a fresh SOC observation, use that same
        # session-start observation as the immutable initial battery value.
        if self.data["session"].get("soc_start") is None:
            initial_curve = self.data["session"].get("curve_samples") or []
            if initial_curve and _valid_soc(initial_curve[0].get("soc_pct")):
                initial_soc = initial_curve[0]["soc_pct"]
                self.data["session"]["soc_start"] = initial_soc
                self.data["session"]["soc_start_quality"] = "confirmed"
                self.data["session"]["soc_max"] = initial_soc
        self._refresh_energy_efficiency()

    def _energy_unit_is_wh(self) -> bool:
        """Return whether the configured energy sensor reports Wh."""
        entity_id = self.config.get(CONF_ENERGY_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        return bool(
            state
            and (state.attributes.get("unit_of_measurement") or "").strip().lower() == "wh"
        )

    def _stop_session(self, *, reason: str = "charger_stopped") -> None:
        """Mark session ended; do not finalize until configured criteria pass."""
        session = self.data["session"]
        # An explicit all-stopped transition is a hard boundary for power learning.
        # It prevents a short pause without a zero-W sensor report from being
        # counted as continuous charging.
        now = dt_util.utcnow()
        observed_at = now.isoformat()

        # Flush the final interval before closing the session timeline. The
        # pending-finalization state is a lifecycle boundary, not a charging
        # duration bucket.
        previous_state = session.get("normalized_state") or session.get("status") or "charging"
        accounted_at = session.get("state_last_accounted_at")
        if accounted_at:
            try:
                last_at = datetime.fromisoformat(accounted_at)
                if last_at.tzinfo is None:
                    last_at = last_at.replace(tzinfo=timezone.utc)
                elapsed = max(0.0, min(120.0, (now - last_at).total_seconds()))
                buckets = session.setdefault("state_durations_seconds", {
                    "charging": 0.0, "paused": 0.0, "stop": 0.0,
                })
                pending_pause = max(
                    0.0, _number(session.get("pause_pending_seconds")) or 0.0
                )
                if previous_state == "charging" and session.get("pause_started_at"):
                    buckets["paused"] = round(
                        float(buckets.get("paused", 0.0)) + pending_pause + elapsed, 3
                    )
                else:
                    if previous_state in buckets and elapsed > 0:
                        buckets[previous_state] = round(
                            float(buckets.get(previous_state, 0.0)) + elapsed, 3
                        )
                    if pending_pause > 0:
                        buckets["paused"] = round(
                            float(buckets.get("paused", 0.0)) + pending_pause, 3
                        )
                session["pause_pending_seconds"] = 0.0
            except (TypeError, ValueError):
                pass
        session["state_last_accounted_at"] = observed_at
        transitions = session.setdefault("state_transitions", [])
        if previous_state != "pending_finalization":
            transitions.append({
                "at": observed_at,
                "from": previous_state,
                "to": "pending_finalization",
                "reason": reason,
            })
            session["state_transitions"] = transitions[-200:]
        session["normalized_state"] = "pending_finalization"
        session["pause_started_at"] = None

        learning_samples = session.get("learning_power_samples")
        if not isinstance(learning_samples, list) or not learning_samples:
            # Older persisted sessions may only have the tariff/allocation stream.
            # Preserve it before adding the stop boundary, or the boundary alone
            # would suppress the fallback to the existing power samples.
            learning_samples = [
                item.copy() for item in session.get("power_samples", [])
                if isinstance(item, dict)
            ]
            session["learning_power_samples"] = learning_samples
        learning_samples.append({"at": observed_at, "power_kw": 0.0})
        if len(learning_samples) > 4000:
            session["learning_power_samples"] = learning_samples[-4000:]
        session["ended_at"] = observed_at
        session["status"] = "pending_finalization"
        self.data["status"] = "pending_finalization"
        self.data["diagnostic"] = "Carga terminada; pendiente de consolidación"

    def _capture_measurements(self, entity_id: str, raw_value: str) -> None:
        """Update energy, SOC maximum and odometer readings."""
        session = self.data["session"]
        if session.get("ended_at") is None:
            if self.config.get(CONF_POWER_ENTITY) == entity_id:
                power = self._read_power_kw()
                if power is not None:
                    observed_at_dt = dt_util.utcnow()
                    observed_at = observed_at_dt.isoformat()
                    # Recover the independent learning timeline before deciding
                    # whether this reading is due; tariff allocation may consume
                    # its own rolling power_samples window between energy updates.
                    learning_samples = session.get("learning_power_samples")
                    if not isinstance(learning_samples, list) or not learning_samples:
                        learning_samples = [
                            item.copy() for item in session.get("power_samples", [])
                            if isinstance(item, dict)
                        ]
                        session["learning_power_samples"] = learning_samples

                    if _should_capture_power_sample(learning_samples, power, observed_at_dt):
                        sample = {"at": observed_at, "power_kw": power}
                        # Keep both timelines aligned. Charging/pause edges are
                        # always retained; routine readings are capped at 1/10s.
                        samples = session.setdefault("power_samples", [])
                        samples.append(sample)
                        if len(samples) > 2000:
                            session["power_samples"] = samples[-2000:]
                        learning_samples.append(sample.copy())
                        if len(learning_samples) > 4000:
                            session["learning_power_samples"] = learning_samples[-4000:]
    
            if entity_id == self.config[CONF_ENERGY_ENTITY]:
                value = self._read_energy_kwh()
                if value is not None:
                    previous = session.get("last_energy_sample_kwh")
                    now = dt_util.utcnow()
                    previous_at = session.get("last_energy_sample_at")
                    if previous is None:
                        # First valid sample establishes a baseline; it is never counted retroactively.
                        started = _timestamp(session.get("started_at"))
                        session["energy_meter_complete"] = bool(
                            value == 0 and started and 0 <= (now-started).total_seconds() <= 120
                            and self.config.get(CONF_ENERGY_MODE, ENERGY_MODE_SESSION) == ENERGY_MODE_SESSION
                        )
                        session["last_energy_sample_kwh"] = value
                        session["last_energy_sample_at"] = now.isoformat()
                        session["energy_baseline_kwh"] = value
                        self.data["diagnostic"] = "Referencia inicial de energía establecida"
                    elif (delta := _energy_delta(previous, value)) is not None:
                        if delta > 0 and previous_at:
                            self._allocate_tariff_delta(
                                session, datetime.fromisoformat(previous_at), now, delta
                            )
                            # Preserve only the latest sample as the next interval's
                            # starting reference; the previous profile is now consumed.
                            samples = session.get("power_samples", [])
                            eligible = [
                                item for item in samples
                                if datetime.fromisoformat(item["at"]) <= now
                            ]
                            session["power_samples"] = eligible[-1:] if eligible else []
                        session["energy_kwh"] = round(
                            (session.get("energy_kwh") or 0.0) + delta, 4
                        )
                        session["last_energy_sample_kwh"] = value
                        session["last_energy_sample_at"] = now.isoformat()
                        if delta > 0:
                            session["energy_valid"] = True
                    else:
                        # A reset/rollover during actual transfer can lose energy.
                        # A final wallbox reset at zero power is expected and
                        # does not invalidate the already accumulated total.
                        power = self._read_power_kw()
                        if session.get("energy_valid") and (
                                (power is not None and power > 0.05)
                                or (power is None and self._power_is_active(now))):
                            session["energy_meter_complete"] = False
                        session["last_energy_sample_kwh"] = value
                        session["last_energy_sample_at"] = now.isoformat()
                        self.data["diagnostic"] = "Contador reiniciado; nueva referencia establecida"
                else:
                    state = self.hass.states.get(entity_id)
                    if state is not None and state.state not in ("unknown", "unavailable"):
                        unit = (state.attributes.get("unit_of_measurement") or "").lower()
                        self.data["diagnostic"] = (
                            f"Unidad de energía no compatible: {unit or 'sin unidad'}"
                        )
    
            if self.config.get(CONF_SOC_ENTITY) == entity_id:
                state = self.hass.states.get(entity_id)
                unit = (state.attributes.get("unit_of_measurement") or "").lower() if state else ""
                value = _number(raw_value)
                if unit == "%" and _valid_soc(value) and not state.attributes.get("restored"):
                    observed_at = (
                        getattr(state, "last_reported", None)
                        or getattr(state, "last_updated", None)
                        or dt_util.utcnow()
                    )
                    session["soc_last"] = value
                    session["soc_last_at"] = observed_at.isoformat()
                    # Only an explicitly provisional trigger-time baseline can be
                    # reconciled with an early, physically plausible report.
                    if not state.attributes.get("restored"):
                        self._reconcile_initial_soc(session, value, observed_at)
                    previous = session.get("soc_max")
                    # Preserve a timestamp for the maximum so it can be used as a
                    # final SOC fallback only when it was observed near session end.
                    if session.get("finalization_reason") != "odometer_advanced":
                        if previous is None or value >= previous:
                            session["soc_max"] = value
                            session["soc_max_at"] = observed_at.isoformat()
    
        if self.config.get(CONF_ODOMETER_ENTITY) == entity_id:
            value = self._read_odometer()
            if value is not None:
                session["odometer_last_km"] = value
                state = self.hass.states.get(entity_id)
                changed_at = (
                    getattr(state, "last_changed", None)
                    or getattr(state, "last_updated", None)
                )
                if changed_at is not None:
                    session["odometer_last_at"] = changed_at.isoformat()


    def _allocate_tariff_delta(self, session, start_utc, end_utc, energy_delta):
        """Allocate energy using tariff periods and the price valid in each interval."""
        periods = self.config.get("tariff_periods") or []
        if not periods:
            price = session.get("price_per_kwh")
            if price is not None:
                bucket = session.setdefault("tariff_breakdown", {}).setdefault(
                    "Precio fijo", {"energy_kwh": 0.0, "cost": 0.0, "price_per_kwh": price}
                )
                bucket["energy_kwh"] += energy_delta
                bucket["cost"] += energy_delta * price
                session["priced_energy_kwh"] = round(session.get("priced_energy_kwh", 0.0) + energy_delta, 6)
            else:
                session["cost_complete"] = False
                session["unpriced_energy_kwh"] = round(
                    session.get("unpriced_energy_kwh", 0.0) + energy_delta, 6
                )
            return
        if validate_periods(periods):
            session["cost_complete"] = False
            session["unpriced_energy_kwh"] = round(
                session.get("unpriced_energy_kwh", 0.0) + energy_delta, 6
            )
            self.data["diagnostic"] = "Tarifas no válidas: tramo no contabilizado"
            return
        try:
            start_local = dt_util.as_local(start_utc)
            end_local = dt_util.as_local(end_utc)
            allocation = allocate_energy_by_dynamic_price(
                start_local,
                end_local,
                energy_delta,
                periods,
                session.get("power_samples") or [],
                session.get("price_samples") or [],
                inactive_intervals=confirmed_inactive_intervals(session,start_utc,end_utc),
            )
        except ValueError as err:
            session["cost_complete"] = False
            session["unpriced_energy_kwh"] = round(
                session.get("unpriced_energy_kwh", 0.0) + energy_delta, 6
            )
            self.data["diagnostic"] = str(err)
            return

        session["tariff_estimated"] = True
        session["tariff_allocation_method"] = allocation["method"]
        methods = session.setdefault("tariff_allocation_methods", [])
        if allocation["method"] not in methods:
            methods.append(allocation["method"])
        session["tariff_excluded_inactive_seconds"] = round(
            (_number(session.get("tariff_excluded_inactive_seconds")) or 0) + allocation.get("excluded_inactive_seconds",0),1
        )
        session["priced_energy_kwh"] = round(
            session.get("priced_energy_kwh", 0.0) + allocation["priced_energy_kwh"], 6
        )
        session["unpriced_energy_kwh"] = round(
            session.get("unpriced_energy_kwh", 0.0) + allocation["unpriced_energy_kwh"], 6
        )
        if allocation["unpriced_energy_kwh"] > 0:
            session["cost_complete"] = False
            self.data["diagnostic"] = ("Energía detectada durante pausa sin intervalo tarifario atribuible"
                if allocation["method"] == "unattributed_pause" else "Precio dinámico no disponible para parte de la energía")
        buckets = session.setdefault("tariff_breakdown", {})
        for item in allocation["breakdown"]:
            bucket = buckets.setdefault(item["period"], {
                "energy_kwh": 0.0,
                "cost": 0.0,
                "priced_energy_kwh": 0.0,
                "unpriced_energy_kwh": 0.0,
                "price_per_kwh": item.get("price_per_kwh"),
                "price_segments": [],
            })
            bucket["energy_kwh"] = round(bucket.get("energy_kwh", 0.0) + item["energy_kwh"], 6)
            bucket["cost"] = round(bucket.get("cost", 0.0) + item["cost"], 6)
            bucket["priced_energy_kwh"] = round(
                bucket.get("priced_energy_kwh", 0.0) + item["priced_energy_kwh"], 6
            )
            bucket["unpriced_energy_kwh"] = round(
                bucket.get("unpriced_energy_kwh", 0.0) + item["unpriced_energy_kwh"], 6
            )
            segments = bucket.setdefault("price_segments", [])
            overflow = next(
                (segment for segment in segments if segment.get("price_per_kwh") is None),
                None,
            )
            for segment in item.get("price_segments", []):
                price = segment.get("price_per_kwh")
                energy = float(segment.get("energy_kwh", 0.0))
                cost = float(segment.get("cost", 0.0))
                # Aggregate all observations at the same price, even when a
                # dynamic tariff later returns to an earlier value.
                existing = next(
                    (saved for saved in segments if saved.get("price_per_kwh") == price),
                    None,
                )
                if existing is not None:
                    existing["energy_kwh"] = round(
                        float(existing.get("energy_kwh", 0.0)) + energy, 6
                    )
                    existing["cost"] = round(
                        float(existing.get("cost", 0.0)) + cost, 6
                    )
                    continue
                if len(segments) < MAX_PRICE_SEGMENTS:
                    segments.append({
                        "price_per_kwh": price,
                        "energy_kwh": round(energy, 6),
                        "cost": round(cost, 6),
                    })
                    continue
                # Retain exact aggregate energy/cost while bounding the detail
                # list. Overflow is deliberately marked as mixed-price.
                if overflow is None:
                    overflow = segments.pop()
                    overflow["price_per_kwh"] = None
                    overflow["energy_kwh"] = float(overflow.get("energy_kwh", 0.0))
                    overflow["cost"] = float(overflow.get("cost", 0.0))
                    segments.append(overflow)
                overflow["energy_kwh"] = round(
                    float(overflow.get("energy_kwh", 0.0)) + energy, 6
                )
                overflow["cost"] = round(
                    float(overflow.get("cost", 0.0)) + cost, 6
                )
            prices = {segment["price_per_kwh"] for segment in segments}
            bucket["price_per_kwh"] = next(iter(prices)) if len(prices) == 1 else None

    def _is_tariff_price_entity(self, entity_id: str) -> bool:
        """Return whether an entity supplies a configured tariff-period price."""
        return any(
            period.get("price_entity") == entity_id
            for period in self.config.get("tariff_periods", [])
        )

    def _read_tariff_price(self, entity_id: str) -> float | None:
        """Read the last known valid tariff price, regardless of report age.

        Price sensors are state sources, not heartbeat sensors: a fixed tariff
        may legitimately remain unchanged for hours or days. Their last valid
        numeric state remains authoritative until a newer valid value arrives.
        """
        state = self.hass.states.get(entity_id)
        if state is None or state.state in ("unknown", "unavailable", "none", ""):
            return None
        unit = "".join(
            (state.attributes.get("unit_of_measurement") or "").lower().split()
        )
        currency = self._currency_code()
        accepted = {f"{currency.lower()}/kwh", f"{currency.lower()}kwh-1"}
        if currency == "EUR":
            accepted.update(("€/kwh", "eur/kwh", "eurkwh-1"))
        value = _number(state.state)
        return value if unit in accepted and value is not None and value >= 0 else None

    def _capture_initial_tariff_prices(self, session, timestamp: str) -> None:
        """Snapshot the initial value (or unavailable state) of every dynamic period."""
        for period in self.config.get("tariff_periods", []):
            entity_id = period.get("price_entity")
            if entity_id:
                samples = session.setdefault("price_samples", [])
                samples.append({
                    "at": timestamp,
                    "period": str(period["name"]),
                    "price": self._read_tariff_price(entity_id),
                })
                if len(samples) > 5000:
                    session["price_samples"] = samples[-5000:]

    def _append_tariff_price_sample(self, entity_id: str, value=None) -> None:
        """Persist a timestamped price change for the matching tariff period."""
        session = self.data.get("session")
        if session is None:
            return
        price = self._read_tariff_price(entity_id) if value is None else value
        # Do not append null/invalid observations: a temporary unavailable
        # state must not replace the last valid price for the active period.
        price = _number(price)
        if price is None or price < 0:
            return
        timestamp = dt_util.utcnow().isoformat()
        for period in self.config.get("tariff_periods", []):
            if period.get("price_entity") == entity_id:
                samples = session.setdefault("price_samples", [])
                samples.append({
                    "at": timestamp,
                    "period": str(period["name"]),
                    "price": price,
                })
                if len(samples) > 5000:
                    session["price_samples"] = samples[-5000:]
    def _power_is_active(self, now=None) -> bool:
        """Return true only for a fresh, measurable power draw above 50 W."""
        entity_id = self.config.get(CONF_POWER_ENTITY)
        if not entity_id:
            return False
        now = now or dt_util.utcnow()
        state = self.hass.states.get(entity_id)
        if not _state_is_fresh(state, now, 180):
            return False
        power = self._read_power_kw()
        return power is not None and power > 0.05

    def _read_power_kw(self) -> float | None:
        """Read and normalize an optional instantaneous power sensor to kW."""
        entity_id = self.config.get(CONF_POWER_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None:
            return None
        value = _number(state.state)
        if value is None or value < 0:
            return None
        unit = state.attributes.get("unit_of_measurement") or ""
        try:
            return convert_unit(value, "power", unit, "kW")
        except ValueError:
            return None

    def _read_energy_kwh(self) -> float | None:
        """Read the configured energy counter and normalize Wh/kWh to kWh."""
        entity_id = self.config.get(CONF_ENERGY_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        if not _state_is_fresh(state, dt_util.utcnow()):
            return None
        unit = state.attributes.get("unit_of_measurement") or ""
        return _normalize_energy(state.state, unit)

    def _capture_vampire_drain_observation(self) -> bool:
        """Track SOC only during explicitly confirmed parked, unplugged idle periods.

        This deliberately requires both a parked-state entity and an unplugged
        signal. It never infers parking from a zero-power charger or from a
        stationary odometer, and it resets continuity after long telemetry gaps
        or meaningful SOC increases (e.g. BMS recalibration).
        """
        config = self.config
        parked_entity = config.get(CONF_PARKED_ENTITY)
        plugged_entity = config.get(CONF_PLUGGED_ENTITY)
        soc_entity = config.get(CONF_SOC_ENTITY)
        if not (parked_entity and plugged_entity and soc_entity):
            return False
        if self.data.get("session") is not None or self.data.get("status") == "charging":
            samples = self.data.setdefault("vampire_drain_samples", [])
            if samples:
                samples.clear()
                self._refresh_vampire_drain()
                return True
            return False
        now = dt_util.utcnow()
        parked = self.hass.states.get(parked_entity)
        plugged = self.hass.states.get(plugged_entity)
        charging = self.hass.states.get(config.get(CONF_CHARGING_ENTITY))
        soc_state = self.hass.states.get(soc_entity)
        # Explicit movement/connection/charging states break the parked window.
        if (
            (parked is not None and parked.state == "off")
            or (plugged is not None and plugged.state == "on")
            or (charging is not None and charging.state == "on")
        ):
            samples = self.data.setdefault("vampire_drain_samples", [])
            if samples:
                samples.clear()
                self._refresh_vampire_drain()
                return True
            return False
        binary_sources = (parked, plugged, charging)
        samples = self.data.setdefault("vampire_drain_samples", [])

        def reset_window() -> bool:
            """Break continuity whenever a required source is invalid."""
            if not samples:
                return False
            samples.clear()
            self._refresh_vampire_drain()
            return True

        # Binary sensors are stateful: last_changed may legitimately be old
        # while the vehicle remains parked/unplugged. Require explicit known
        # states, but do not impose an age limit on unchanged binary states.
        if any(
            item is None or item.state in ("unknown", "unavailable", "none")
            for item in binary_sources
        ):
            return reset_window()
        if parked.state != "on" or plugged.state != "off" or charging.state != "off":
            return reset_window()
        if not _state_is_fresh(soc_state, now, 7200):
            return reset_window()
        if (soc_state.attributes.get("unit_of_measurement") or "").strip() != "%":
            return reset_window()
        value = _number(soc_state.state)
        if not _valid_soc(value):
            return reset_window()
        observed_at = getattr(soc_state, "last_reported", None) or getattr(soc_state, "last_updated", None)
        if observed_at is None:
            return reset_window()
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=timezone.utc)
        samples = self.data.setdefault("vampire_drain_samples", [])
        if samples:
            try:
                previous_at = datetime.fromisoformat(samples[-1].get("at") or "")
                if previous_at.tzinfo is None:
                    previous_at = previous_at.replace(tzinfo=timezone.utc)
                if observed_at <= previous_at:
                    return False
                elapsed = (observed_at - previous_at).total_seconds()
                if elapsed > 7200:
                    samples.clear()
                elif value > _number(samples[-1].get("soc_pct")) + 0.5:
                    # An upward jump invalidates the apparent drain window.
                    samples.clear()
                elif elapsed < 300:
                    # The coordinator may poll every few seconds. Keep at most
                    # one SOC observation per five minutes so the 300-sample
                    # buffer can cover at least 25 hours, not just a few hours.
                    return False
            except (TypeError, ValueError):
                samples.clear()
        samples.append({"at": observed_at.isoformat(), "soc_pct": round(value, 2)})
        if len(samples) > 2100:
            # Keep slightly more than seven days at the five-minute sampling cadence.
            del samples[:-2100]
        self._refresh_vampire_drain()
        return True

    def _publish_vampire_drain_result(self, result: dict) -> None:
        """Keep the latest trustworthy estimate visible while a new window is collected."""
        valid_statuses = ("available", "no_detectable_drain")
        if result.get("status") == "not_configured":
            # Removing any required source invalidates both the retained
            # estimate and its raw observation window. Never reuse samples
            # from an old entity mapping if the feature is configured again.
            self.data.pop("vampire_drain_last_valid", None)
            self.data["vampire_drain_samples"] = []
            self.data["vampire_drain"] = result
            return
        if result.get("status") in valid_statuses:
            snapshot = deepcopy(result)
            samples = self.data.get("vampire_drain_samples") or []
            latest_sample_at = (
                samples[-1].get("at")
                if samples and isinstance(samples[-1], dict)
                else None
            )
            latest_window_at = next((
                window.get("end_at")
                for window in (result.get("windows") or {}).values()
                if isinstance(window, dict) and window.get("end_at")
            ), None)
            snapshot["last_valid_at"] = (
                result.get("end_at")
                or latest_sample_at
                or latest_window_at
                or dt_util.utcnow().isoformat()
            )
            self.data["vampire_drain_last_valid"] = snapshot
            self.data["vampire_drain"] = result
            return

        previous = self.data.get("vampire_drain_last_valid")
        if not isinstance(previous, dict) or previous.get("status") not in valid_statuses:
            previous = self.data.get("vampire_drain")
        if isinstance(previous, dict) and previous.get("status") in valid_statuses:
            retained = deepcopy(previous)
            retained["observation_status"] = result.get("status", "collecting")
            retained["current_sample_count"] = result.get("sample_count", 0)
            retained["last_valid_at"] = previous.get("last_valid_at") or previous.get("end_at")
            retained["estimated"] = True
            self.data["vampire_drain"] = retained
            self.data["vampire_drain_last_valid"] = deepcopy(retained)
            return
        self.data["vampire_drain"] = result

    def _refresh_vampire_drain(self) -> None:
        """Calculate conservative rolling 24-hour and 7-day parked drain windows."""
        samples = self.data.get("vampire_drain_samples", [])
        config = self.config
        result = {
            "status": "not_configured",
            "soc_percent_per_day": None,
            "energy_kwh_per_day": None,
            "average_power_w": None,
            "window_hours": None,
            "sample_count": len(samples) if isinstance(samples, list) else 0,
            "windows": {
                "24h": {"status": "collecting"},
                "7d": {"status": "collecting"},
            },
            "estimated": True,
        }
        if not (config.get(CONF_PARKED_ENTITY) and config.get(CONF_PLUGGED_ENTITY) and config.get(CONF_SOC_ENTITY)):
            self._publish_vampire_drain_result(result)
            return
        if not isinstance(samples, list) or len(samples) < 3:
            result["status"] = "collecting"
            self._publish_vampire_drain_result(result)
            return

        capacity = _number(config.get(CONF_BATTERY_REFERENCE_CAPACITY_KWH))
        try:
            parsed = []
            for item in samples:
                at = datetime.fromisoformat(item["at"])
                if at.tzinfo is None:
                    at = at.replace(tzinfo=timezone.utc)
                soc = _number(item.get("soc_pct"))
                if _valid_soc(soc):
                    parsed.append((at, soc))
            parsed.sort(key=lambda item: item[0])
            contiguous = []
            for at,soc in parsed:
                if contiguous:
                    previous_at,previous_soc=contiguous[-1]
                    if at == previous_at:
                        if soc != previous_soc:
                            contiguous = []
                        else:
                            continue
                    elif (at-previous_at).total_seconds()>7200 or soc>previous_soc+0.5:
                        contiguous = []
                contiguous.append((at,soc))
            parsed = contiguous
            if len(parsed) < 3:
                result["status"] = "collecting"
                self._publish_vampire_drain_result(result)
                return

            end, end_soc = parsed[-1]
            latest_age = (dt_util.utcnow() - end).total_seconds()
            if latest_age < -60 or latest_age > 7200:
                result["status"] = "collecting"
                self._publish_vampire_drain_result(result)
                return

            # SOC is often an integer percentage. Even when movement is
            # undetectable, one percentage point can be hidden by quantization.
            # Report a resolution-limited upper indication, not physical zero.
            # A higher-resolution decimal sensor does not prove its accuracy;
            # keep the conservative one-point default.
            def resolution_fields(hours, drop):
                upper = (max(0.0, drop) + 1.0) * 24 / hours
                return {
                    "soc_resolution_points": 1.0,
                    "soc_upper_percent_per_day": round(upper, 3),
                    "energy_upper_kwh_per_day": round(capacity*upper/100, 3) if capacity is not None and 0 < capacity <= 500 else None,
                    "resolution_limited": drop < 1.0,
                }

            def calculate_window(target_hours: float, minimum_hours: float) -> dict:
                target_start = end - timedelta(hours=target_hours)
                candidates = [item for item in parsed[:-1] if item[0] <= target_start]
                if not candidates:
                    return {"status": "collecting"}
                start_at, start_soc = candidates[-1]
                hours = (end - start_at).total_seconds() / 3600
                if hours < minimum_hours:
                    return {"status": "collecting", "window_hours": round(hours, 1)}
                drop = start_soc - end_soc
                if drop < 0.5:
                    return {
                        "status": "no_detectable_drain",
                        "soc_percent_per_day": 0.0,
                        "energy_kwh_per_day": 0.0,
                        "average_power_w": 0.0,
                        "window_hours": round(hours, 1),
                        "start_at": start_at.isoformat(),
                        "end_at": end.isoformat(),
                        "sample_count": sum(1 for at, _ in parsed if start_at <= at <= end),
                        "estimated": True,
                        **resolution_fields(hours,drop),
                    }
                percent_per_day = drop / hours * 24
                if percent_per_day > 10:
                    return {"status": "implausible_rate", "window_hours": round(hours, 1)}
                energy_per_day = (
                    capacity * percent_per_day / 100
                    if capacity is not None and capacity > 0 else None
                )
                return {
                    "status": "available",
                    "soc_percent_per_day": round(percent_per_day, 3),
                    "energy_kwh_per_day": round(energy_per_day, 3) if energy_per_day is not None else None,
                    "average_power_w": round(energy_per_day * 1000 / 24, 1) if energy_per_day is not None else None,
                    "window_hours": round(hours, 1),
                    "start_at": start_at.isoformat(),
                    "end_at": end.isoformat(),
                    "sample_count": sum(1 for at, _ in parsed if start_at <= at <= end),
                    "estimated": True,
                    **resolution_fields(hours,drop),
                }

            result["windows"] = {
                "24h": calculate_window(24, 22),
                "7d": calculate_window(168, 166),
            }

            # Keep legacy aggregate fields for existing sensors and dashboards.
            first_at, first_soc = parsed[0]
            hours = (end - first_at).total_seconds() / 3600
            drop = first_soc - end_soc
            if hours >= 6:
                result.update(resolution_fields(hours,drop))
                result.update(start_at=first_at.isoformat(),end_at=end.isoformat(),sample_count=len(parsed))
            if hours < 6:
                result["status"] = "collecting"
            elif drop < 0.5:
                result.update({
                    "status": "no_detectable_drain",
                    "soc_percent_per_day": 0.0,
                    "energy_kwh_per_day": 0.0,
                    "average_power_w": 0.0,
                    "window_hours": round(hours, 1),
                })
            elif drop / hours * 24 > 10:
                result["status"] = "implausible_rate"
            else:
                percent_per_day = drop / hours * 24
                energy_per_day = (
                    capacity * percent_per_day / 100
                    if capacity is not None and capacity > 0 else None
                )
                result.update({
                    "status": "available",
                    "soc_percent_per_day": round(percent_per_day, 3),
                    "energy_kwh_per_day": round(energy_per_day, 3) if energy_per_day is not None else None,
                    "average_power_w": round(energy_per_day * 1000 / 24, 1) if energy_per_day is not None else None,
                    "window_hours": round(hours, 1),
                })
        except (KeyError, TypeError, ValueError, OverflowError):
            result["status"] = "collecting"
        self._publish_vampire_drain_result(result)

    async def _async_check_vampire_drain_alert(self) -> bool:
        """Create a rate-limited persistent notification when parked drain exceeds its threshold."""
        threshold = _number(self.config.get(CONF_VAMPIRE_DRAIN_ALERT_THRESHOLD, 1.0))
        if threshold is None or threshold <= 0:
            return False

        drain = self.data.get("vampire_drain") or {}
        if drain.get("observation_status"):
            return False  # retained result is displayed, not a new loss observation
        windows = drain.get("windows") or {}
        candidates = []
        for label in ("24h", "7d"):
            window = windows.get(label) or {}
            rate = _number(window.get("soc_percent_per_day"))
            if window.get("status") == "available" and not window.get("resolution_limited") and rate is not None:
                candidates.append((rate, label))
        if not candidates:
            return False

        rate, label = max(candidates, key=lambda item: item[0])
        if rate <= threshold:
            return False

        now = dt_util.utcnow()
        previous = self.data.get("vampire_drain_alert_last_notified")
        if previous:
            try:
                previous_at = datetime.fromisoformat(previous)
                if previous_at.tzinfo is None:
                    previous_at = previous_at.replace(tzinfo=timezone.utc)
                cooldown_hours = int(_number(self.config.get(CONF_VAMPIRE_DRAIN_ALERT_COOLDOWN_HOURS, 24)) or 24)
                if (now - previous_at).total_seconds() < cooldown_hours * 3600:
                    return False
            except (TypeError, ValueError):
                pass

        vehicle = self.config.get("vehicle_name", "Vehículo")
        charger = self.config.get("charger_name", "cargador")
        message = (
            f"{vehicle} · {charger}: se estima una pérdida de {rate:.2f} puntos de SOC al día "
            f"(ventana {label}). El umbral configurado es {threshold:.2f} %/día. "
            "Comprueba que el vehículo está realmente aparcado y desconectado y revisa "
            "la telemetría; esta cifra es una estimación basada en SOC, no una lectura del BMS."
        )
        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {
                "title": "ChargeTrack · Consumo elevado en reposo",
                "message": message,
                "notification_id": f"ev_charge_tracker_vampire_drain_{self.entry.entry_id}",
            },
            blocking=False,
        )
        self.data["vampire_drain_alert_last_notified"] = now.isoformat()
        return True

    def _read_dc_energy_kwh(self) -> float | None:
        """Read an optional direct battery-side energy sensor in kWh."""
        entity_id = self.config.get(CONF_DC_ENERGY_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        if not _state_is_fresh(state, dt_util.utcnow()) or state.attributes.get("restored"):
            return None
        attributes = getattr(state, "attributes", {}) or {}
        unit = attributes.get("unit_of_measurement") or ""
        return _normalize_energy(state.state, unit)

    def _capture_dc_energy_measurement(self, value: float | None = None) -> None:
        """Accumulate a direct DC energy sensor delta for the active session."""
        session = self.data.get("session")
        entity_id = self.config.get(CONF_DC_ENERGY_ENTITY)
        if session is None or not entity_id:
            return
        if session.get("dc_energy_source_entity") != entity_id:
            # A mapping change mid-session must never mix two unrelated meters.
            # Discard the partial direct reading and use SOC-based fallback until
            # the newly selected source establishes its own baseline and delta.
            session["dc_energy_source_entity"] = entity_id
            session["dc_energy_kwh"] = 0.0
            session["dc_energy_valid"] = False
            session["dc_energy_complete"] = False
            session["dc_energy_baseline_kwh"] = None
            session["last_dc_energy_sample_kwh"] = None
        value = self._read_dc_energy_kwh() if value is None else value
        if value is None:
            return
        previous = session.get("last_dc_energy_sample_kwh")
        now = dt_util.utcnow().isoformat()
        if previous is None:
            session["dc_energy_complete"] = False
            session["last_dc_energy_sample_kwh"] = value
            session["last_dc_energy_sample_at"] = now
            session["dc_energy_baseline_kwh"] = value
            return
        delta = _energy_delta(previous, value)
        if delta is None:
            # Counter reset: establish a new baseline, never a negative delta.
            session["dc_energy_complete"] = False
            session["last_dc_energy_sample_kwh"] = value
            session["last_dc_energy_sample_at"] = now
            return
        if delta > 0:
            session["dc_energy_kwh"] = round((session.get("dc_energy_kwh") or 0.0) + delta, 4)
            session["dc_energy_valid"] = True
            dc_state = self.hass.states.get(entity_id) if getattr(self, "hass", None) is not None else None
            observed_at = _timestamp(getattr(dc_state, "last_reported", None) or getattr(dc_state, "last_updated", None))
            session["dc_energy_last_positive_at"] = observed_at.isoformat() if observed_at else now
            boundary = _timestamp(session.get("domestic_transfer_end_at") or session.get("ended_at"))
            if boundary and observed_at and (observed_at - boundary).total_seconds() > 600:
                session["dc_energy_complete"] = False
        session["last_dc_energy_sample_kwh"] = value
        session["last_dc_energy_sample_at"] = now

    def _refresh_energy_efficiency(self) -> None:
        """Refresh AC/DC efficiency using measured AC energy and SOC/capacity."""
        record = self.data.get("session") or self.data.get("latest")
        calculation_record = record
        # While a session is active, only use live source readings that are
        # currently fresh. A stale direct DC counter falls back to the SOC
        # estimate; a stale SOC cannot be reused as a current observation.
        if isinstance(record, dict) and self.data.get("session") is not None:
            calculation_record = dict(record)
            configured_dc_entity = self.config.get(CONF_DC_ENERGY_ENTITY)
            if calculation_record.get("dc_energy_source_entity") != configured_dc_entity:
                calculation_record["dc_energy_valid"] = False
            if calculation_record.get("dc_energy_valid") and self._read_dc_energy_kwh() is None:
                calculation_record["dc_energy_valid"] = False
            if self._read_energy_kwh() is None:
                calculation_record["energy_valid"] = False
            if not calculation_record.get("dc_energy_valid") and self._read_soc() is None:
                calculation_record["soc_last"] = None
                calculation_record["soc_max"] = None
        result = calculate_session_efficiency(
            calculation_record, getattr(self, "config", {}).get(CONF_BATTERY_REFERENCE_CAPACITY_KWH)
        )
        self.data["energy_efficiency"] = result
        if isinstance(record, dict):
            record["energy_efficiency"] = result
        self._refresh_categorized_energy_efficiency()

    def _refresh_categorized_energy_efficiency(self) -> None:
        """Refresh category-aware efficiency from fresh session measurements."""
        session = self.data.get("session")
        if not isinstance(session, dict):
            return

        calculation_record = dict(session)
        now = dt_util.utcnow()
        if session.get("location_type") == "public":
            meter_entity = self.config.get(CONF_PUBLIC_ENERGY_ENTITY)
            meter_state = self.hass.states.get(meter_entity) if meter_entity else None
            if not _state_is_fresh(meter_state, now, 600):
                calculation_record["energy_input_valid"] = False
                calculation_record["public_energy_valid"] = False

            soc_entity = self.config.get(CONF_PUBLIC_SOC_ENTITY)
            soc_state = self.hass.states.get(soc_entity) if soc_entity else None
            if _state_is_fresh(soc_state, now, 600):
                calculation_record["soc_last"] = _soc_from_state(soc_state)
            else:
                calculation_record["soc_last"] = None
                calculation_record["soc_max"] = None
            if calculation_record["soc_last"] is None:
                calculation_record["soc_max"] = None
        else:
            # The stored session total is useful only while the configured
            # domestic meter and the live SOC endpoint are both fresh.
            if self._read_energy_kwh() is None:
                calculation_record["energy_valid"] = False
                calculation_record["energy_input_valid"] = False
            if (calculation_record.get("dc_energy_source_entity") != self.config.get(CONF_DC_ENERGY_ENTITY)
                    or (calculation_record.get("dc_energy_valid") and self._read_dc_energy_kwh() is None)):
                calculation_record["dc_energy_valid"] = False
            live_soc = self._read_soc()
            if live_soc is None:
                calculation_record["soc_last"] = None
                calculation_record["soc_max"] = None
            else:
                calculation_record["soc_last"] = live_soc

        result = calculate_categorized_session_efficiency(
            calculation_record,
            getattr(self, "config", {}).get(CONF_BATTERY_REFERENCE_CAPACITY_KWH),
        )
        session["categorized_energy_efficiency"] = result
        self.data["categorized_energy_efficiency"] = result

    def _read_number(self, config_key: str) -> float | None:
        entity_id = self.config.get(config_key)
        state = self.hass.states.get(entity_id) if entity_id else None
        return _number(state.state) if state else None

    def _read_soc(self, require_fresh: bool = True) -> float | None:
        """Read a valid SOC percentage; optionally require a recent source report.

        Session start snapshots the latest value Home Assistant currently knows,
        even when the vehicle's integration has not refreshed it recently.
        Other callers retain the default freshness requirement.
        """
        entity_id = self.config.get(CONF_SOC_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        value = _soc_from_state(state)
        if value is None:
            return None
        if not require_fresh:
            return value
        # last_reported advances even when the SOC value is unchanged. This is
        # important for EV integrations that periodically refresh an unchanged SOC.
        observed_at = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
        if observed_at is None:
            return None
        age = (dt_util.utcnow() - observed_at).total_seconds()
        if age < 0 or age > FORECAST_SOC_FRESH_SECONDS:
            return None
        return value

    def _reconcile_initial_soc(self, session, value, observed_at) -> bool:
        """Resolve an old trigger-time baseline only with early, metered evidence."""
        if session.get("soc_start_quality") != "provisional" or session.get("ended_at"):
            return False
        start = _timestamp(session.get("started_at"))
        observed_at = _timestamp(observed_at)
        original = _number(session.get("soc_start"))
        if not start or not observed_at or original is None:
            return False
        elapsed = (observed_at - start).total_seconds()
        if not 0 < elapsed <= 900 or not 0 <= (dt_util.utcnow() - observed_at).total_seconds() <= 600:
            return False
        capacity = _number(self.config.get(CONF_BATTERY_REFERENCE_CAPACITY_KWH))
        energy = _number(session.get("energy_kwh"))
        if not session.get("energy_valid") or energy is None or capacity is None or not 0 < capacity <= 500:
            return False
        # Early observation is usable only before meaningful energy has been
        # delivered. Do not silently backfill missing SOC or replace fresh SOC.
        if not 0 <= energy <= min(2.0, capacity * .025):
            return False
        if value < original - 1:
            session["soc_start_original"] = original
            session["soc_start_original_at"] = session.get("soc_start_observed_at")
            session["soc_start"] = value
            session["soc_start_observed_at"] = observed_at.isoformat()
            session["soc_start_energy_at_observation_kwh"] = energy
            session["soc_start_quality"] = "early_observation"
            # This observation is an estimate for the initial SOC, not a
            # measurement at the trigger; retain the raw curve and timestamps.
            if session.get("soc_max") == original:
                session["soc_max"] = value
                session["soc_max_at"] = observed_at.isoformat()
            return True
        if original - 1 <= value <= original + energy / capacity * 100 + 1:
            session["soc_start_quality"] = "corroborated"
            return True
        return False

    def _capture_soc_observation(self) -> bool:
        """Capture a fresh SOC report during a session, including unchanged reports."""
        session = self.data.get("session")
        entity_id = self.config.get(CONF_SOC_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        if session is None or state is None:
            return False
        if _soc_from_state(state) is None or state.attributes.get("restored"):
            return False
        observed_at = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
        if observed_at is None:
            return False
        try:
            started_at = datetime.fromisoformat(session.get("started_at") or "")
        except (TypeError, ValueError):
            return False
        if observed_at.tzinfo is None and started_at.tzinfo is not None:
            observed_at = observed_at.replace(tzinfo=started_at.tzinfo)
        if observed_at < started_at:
            return False
        age = (dt_util.utcnow() - observed_at).total_seconds()
        if age < 0 or age > 600:
            return False
        value = _soc_from_state(state)
        if value is None:
            return False
        previous_at = session.get("soc_last_at")
        if previous_at:
            try:
                if observed_at <= datetime.fromisoformat(previous_at):
                    return False
            except (TypeError, ValueError):
                pass
        baseline_changed = self._reconcile_initial_soc(session, value, observed_at)
        previous_value = session.get("soc_last")
        previous_max = session.get("soc_max")
        value_changed = previous_value != value
        max_changed = previous_max is None or value > previous_max

        # Do not mutate coordinator data on every poll when an EV integration
        # re-reports an unchanged SOC. The finalizer re-reads last_reported so
        # it can still use a fresh end-of-session observation.
        if not value_changed and not max_changed:
            return baseline_changed
        session["soc_last"] = value
        session["soc_last_at"] = observed_at.isoformat()
        if previous_max is None or value >= previous_max:
            session["soc_max"] = value
            session["soc_max_at"] = observed_at.isoformat()
        return True


    def _capture_curve_sample(self, force: bool = False) -> bool:
        """Capture a bounded, timestamped multi-variable charging-curve sample.

        Values come only from the configured Home Assistant entities. Missing
        or stale telemetry is omitted rather than estimated.
        """
        session = self.data.get("session")
        if session is None or (session.get("ended_at") is not None and not force):
            return False

        now = dt_util.utcnow()
        samples = session.setdefault("curve_samples", [])
        if samples and not force:
            try:
                previous_at = datetime.fromisoformat(samples[-1].get("at") or "")
                if previous_at.tzinfo is None:
                    previous_at = previous_at.replace(tzinfo=timezone.utc)
                if (now - previous_at).total_seconds() < POWER_SAMPLE_INTERVAL_SECONDS:
                    return False
            except (TypeError, ValueError):
                pass

        sample = {"at": now.isoformat()}
        soc = self._read_soc()
        soc_entity = self.config.get(CONF_SOC_ENTITY)
        soc_state = self.hass.states.get(soc_entity) if soc_entity else None
        if soc is not None and soc_state is not None and not soc_state.attributes.get("restored"):
            sample["soc_pct"] = round(soc, 2)
            soc_observed_at = (
                getattr(soc_state, "last_reported", None)
                or getattr(soc_state, "last_updated", None)
            ) if soc_state is not None else None
            if soc_observed_at is not None:
                sample["soc_at"] = soc_observed_at.isoformat()

        power_entity = self.config.get(CONF_POWER_ENTITY)
        power_state = self.hass.states.get(power_entity) if power_entity else None
        if _state_is_fresh(power_state, now, 180):
            power = self._read_power_kw()
            if power is not None:
                sample["power_kw"] = round(power, 3)

        energy = _number(session.get("energy_kwh")) if session.get("energy_valid") else None
        if energy is not None and energy >= 0:
            sample["energy_kwh"] = round(energy, 4)

        range_entity = self.config.get(CONF_RANGE_ENTITY)
        range_state = self.hass.states.get(range_entity) if range_entity else None
        if _state_is_fresh(range_state, now, 600):
            range_value = _number(range_state.state)
            range_unit = (range_state.attributes.get("unit_of_measurement") or "").strip()
            if range_value is not None and range_value > 0:
                try:
                    range_km = convert_unit(range_value, "distance", range_unit, "km")
                    if range_km > 0:
                        sample["range_km"] = round(range_km, 2)
                        observed_at = getattr(range_state, "last_reported", None) or getattr(range_state, "last_updated", None)
                        if observed_at is not None:
                            sample["range_at"] = observed_at.isoformat()
                except ValueError:
                    pass

        if len(sample) == 1:
            return False
        samples.append(sample)
        if len(samples) > _CURVE_LIMIT:
            session["curve_samples"] = _compact_curve(samples)
            session["curve_compacted"] = True
        return True

    def _currency_code(self) -> str:
        """Return the profile's three-letter currency code."""
        try:
            return normalize_currency_code(self.config.get(CONF_CURRENCY, "EUR"))
        except ValueError:
            return "EUR"

    def _read_session_price(self) -> float | None:
        """Snapshot the configured electricity price at session start."""
        if self.config.get(CONF_PRICE_MODE) == PRICE_MODE_SENSOR:
            entity_id = self.config.get(CONF_PRICE_ENTITY)
            state = self.hass.states.get(entity_id) if entity_id else None
            # Fixed-price sensors may intentionally remain unchanged for hours
            # (for example, a template backed by an input_number). A valid retained
            # numeric value is still the current fixed price; freshness is required
            # for dynamic tariff observations, not for this fixed-price snapshot.
            if state is None or state.state in ("unknown", "unavailable", "none"):
                return None
            unit = "".join(
                (state.attributes.get("unit_of_measurement") or "").lower().split()
            )
            currency = self._currency_code()
            accepted_units = {f"{currency.lower()}/kwh", f"{currency.lower()}kwh-1"}
            if currency == "EUR":
                accepted_units.update(("€/kwh", "eur/kwh", "eurkwh-1"))
            if unit not in accepted_units:
                return None
            value = _number(state.state)
            return value if value is not None and value >= 0 else None
        value = _number(str(self.config.get(CONF_PRICE, 0.0)))
        return value if value is not None and value >= 0 else None

    def _read_odometer(self, require_fresh: bool = True) -> float | None:
        """Read the odometer, optionally accepting its retained baseline at session start.

        Vehicle integrations often publish mileage only when the car wakes or
        moves. A retained numeric value is still the correct last-known session
        baseline; freshness is required for live/final observations, not for
        capturing that baseline.
        """
        entity_id = self.config.get(CONF_ODOMETER_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None or (require_fresh and not _state_is_fresh(state, dt_util.utcnow())):
            return None
        value = _number(state.state)
        if value is None:
            return None
        unit = state.attributes.get("unit_of_measurement") or ""
        configured = self.config.get(CONF_ODOMETER_UNIT, "km")
        return _normalize_odometer(value, unit, configured)

    def _charging_entity_ids(self) -> list[str]:
        """Return configured vehicle/EVSE charging state entities."""
        return list(dict.fromkeys(
            entity_id for entity_id in (
                self.config.get(CONF_CHARGING_ENTITY),
                self.config.get(CONF_CHARGING_CONFIRM_ENTITY),
            ) if entity_id
        ))

    def _charging_observations(self, now=None) -> list[str]:
        """Return only fresh explicit on/off readings; stale states are unknown."""
        now = now or dt_util.utcnow()
        states = []
        for entity_id in self._charging_entity_ids():
            state = self.hass.states.get(entity_id)
            if (
                state is not None
                and state.state in ("on", "off")
                and _state_is_fresh(state, now, 300)
            ):
                states.append(state.state)
        return states

    def _reconcile_charging_state(self) -> None:
        """Start/resume only on explicit activity; stop only when no source says on."""
        # domestic charger session lifecycle is driven only by primary sensor transitions
        # handled in _handle_state_change. Other sensors and power must never
        # create, end, or restart a domestic charger session.
        if self.config.get(CONF_FINALIZATION, FINALIZE_ODOMETER) == FINALIZE_ODOMETER:
            return

        observations = self._charging_observations()
        session = self.data.get("session")
        # Other finalization strategies retain their independent behavior.
        if "on" in observations or self._power_is_active():
            if session is None:
                self._start_session()
            elif session.get("ended_at") is not None:
                strategy = self.config.get(CONF_FINALIZATION, FINALIZE_ODOMETER)
                if strategy == FINALIZE_ODOMETER:
                    # The original two-phase workflow preserves a pending
                    # session even if the charger reports ON again after restart.
                    self.data["status"] = "pending_finalization"
                    session["status"] = "pending_finalization"
                    self.data["diagnostic"] = "Sesión pendiente; se conserva hasta odómetro y SOC válidos"
                elif strategy == FINALIZE_IMMEDIATE and session.get("finalization_reason") == "charger_stopped":
                    # A transient secondary ON/power sample must not erase the
                    # charger's explicit stop event. The primary OFF -> ON
                    # transition above is the only signal that cancels it.
                    self.data["status"] = "pending_finalization"
                    session["status"] = "pending_finalization"
                    self.data["diagnostic"] = "Fin del cargador detectado; comprobando señales de seguridad"
                elif strategy == FINALIZE_IMMEDIATE and self._power_is_active():
                    # Positive live power without a persisted explicit stop is
                    # evidence that a stale/premature pending state must reopen.
                    session["ended_at"] = None
                    session["status"] = "charging"
                    session.pop("finalization_reason", None)
                    session.pop("finalization_detected_at", None)
                    self.data["status"] = "charging"
                    self.data["diagnostic"] = "Potencia activa; sesión mantenida en curso"
                elif strategy == FINALIZE_IMMEDIATE:
                    # An OFF/ON snapshot after restart is not a transition.
                    # Without a persisted stop edge, retain the pending state.
                    self.data["status"] = "pending_finalization"
                    session["status"] = "pending_finalization"
                    self.data["diagnostic"] = "Sesión pendiente; esperando una nueva señal del cargador"
                else:
                    session["ended_at"] = None
                    session["status"] = "charging"
                    session.pop("finalization_reason", None)
                    session.pop("finalization_detected_at", None)
                    session.pop("soc_end_candidate", None)
                    self.data["status"] = "charging"
                    self.data["diagnostic"] = "Carga reanudada; se conserva la sesión"
            return
        all_stopped = (
            len(observations) == len(self._charging_entity_ids())
            and bool(observations)
            and all(value == "off" for value in observations)
        )
        if (
            all_stopped
            and session is not None
            and self.config.get(CONF_FINALIZATION, FINALIZE_ODOMETER) not in (FINALIZE_ODOMETER, FINALIZE_IMMEDIATE)
            and session.get("ended_at") is None
        ):
            self._stop_session(reason="all_charging_sources_off")

    def _read_target_soc(self) -> float | None:
        """Read target SOC sensor first, falling back to the configured manual target."""
        entity_id = self.config.get(CONF_SOC_TARGET_ENTITY)
        if entity_id:
            state = self.hass.states.get(entity_id)
            if state is None or (not entity_id.startswith("input_number.") and (state.attributes.get("restored") is True or not _state_is_fresh(state, dt_util.utcnow(), FORECAST_TARGET_FRESH_SECONDS))):
                return None
            value = _number(state.state)
            unit = (state.attributes.get("unit_of_measurement") or "%").strip()
            return value if value is not None and 0 <= value <= 100 and unit in ("", "%") else None
        value = _number(str(self.config.get(CONF_SOC_TARGET, 90)))
        return value if value is not None and 0 <= value <= 100 else None

    def _soc_is_fresh(self) -> bool:
        entity_id = self.config.get(CONF_SOC_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        return bool(_state_is_fresh(state, dt_util.utcnow(), 300) and self._read_soc() is not None)

    def _energy_is_fresh(self) -> bool:
        """Require a recent valid energy-counter observation for completion signals."""
        entity_id = self.config.get(CONF_ENERGY_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        return bool(
            _state_is_fresh(state, dt_util.utcnow(), 300)
            and self._read_energy_kwh() is not None
        )

    def _energy_is_quiet(self, now, quiet_seconds: int = 120) -> bool:
        """Require a stable energy counter and no measurable live charging power."""
        session = self.data.get("session") or {}
        # A quiet historical counter is not enough if its source has gone stale.
        if not self._energy_is_fresh():
            return False
        sampled_at = session.get("last_energy_sample_at")
        if not sampled_at:
            return False
        try:
            sample_time = datetime.fromisoformat(sampled_at)
            if sample_time.tzinfo is None:
                sample_time = sample_time.replace(tzinfo=timezone.utc)
            if (now - sample_time).total_seconds() < quiet_seconds:
                return False
        except (TypeError, ValueError):
            return False

        power_entity = self.config.get(CONF_POWER_ENTITY)
        power_state = self.hass.states.get(power_entity) if power_entity else None
        if _state_is_fresh(power_state, now, 180):
            power = self._read_power_kw()
            if power is not None and power > 0.05:
                return False
        return True

    def _try_finalize_v2c_automation(self, session, now) -> None:
        """Implement the user's two-phase domestic charger Home Assistant automation."""
        primary_entity = self.config.get(CONF_CHARGING_ENTITY)
        primary_state = self.hass.states.get(primary_entity) if primary_entity else None

        # Recovery after HA restart: wait up to five minutes for a valid
        # primary sensor state, then allow the integrations 30 seconds to settle.
        if getattr(self, "_startup_v2c_recovery_pending", False):
            started = getattr(self, "_startup_v2c_recovery_started_at", now)
            elapsed = (now - started).total_seconds()
            valid = (
                primary_state is not None
                and primary_state.state in ("on", "off")
                and _state_is_fresh(primary_state, now, 300)
            )
            if not valid:
                self._startup_v2c_recovery_valid_since = None
                if elapsed >= 300:
                    self._startup_v2c_recovery_pending = False
                    self.data["diagnostic"] = (
                        "Recuperación tras reinicio: el cargador doméstico no ofreció un estado válido en 5 minutos"
                    )
                else:
                    self.data["diagnostic"] = (
                        "Recuperación tras reinicio; esperando un estado válido del cargador doméstico"
                    )
                return
            # Stability is measured from the entity's actual last state
            # change, not from the first poll that happens to observe it.
            # This catches OFF -> ON -> OFF fluctuations even when they occur
            # between coordinator updates. last_reported is deliberately not
            # used here because repeated identical reports must not reset or
            # satisfy the state-stability window.
            changed_at = (
                getattr(primary_state, "last_changed", None)
                or getattr(primary_state, "last_updated", None)
            )
            if changed_at is None:
                self._startup_v2c_recovery_valid_since = None
                self.data["diagnostic"] = (
                    "Recuperación tras reinicio; esperando una marca temporal válida del cargador doméstico"
                )
                return
            if changed_at.tzinfo is None and now.tzinfo is not None:
                changed_at = changed_at.replace(tzinfo=now.tzinfo)
            elif changed_at.tzinfo is not None and now.tzinfo is None:
                now = now.replace(tzinfo=changed_at.tzinfo)
            self._startup_v2c_recovery_valid_since = changed_at
            if (now - changed_at).total_seconds() < 30:
                self.data["diagnostic"] = (
                    "Recuperación tras reinicio; esperando 30 s de estado del cargador doméstico sin cambios"
                )
                return
            self._startup_v2c_recovery_pending = False
            if session.get("ended_at") is not None:
                # A session already pending before restart stays pending.
                pass
            elif primary_state.state == "on":
                self.data["diagnostic"] = (
                    "Sesión recuperada; el cargador doméstico continúa indicando carga activa"
                )
                return
            else:
                # A restored OFF charging flag is not proof that the cable was
                # unplugged. Do not stop here: the normal phase-1 gate below
                # verifies that a configured cable sensor changed to OFF after
                # this session started before it can end the active window.
                self.data["diagnostic"] = (
                    "Recuperación tras reinicio; comprobando desconexión física del cable"
                )

        # Phase 1 is entered by a primary domestic charger OFF edge or a physical cable
        # disconnect edge. A fresh cable-disconnect reason remains authoritative
        # even while the vehicle charging sensor is delayed or still reports ON.
        if session.get("ended_at") is None:
            plugged_entity = self.config.get(CONF_PLUGGED_ENTITY)
            plugged_state = self.hass.states.get(plugged_entity) if plugged_entity else None
            cable_changed_at = (
                getattr(plugged_state, "last_changed", None)
                or getattr(plugged_state, "last_updated", None)
            )
            try:
                session_started_at = datetime.fromisoformat(session.get("started_at") or "")
                if cable_changed_at is not None and cable_changed_at.tzinfo is None and session_started_at.tzinfo is not None:
                    cable_changed_at = cable_changed_at.replace(tzinfo=session_started_at.tzinfo)
                cable_disconnected_after_start = (
                    cable_changed_at is not None
                    and cable_changed_at > session_started_at
                )
            except (TypeError, ValueError):
                cable_disconnected_after_start = False
            cable_is_disconnected = (
                plugged_state is not None
                and plugged_state.state == "off"
                and cable_disconnected_after_start
            )
            if cable_is_disconnected:
                self._stop_session(reason="cable_disconnected")
                session["finalization_reason"] = "cable_disconnected"
                session["finalization_detected_at"] = now.isoformat()
            elif (
                primary_state is not None
                and primary_state.state == "on"
                and _state_is_fresh(primary_state, now, 300)
            ):
                self.data["status"] = "charging"
                session["status"] = "charging"
                self.data["diagnostic"] = "Carga activa según el cargador doméstico"
                return
            else:
                self.data["diagnostic"] = (
                    "Esperando fin de carga o desconexión física del cable"
                )
                return

        # Phase 2: match the HA automation's odometer-change trigger. The
        # increment must be a real state change after this session began, but
        # it may be reported before or after the physical stop signal.
        odometer_start = session.get("odometer_start_km")
        odometer_entity = self.config.get(CONF_ODOMETER_ENTITY)
        odometer_state = self.hass.states.get(odometer_entity) if odometer_entity else None
        current_odometer = _number(str(session.get("odometer_last_km")))
        if current_odometer is None:
            current_odometer = self._read_odometer()
        odometer_observed_at = session.get("odometer_last_at") or (
            getattr(odometer_state, "last_changed", None)
            or getattr(odometer_state, "last_updated", None)
        )
        try:
            started_at = datetime.fromisoformat(session.get("started_at") or "")
            odometer_changed_at = (
                odometer_observed_at
                if isinstance(odometer_observed_at, datetime)
                else datetime.fromisoformat(odometer_observed_at or "")
            )
            if odometer_changed_at.tzinfo is None and started_at.tzinfo is not None:
                odometer_changed_at = odometer_changed_at.replace(tzinfo=started_at.tzinfo)
            elif odometer_changed_at.tzinfo is not None and started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=odometer_changed_at.tzinfo)
            odometer_changed_after_start = odometer_changed_at > started_at
        except (TypeError, ValueError):
            odometer_changed_after_start = False
        try:
            ended_at = datetime.fromisoformat(session.get("ended_at") or "")
        except (TypeError, ValueError):
            self.data["diagnostic"] = "Sesión pendiente; hora de fin no válida"
            return

        # The odometer may report its increase before or after the cable/
        # charger stop edge. It is valid when its actual value changed after
        # this session began; requiring a post-end timestamp loses valid trips
        # when the vehicle reports mileage before the EVSE updates its state.
        odometer_advanced = bool(
            current_odometer is not None
            and odometer_start is not None
            and current_odometer > odometer_start
            and odometer_changed_after_start
        )
        soc_max = _number(str(session.get("soc_max")))
        soc_valid = _valid_soc(soc_max)
        if not odometer_advanced or not soc_valid:
            waiting = []
            if not odometer_advanced:
                waiting.append("odómetro aumentado")
            if not soc_valid:
                waiting.append("SOC válido")
            self.data["status"] = "pending_finalization"
            session["status"] = "pending_finalization"
            self.data["diagnostic"] = (
                "Fin de carga doméstica detectado; sesión pendiente de consolidación: esperando "
                + " y ".join(waiting)
            )
            return

        session["odometer_end_km"] = current_odometer
        session["soc_end"] = soc_max
        # Keep the physical cable-disconnect cause when it initiated phase 1.
        session.setdefault("finalization_reason", "v2c_automation")

        # Match the HA automation: once the odometer state changes and
        # the odometer/SOC conditions pass, consolidate immediately. Capture
        # a final fresh energy sample opportunistically, but never make energy
        # freshness or availability an extra finalization condition.
        energy_entity = self.config.get(CONF_ENERGY_ENTITY)
        energy_state = self.hass.states.get(energy_entity) if energy_entity else None
        if energy_state is not None and _state_is_fresh(energy_state, now, 600):
            self._capture_measurements(energy_entity, energy_state.state)

        self._finalize()

    def _try_finalize(self) -> None:
        """Finalize only after every configured charging source is stopped and energy is stable."""
        session = self.data.get("session")
        if session is None:
            return
        # Defensive boundary: public sessions are finalized exclusively by
        # their OTA stop-confirmation state machine, regardless of profile strategy.
        if session.get("location_type") == "public":
            return
        strategy = self.config.get(CONF_FINALIZATION, FINALIZE_ODOMETER)
        if strategy == FINALIZE_MANUAL:
            self.data["diagnostic"] = "Carga pendiente de confirmación manual"
            return

        now = dt_util.utcnow()
        if strategy == FINALIZE_ODOMETER:
            # domestic charger recovery has its own availability timeout and stabilization
            # window; it must not be delayed by the generic startup grace.
            self._try_finalize_v2c_automation(session, now)
            return

        startup_grace_until = getattr(self, "_startup_reconcile_until", None)
        if startup_grace_until is not None and now < startup_grace_until:
            self.data["diagnostic"] = (
                "Recuperación tras reinicio; esperando 30 s de lecturas estables del EVSE"
            )
            return

        # Por cargador: only an explicit primary charger ON -> OFF transition
        # recorded in _handle_state_change may start finalization.
        if strategy == FINALIZE_IMMEDIATE:
            if session.get("ended_at") is None and self._power_is_active(now):
                self.data["diagnostic"] = "Potencia activa detectada; la sesión continúa"
                return
            if session.get("finalization_reason") != "charger_stopped" or session.get("ended_at") is None:
                self.data["diagnostic"] = "Esperando la señal de fin del cargador"
                return
            primary_entity = self.config.get(CONF_CHARGING_ENTITY)
            primary_state = self.hass.states.get(primary_entity) if primary_entity else None
            if primary_state is None or primary_state.state != "off" or not _state_is_fresh(primary_state, now, 300):
                self.data["diagnostic"] = "Fin del cargador detectado; esperando una lectura OFF válida"
                return
            observations = self._charging_observations()
            if not observations or any(value != "off" for value in observations):
                self.data["diagnostic"] = "Otra señal de carga no está confirmada OFF; se mantiene la sesión"
                return
            if self._power_is_active(now):
                self.data["diagnostic"] = "Potencia activa detectada; se mantiene la sesión"
                return
            elapsed = (now - datetime.fromisoformat(session["ended_at"])).total_seconds()
            if elapsed < 120:
                self.data["diagnostic"] = f"Fin del cargador detectado; validando estabilidad ({max(0, int(120-elapsed))} s)"
                return
            if not session.get("energy_valid"):
                self.data["diagnostic"] = "Fin del cargador detectado; esperando una lectura válida de energía"
                return
            if not self._energy_is_quiet(now):
                self.data["diagnostic"] = "Energía todavía activa o contador actualizándose; esperando estabilidad"
                return
            self._finalize()
            return

        # No strategy may fall through to a generic multi-signal finalization path.
        return

    def _refresh_battery_health(self) -> None:
        """Recalculate at restore, history changes, or a configured BMS state change."""
        try:
            config = getattr(self, "config", {})
            reference = config.get(CONF_BATTERY_REFERENCE_CAPACITY_KWH)
            efficiency = config.get(CONF_BATTERY_CHARGING_EFFICIENCY, 0.90)
            bms_entity = config.get(CONF_BMS_SOH_ENTITY)
            bms = None
            if (bms_entity and not any(key != CONF_BMS_SOH_ENTITY and value == bms_entity for key, value in config.items())
                    and getattr(self, "hass", None) is not None):
                state = self.hass.states.get(bms_entity)
                if state is not None and not state.attributes.get("restored") and state.attributes.get("unit_of_measurement") == "%":
                    value = _number(state.state)
                    observed = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
                    if value is not None and 0 < value <= 100 and isinstance(observed, datetime):
                        bms = {"soh": value, "at": observed.isoformat(), "entity_id": bms_entity}
            self.data["battery_health"] = estimate_battery_health(
                self.data.get("history", []), reference, efficiency, bms_observation=bms
            )
        except (TypeError, ValueError, OverflowError):
            _LOGGER.warning("Battery Health estimate could not be refreshed for profile %s", self.entry.entry_id, exc_info=True)
            self.data["battery_health"] = {
                "soh": None, "capacity_kwh": None, "degradation_kwh": None,
                "samples": 0, "confidence": "insufficient",
            }

    def _reconcile_recent_domestic_end_soc(self) -> bool:
        """Accept a bounded delayed endpoint without reopening or duplicating a charge."""
        if self.data.get("session") is not None:
            return False
        record = self.data.get("latest")
        if not isinstance(record, dict) or record.get("location_type") != "domestic" or record.get("soc_end_quality") != "provisional":
            return False
        end = _timestamp(record.get("ended_at"))
        now = dt_util.utcnow()
        if not end or not 0 <= (now - end).total_seconds() <= 180:
            return False
        entity_id = self.config.get(CONF_SOC_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        value = _soc_from_state(state)
        observed = _timestamp(getattr(state, "last_reported", None) or getattr(state, "last_updated", None))
        previous = _number(record.get("soc_end"))
        if (value is None or previous is None or not observed or state.attributes.get("restored")
                or not end < observed <= now or (now - observed).total_seconds() > 180
                or not 0 <= value - previous <= 2):
            return False
        # An increasing SOC within the short window can be the delayed final
        # report, but never accept it during a new charge or after further travel.
        charger_id = self.config.get(CONF_CHARGING_ENTITY)
        cable_id = self.config.get(CONF_PLUGGED_ENTITY)
        for device in (charger_id, cable_id):
            if device:
                signal = self.hass.states.get(device)
                if signal is None or signal.state != "off" or signal.attributes.get("restored"):
                    return False
        if not charger_id or self._power_is_active(now):
            return False
        power_id = self.config.get(CONF_POWER_ENTITY)
        if power_id:
            power_state = self.hass.states.get(power_id)
            if not _state_is_fresh(power_state, now, 180) or self._read_power_kw() is None:
                return False
        if self.config.get(CONF_ODOMETER_ENTITY):
            odometer = self._read_odometer(require_fresh=False)
            if odometer is None or odometer != record.get("soc_end_odometer_snapshot"):
                return False
        capacity = _number(self.config.get(CONF_BATTERY_REFERENCE_CAPACITY_KWH))
        initial = _number(record.get("soc_start"))
        energy = _number(record.get("energy_kwh"))
        if not capacity or initial is None or not energy or not record.get("energy_valid"):
            return False
        if (value - initial) * capacity / 100 > energy + capacity / 100:
            return False
        record.update(soc_end_original=previous, soc_end=value, soc_end_quality="late_observation",
                      soc_end_observed_at=observed.isoformat())
        samples = record.get("curve_samples") or []
        samples = [*samples, {"at": observed.isoformat(), "soc_at": observed.isoformat(), "soc_pct": value}]
        if len(samples) > _CURVE_LIMIT:
            record["curve_compacted"] = True
        record["curve_samples"] = _compact_curve(samples)
        record["energy_efficiency"] = calculate_session_efficiency(record, capacity)
        record["categorized_energy_efficiency"] = calculate_categorized_session_efficiency(record, capacity)
        self.data["energy_efficiency"] = record["energy_efficiency"]
        self.data["categorized_energy_efficiency"] = record["categorized_energy_efficiency"]
        # The authoritative history entry may be a separate object after a restart.
        for item in self.data.get("history", []):
            if item.get("session_id") == record.get("session_id"):
                item.update(record)
                break
        self._refresh_battery_health()
        return True

    def _finalize(self) -> None:
        """Commit an immutable summary to history."""
        session = self.data.get("session")
        if session is None:
            return
        # End SOC must come from a post-start report close to session end.
        # Prefer the latest reading; if it is stale, a recently observed session
        # maximum is a safe fallback. Never reuse the start baseline by itself.
        started_at = session.get("started_at")
        ended_at = session.get("ended_at")

        # Capture the latest fresh post-start SOC directly at finalization.
        # This avoids mutating coordinator data on every poll just to refresh
        # a timestamp while still allowing an unchanged SOC to be the end value.
        entity_id = self.config.get(CONF_SOC_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id and getattr(self, "hass", None) else None
        if state is not None and not state.attributes.get("restored") and (state.attributes.get("unit_of_measurement") or "").strip() == "%":
            observed_at = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
            try:
                start_at = datetime.fromisoformat(started_at or "")
                end_at = datetime.fromisoformat(ended_at or "")
                if observed_at is not None:
                    if observed_at.tzinfo is None:
                        observed_at = observed_at.replace(tzinfo=start_at.tzinfo or timezone.utc)
                    if start_at.tzinfo is None:
                        start_at = start_at.replace(tzinfo=observed_at.tzinfo)
                    if end_at.tzinfo is None:
                        end_at = end_at.replace(tzinfo=observed_at.tzinfo)
                    age = (dt_util.utcnow() - observed_at).total_seconds()
                    value = _number(state.state)
                    if (
                        observed_at >= start_at
                        and abs((end_at - observed_at).total_seconds()) <= 600
                        and 0 <= age <= 600
                        and _soc_from_state(state) is not None
                    ):
                        value = _soc_from_state(state)
                        session["soc_last"] = value
                        session["soc_last_at"] = observed_at.isoformat()
                        if session.get("soc_max") is None or value >= session["soc_max"]:
                            session["soc_max"] = value
                            session["soc_max_at"] = observed_at.isoformat()
            except (TypeError, ValueError):
                pass

        # The domestic charger automation stores the maximum valid SOC observed during
        # the session and does not impose a ten-minute freshness window.
        soc_end = (
            session.get("soc_max")
            if session.get("finalization_reason") in ("v2c_automation", "cable_disconnected")
            else None
        )
        for candidate_key, timestamp_key in (() if soc_end is not None else (
            ("soc_last", "soc_last_at"),
            ("soc_max", "soc_max_at"),
        )):
            candidate = session.get(candidate_key)
            observed = session.get(timestamp_key)
            if candidate is None or not observed or not started_at or not ended_at:
                continue
            try:
                observed_at = datetime.fromisoformat(observed)
                start_at = datetime.fromisoformat(started_at)
                end_at = datetime.fromisoformat(ended_at)
                if observed_at < start_at:
                    continue
                if abs((end_at - observed_at).total_seconds()) > 600:
                    continue
            except (TypeError, ValueError):
                continue
            soc_end = candidate
            break
        # A long terminal pause may outlive both the normal ten-minute
        # reading window and the manual/charger close. Recover only a maximum
        # actually corroborated by the retained terminal-pause curve.
        if soc_end is None and session.get("location_type") == "domestic":
            candidate = _number(session.get("soc_max"))
            reference = getattr(self, "config", {}).get(CONF_BATTERY_REFERENCE_CAPACITY_KWH)
            if _valid_soc(candidate) and _domestic_transfer_end_soc_evidence(
                    {**session, "soc_end": candidate}, reference) is not None:
                soc_end = candidate
        session["soc_end"] = (
            soc_end if _valid_soc(soc_end) else None
        )
        if "soc_start_quality" in session and _valid_soc(soc_end):
            endpoint_at = _timestamp(session.get("soc_max_at") if soc_end == session.get("soc_max") else session.get("soc_last_at"))
            end_boundary = _timestamp(ended_at)
            session["soc_end_observed_at"] = endpoint_at.isoformat() if endpoint_at else None
            session["soc_end_quality"] = ("confirmed" if endpoint_at and end_boundary and
                                          abs((end_boundary - endpoint_at).total_seconds()) <= 120 else "provisional")
            self._confirm_domestic_transfer_end_soc(session)
            if session["soc_end_quality"] == "provisional" and self.config.get(CONF_ODOMETER_ENTITY):
                session["soc_end_odometer_snapshot"] = self._read_odometer(require_fresh=False)
        price = session.get("price_per_kwh")
        energy = session.get("energy_kwh")
        buckets = session.get("tariff_breakdown") or {}
        known_cost = None
        if buckets:
            known_cost = round(sum(item["cost"] for item in buckets.values()), 4)
            session["tariff_breakdown"] = {
                name: {
                    **item,
                    "energy_kwh": round(item["energy_kwh"], 4),
                    "cost": round(item["cost"], 4),
                }
                for name, item in buckets.items()
            }
        elif not self.config.get("tariff_periods") and session.get("energy_valid") and energy is not None and price is not None:
            known_cost = round(energy * price, 4)
            session["priced_energy_kwh"] = energy
        session["known_cost"] = known_cost
        complete = bool(
            session.get("cost_complete", True)
            and session.get("energy_valid")
            and energy is not None
            and session.get("priced_energy_kwh", 0.0) >= energy - 0.0001
        )
        session["cost"] = round(known_cost, 2) if complete and known_cost is not None else None
        session["cost_status"] = "complete" if complete else (
            "partial" if known_cost is not None else "unknown"
        )
        if self.config.get(CONF_DC_ENERGY_ENTITY):
            self._capture_dc_energy_measurement()
        dc_end = _timestamp(session.get("domestic_transfer_end_at") or session.get("ended_at"))
        dc_positive = _timestamp(session.get("dc_energy_last_positive_at"))
        if dc_end and dc_positive and (dc_positive-dc_end).total_seconds()>600:
            session["dc_energy_complete"] = False
        if session.get("dc_energy_source_entity") != self.config.get(CONF_DC_ENERGY_ENTITY):
            session["dc_energy_valid"] = False
        if self.config.get(CONF_DC_ENERGY_ENTITY) and self._read_dc_energy_kwh() is None:
            session["dc_energy_valid"] = False
        # Mark the record completed before calculating efficiency so the
        # calculator uses the finalized SOC endpoint (soc_end), not the
        # in-progress fallback (soc_last/soc_max), and returns status=available.
        session["status"] = "completed"
        session["completed_at"] = dt_util.utcnow().isoformat()
        session["energy_efficiency_ac_valid"] = self._read_energy_kwh() is not None
        # Freeze the confirmed wallbox-output energy boundary into explicit
        # category fields. A stale/missing live counter cannot validate the
        # stored total as a fresh measurement.
        session["energy_input_kwh"] = session.get("energy_kwh")
        session["energy_input_valid"] = bool(
            session.get("energy_valid") and session["energy_efficiency_ac_valid"]
        )
        efficiency_record = session if session["energy_efficiency_ac_valid"] else {
            **session, "energy_valid": False, "energy_input_valid": False
        }
        session["energy_efficiency"] = calculate_session_efficiency(
            efficiency_record, getattr(self, "config", {}).get(CONF_BATTERY_REFERENCE_CAPACITY_KWH)
        )
        self.data["energy_efficiency"] = session["energy_efficiency"]
        # The categorized result is stored independently. An unverified meter
        # boundary intentionally yields unknown_measurement_point rather than
        # publishing an ungrounded domestic efficiency percentage.
        from .energy_efficiency import calculate_categorized_session_efficiency
        session["categorized_energy_efficiency"] = calculate_categorized_session_efficiency(
            efficiency_record,
            getattr(self, "config", {}).get(CONF_BATTERY_REFERENCE_CAPACITY_KWH),
        )
        self.data["categorized_energy_efficiency"] = session["categorized_energy_efficiency"]
        # Measured positive intervals and complete meter/effective-time estimates
        # are different evidence. Do not use total connected time as charge time.
        power_samples = session.get("learning_power_samples") or session.get("power_samples") or []
        average, coverage = measured_power_average(power_samples)
        if average is not None:
            session["average_power_kw"] = average
            session["average_power_source"] = "sensor"
            session["average_power_covered_seconds"] = coverage
        duration = session_duration_summary(session)
        if (
            average is None
            and self.config.get(CONF_POWER_SOURCE_MODE, POWER_SOURCE_AUTOMATIC) == POWER_SOURCE_AUTOMATIC
            and session.get("energy_valid") and session.get("energy_meter_complete") is True
            and duration["duration_basis"] == "effective"
        ):
            seconds = duration["effective_duration_seconds"]
            delivered_kwh = _number(session.get("energy_kwh"))
            estimated_power = delivered_kwh * 3600 / seconds if delivered_kwh is not None and seconds > 0 else None
            if estimated_power is not None and 0.05 < estimated_power <= MAX_POWER_KW:
                session["average_power_kw"] = round(estimated_power, 3)
                session["average_power_source"] = "energy_effective_time_estimate"
        # Raw telemetry is only needed while allocating the active session.
        # Keep the compact tariff result, not thousands of power samples, in history.
        session.pop("power_samples", None)
        session.pop("learning_power_samples", None)
        session.pop("price_samples", None)
        record = dict(session)
        record["session_id"] = record["started_at"]
        self.data["latest"] = record
        # Idempotent commit: a recovered active session may already have a
        # historical copy (for example after interruption between snapshot
        # writes). Replace that copy using the stable session identifier.
        history = self.data.get("history", [])
        if not isinstance(history, list):
            history = []
        session_id = record["session_id"]
        history = [
            old_record for old_record in history
            if not isinstance(old_record, dict)
            or old_record.get("session_id") != session_id
        ]
        self.data["history"] = ([record] + history)[:MAX_HISTORY]
        for old_record in self.data["history"][20:]:
            if isinstance(old_record, dict):
                old_record.pop("curve_samples", None)
        # Battery Health is derived after a session is committed; failures here
        # must never interfere with domestic charger completion events or session finalization.
        self._refresh_battery_health()

        # Keep compatibility with the original two-phase C10 automation:
        # downstream automations may subscribe to this event after (and only
        # after) the odometer/SOC phase has committed the session.
        if (
            session.get("finalization_reason") in ("v2c_automation", "cable_disconnected")
            and getattr(self, "hass", None) is not None
            and getattr(self.hass, "bus", None) is not None
        ):
            energy_kwh = _number(session.get("energy_kwh")) or 0.0
            price = _number(session.get("price_per_kwh")) or 0.0
            self.hass.bus.async_fire(
                "c10_carga_completada",
                {
                    "fecha_fin": session.get("ended_at"),
                    "fuente": "V2C",
                    "soc_inicio": _number(session.get("soc_start")) or 0.0,
                    "soc_final": _number(session.get("soc_end")) or 0.0,
                    "energia_kwh": energy_kwh,
                    "coste_euros": round(energy_kwh * price, 2),
                },
            )

        self.data["session"] = None
        self.data["status"] = "idle"
        self.data["diagnostic"] = "Última carga consolidada"

    def _manual_finalization_safe(self) -> bool:
        """Require every configured charging signal OFF and valid fresh zero power."""
        expected_entities = self._charging_entity_ids()
        if not expected_entities:
            return False

        observations = self._charging_observations()
        if (
            len(observations) != len(expected_entities)
            or any(value != "off" for value in observations)
        ):
            return False

        power_entity = self.config.get(CONF_POWER_ENTITY)
        if power_entity:
            now = dt_util.utcnow()
            power_state = self.hass.states.get(power_entity)
            if not _state_is_fresh(power_state, now, 180):
                return False
            power = self._read_power_kw()
            if power is None or power > 0.05:
                return False
        return True

    async def async_manual_finalize(self) -> bool:
        """Finalize a stopped session after explicit user confirmation."""
        session = self.data.get("session")
        if session is None or session.get("ended_at") is None:
            return False

        # Reuse the exact availability gate at press time. This also rejects
        # missing/stale power telemetry instead of treating it as zero draw.
        if not self._manual_finalization_safe():
            self.data["diagnostic"] = (
                "Confirmación manual bloqueada: actividad de carga no descartada; falta confirmar que todas las señales están OFF"
            )
            self.async_set_updated_data(self.data)
            self._schedule_save()
            return False

        self._finalize()
        self.async_set_updated_data(self.data)
        await self._async_save()
        return True

    def _schedule_save(self) -> None:
        """Coalesce bursts of state changes into one delayed Store write."""
        if getattr(self, "_charge_tracker_shutdown", False):
            return
        self.store.async_delay_save(lambda: self.data, 1.0)

    async def _async_save(self) -> None:
        """Persist state and history immediately."""
        await self.store.async_save(self.data)

    async def async_shutdown(self) -> None:
        """Stop Home Assistant refreshes, remove listeners and persist final state."""
        if getattr(self, "_charge_tracker_shutdown", False):
            return
        self._charge_tracker_shutdown = True
        refresh_task = getattr(self,"_public_refresh_task",None)
        if refresh_task is not None and not refresh_task.done():
            refresh_task.cancel()
            await asyncio.gather(refresh_task,return_exceptions=True)

        # The parent owns the periodic refresh handle and debouncer. Skipping
        # this call leaves scheduled work alive after a config entry unload.
        await super().async_shutdown()

        unsubscribers, self._unsub = self._unsub, []
        for unsub in unsubscribers:
            try:
                unsub()
            except ValueError:
                # Home Assistant may already have removed the listener while
                # unloading/reloading the config entry. Shutdown must remain
                # idempotent and continue cleaning up the remaining listeners.
                _LOGGER.debug("Listener was already removed during coordinator shutdown")
        await self._async_save()
