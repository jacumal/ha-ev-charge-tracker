"""Conservative, provenance-aware usable capacity estimation.

Charger energy cannot identify capacity and charging losses separately.
Ranges below are sensitivity ranges, not statistical confidence intervals.
"""
from __future__ import annotations

from datetime import datetime, timezone
from statistics import median
import math

DEFAULT_CHARGING_EFFICIENCY = 0.90
MIN_SOC_DELTA = 15.0
MIN_ENERGY_KWH = 5.0
MAX_ENERGY_KWH = 500.0
MAX_SESSION_HOURS = 36.0
MAX_SAMPLES = 30
MIN_SAMPLES = 3
ETA_SENSITIVITY = 0.10
SOC_DELTA_UNCERTAINTY = 1.0


def _finite_number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _timestamp(value):
    try:
        value = datetime.fromisoformat(value)
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _observation(record, efficiency):
    if not isinstance(record, dict):
        return None, "registro_no_valido"
    if record.get("status") != "completed":
        return None, "sesion_no_completada"
    if any(record.get(key) in ("provisional", "early_observation", "missing")
           for key in ("soc_start_quality", "soc_end_quality")):
        return None, "soc_no_confirmado"
    start, end = (_finite_number(record.get(key)) for key in ("soc_start", "soc_end"))
    if start is None:
        return None, "soc_inicial_ausente"
    if end is None:
        return None, "soc_final_ausente"
    if not (0 <= start <= 100 and 0 <= end <= 100):
        return None, "soc_fuera_de_rango"
    delta = end - start
    if not MIN_SOC_DELTA <= delta <= 90:
        return None, "incremento_soc_fuera_de_rango"
    started, ended = (_timestamp(record.get(key)) for key in ("started_at", "ended_at"))
    if not started or not ended:
        return None, "fechas_no_validas"
    if not 0 < (ended-started).total_seconds() <= MAX_SESSION_HOURS * 3600:
        return None, "duracion_fuera_de_rango"

    # Independent net battery energy, not an efficiency output or SOC estimate.
    # Older DC accumulators lack completeness evidence; only a proven complete
    # configured accumulator may train battery health.
    direct = _finite_number(record.get("battery_energy_kwh")) if (
        record.get("battery_energy_valid") is True
        and record.get("battery_energy_complete") is not False
        and record.get("battery_energy_method", "direct_battery_measurement") in
        ("direct_battery_measurement", "direct_dc_sensor")
    ) else None
    if direct is None and (record.get("dc_energy_valid") is True
            and record.get("dc_energy_complete") is True
            and record.get("dc_energy_source_entity")
            and record.get("dc_energy_source_entity") != (record.get("energy_input_source_entity") or record.get("energy_source_entity"))):
        direct = _finite_number(record.get("dc_energy_kwh"))
    location, charging_type = record.get("location_type"), record.get("charging_type")
    boundary = record.get("energy_measurement_point")
    legacy = location is None and charging_type is None and boundary is None
    if direct is not None and direct > 0:
        energy, method, eta, eta_low, eta_high = direct, "direct_battery_energy", 1.0, 1.0, 1.0
        # Contradictory independent charger measurement disqualifies a sample.
        charger = _finite_number(record.get("energy_input_kwh")) if (
            record.get("energy_input_valid") is True and record.get("energy_measurement_point_verified") is True
        ) else None
        if charger is not None and direct > charger:
            return None, "energia_inconsistente"
    else:
        # Without a battery-side counter the configured efficiency assumption
        # is applicable to comparable domestic AC sessions only. Public tickets
        # and partial OTA energy are NEVER treated as battery capacity evidence.
        if record.get("energy_source") == "vehicle_ota_power_integration" or record.get("energy_input_method") == "vehicle_side_power_telemetry":
            return None, "energia_bateria_independiente_ausente"
        if not legacy and (location, charging_type) != ("domestic", "ac"):
            return None, "energia_bateria_independiente_ausente"
        if not legacy and (boundary != "domestic_ac_meter"
                or record.get("energy_measurement_point_verified") is not True):
            return None, "punto_medida_no_verificado"
        if (record.get("energy_valid") is False
                or record.get("energy_meter_complete") is False
                or record.get("energy_input_valid") is False
                or record.get("energy_efficiency_ac_valid") is False
                or record.get("measurement_quality") in ("partial", "invalid", "incomplete")):
            return None, "energia_no_validada"
        energy = _finite_number(record.get("energy_input_kwh"))
        if energy is None:
            energy = _finite_number(record.get("energy_kwh"))
        eta = _finite_number(efficiency)
        if eta is None or not 0.70 <= eta <= 1:
            return None, "eficiencia_no_valida"
        eta_low, eta_high = max(0.70, eta-ETA_SENSITIVITY), min(1.0, eta+ETA_SENSITIVITY)
        confirmed_soc = all(record.get(key) in ("confirmed", "corroborated") for key in ("soc_start_quality", "soc_end_quality"))
        method = "legacy_charger_assumption" if legacy or not confirmed_soc else "charger_assumption"

    if energy is None:
        return None, "energia_ausente_o_no_numerica"
    if not MIN_ENERGY_KWH <= energy <= MAX_ENERGY_KWH:
        return None, "energia_fuera_de_rango"
    center = energy * eta / (delta / 100)
    low = energy * eta_low / ((delta+SOC_DELTA_UNCERTAINTY) / 100)
    high = energy * eta_high / ((delta-SOC_DELTA_UNCERTAINTY) / 100)
    if not 0 < center <= 500:
        return None, "capacidad_fuera_de_rango"
    return {"capacity": center, "low": low, "high": high, "method": method,
            "at": started, "delta_soc": delta,
            "confirmed_soc": all(record.get(key) in ("confirmed", "corroborated") for key in ("soc_start_quality", "soc_end_quality"))}, None


def session_capacity_sample_diagnostic(record: dict, efficiency: float = DEFAULT_CHARGING_EFFICIENCY):
    observation, reason = _observation(record, efficiency)
    return (round(observation["capacity"], 3), None) if observation else (None, reason)


def session_capacity_sample(record: dict, efficiency: float = DEFAULT_CHARGING_EFFICIENCY):
    return session_capacity_sample_diagnostic(record, efficiency)[0]


def estimate_battery_health(records, reference_capacity_kwh: float,
                            efficiency: float = DEFAULT_CHARGING_EFFICIENCY,
                            *, bms_observation=None):
    """Use one independent method at a time; never train on derived efficiency."""
    reference = _finite_number(reference_capacity_kwh)
    reference = reference if reference and reference > 0 else None
    rejected, groups, seen = {}, {}, set()
    all_records = records or []
    def reject(reason):
        rejected[reason] = rejected.get(reason, 0) + 1
    for record in all_records:
        observation, reason = _observation(record, efficiency)
        if observation is None:
            reject(reason)
            continue
        identity = observation["at"]
        if identity in seen:
            reject("sesion_duplicada")
            continue
        seen.add(identity)
        groups.setdefault(observation["method"], []).append(observation)
    # Prefer independent battery measurements; don't combine their values with
    # estimates that assume charging loss. Never mix legacy and verified AC.
    methods = ("direct_battery_energy", "charger_assumption", "legacy_charger_assumption")
    method = next((name for name in methods if len(groups.get(name, [])) >= MIN_SAMPLES),
                  next((name for name in methods if groups.get(name)), None))
    selected = sorted(groups.get(method, []), key=lambda item: item["at"], reverse=True)[:MAX_SAMPLES]
    for name, observations in groups.items():
        unused = len(observations) - (len(selected) if name == method else 0)
        if unused:
            rejected["metodo_no_comparable_o_limite"] = rejected.get("metodo_no_comparable_o_limite", 0) + unused
    diagnostics = {"rejected_sessions": rejected, "total_sessions": len(all_records),
                   "samples": len(selected), "sample_methods": {name: len(items) for name, items in groups.items()},
                   "reference_capacity_kwh": reference, "method": method,
                   "efficiency_assumption": _finite_number(efficiency) if method in ("charger_assumption", "legacy_charger_assumption") else None}
    # The configured BMS sensor is the preferred source, not a model target.
    # Its capacity conversion is still conditional on the nominal reference.
    bms = _finite_number(bms_observation.get("soh")) if isinstance(bms_observation, dict) else None
    if bms is not None and 0 < bms <= 100:
        capacity = reference*bms/100 if reference else None
        return {**diagnostics, "method": "bms_reported", "soh": round(bms, 1),
                "capacity_kwh": round(capacity, 2) if capacity is not None else None,
                "degradation_kwh": round(reference-capacity, 2) if capacity is not None else None,
                "confidence": "bms_reported", "bms_observed_at": bms_observation.get("at"),
                "bms_source_entity": bms_observation.get("entity_id")}
    if len(selected) < MIN_SAMPLES:
        return {**diagnostics, "soh": None, "capacity_kwh": None, "degradation_kwh": None,
                "confidence": "insufficient"}
    vals = [sample["capacity"] for sample in selected]
    center = median(vals)
    # Robust center and median absolute deviation. The interval deliberately
    # includes both sample spread and the physical assumption sensitivity.
    mad = median(abs(value-center) for value in vals)
    dispersion = mad/center*100
    low = max(0, median(sample["low"] for sample in selected)-1.4826*mad)
    high = median(sample["high"] for sample in selected)+1.4826*mad
    span_days = (selected[0]["at"]-selected[-1]["at"]).total_seconds()/86400
    confidence = "low"
    if method == "direct_battery_energy" and all(sample["confirmed_soc"] for sample in selected):
        if len(selected) >= 12 and span_days >= 30 and dispersion <= 3:
            confidence = "good"
        elif len(selected) >= 6 and span_days >= 7 and dispersion <= 5:
            confidence = "medium"
    # Trend compares two non-overlapping cohorts of the same method. Never
    # interpret it as irreversible degradation; temperature can change it.
    trend = None
    if len(selected) >= 6 and span_days >= 30 and dispersion <= 5:
        half = len(selected)//2
        older = median(vals[half:])
        trend = round((median(vals[:half])-older)/older*100, 2)
    result = {**diagnostics, "confidence": confidence, "capacity_kwh": round(center, 2),
              "capacity_range_kwh": [round(low, 2), round(high, 2)],
              "dispersion_pct": round(dispersion, 2), "sample_span_days": round(span_days, 1),
              "relative_capacity_trend_pct": trend, "uncertainty_method": "sensitivity_not_confidence_interval",
              "soh": None, "degradation_kwh": None}
    if reference:
        result.update(soh=round(min(100, center/reference*100),1),
                      capacity_above_reference=center>reference,
                      soh_range_pct=[round(low/reference*100,1),round(high/reference*100,1)],
                      degradation_kwh=round(max(0,reference-center),2),
                      nominal_within_range=low<=reference<=high)
    return result
