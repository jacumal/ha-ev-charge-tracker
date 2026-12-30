"""Lightweight, conservative battery-health estimation helpers.

Only completed sessions with plausible SOC and AC-energy deltas are considered.
A charger-side energy meter does not directly measure energy stored in the
battery, so an explicit charging-efficiency factor is required before deriving stored battery capacity.
"""

from __future__ import annotations

from statistics import median

DEFAULT_CHARGING_EFFICIENCY = 0.90
MIN_SOC_DELTA = 15.0
MIN_ENERGY_KWH = 5.0
MAX_ENERGY_KWH = 120.0
MAX_SESSION_HOURS = 36.0
MAX_SAMPLES = 30


def _finite_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def session_capacity_sample_diagnostic(record: dict, efficiency: float = DEFAULT_CHARGING_EFFICIENCY):
    """Return a capacity sample and a stable reason when a record is rejected.

    Older persisted completed sessions may predate the energy_valid flag.
    For those legacy records, a positive finite energy value is sufficient;
    an explicit energy_valid=False is still respected.
    """
    if not isinstance(record, dict):
        return None, "registro_no_valido"
    if record.get("status") != "completed":
        return None, "sesion_no_completada"
    if record.get("soc_start_quality") == "provisional" or record.get("soc_end_quality") == "provisional":
        return None, "soc_provisional"
    energy = _finite_number(record.get("energy_kwh"))
    soc_start = _finite_number(record.get("soc_start"))
    soc_end = _finite_number(record.get("soc_end"))
    if record.get("energy_valid") is False:
        return None, "energia_no_validada"
    if energy is None:
        return None, "energia_ausente_o_no_numerica"
    if soc_start is None:
        return None, "soc_inicial_ausente"
    if soc_end is None:
        return None, "soc_final_ausente"
    if not (MIN_ENERGY_KWH <= energy <= MAX_ENERGY_KWH):
        return None, "energia_fuera_de_rango"
    if not (0 <= soc_start <= 100 and 0 <= soc_end <= 100):
        return None, "soc_fuera_de_rango"
    delta_soc = soc_end - soc_start
    if not (MIN_SOC_DELTA <= delta_soc <= 90):
        return None, "incremento_soc_fuera_de_rango"
    efficiency_value = _finite_number(efficiency)
    if efficiency_value is None or not (0 < efficiency_value <= 1):
        return None, "eficiencia_no_valida"
    try:
        from datetime import datetime
        started = datetime.fromisoformat(record.get("started_at") or "")
        ended = datetime.fromisoformat(record.get("ended_at") or "")
        if started.tzinfo is None:
            from datetime import timezone
            started = started.replace(tzinfo=timezone.utc)
        if ended.tzinfo is None:
            from datetime import timezone
            ended = ended.replace(tzinfo=timezone.utc)
        elapsed = (ended - started).total_seconds() / 3600
    except (TypeError, ValueError, OverflowError):
        return None, "fechas_no_validas"
    if not (0 < elapsed <= MAX_SESSION_HOURS):
        return None, "duracion_fuera_de_rango"
    return round(energy * efficiency_value / (delta_soc / 100), 3), None


def session_capacity_sample(record: dict, efficiency: float = DEFAULT_CHARGING_EFFICIENCY):
    """Return a conservative stored-capacity estimate (kWh), or None."""
    return session_capacity_sample_diagnostic(record, efficiency)[0]


def estimate_battery_health(records, reference_capacity_kwh: float, efficiency: float = DEFAULT_CHARGING_EFFICIENCY):
    """Summarize recent valid samples using a median and bounded history."""
    reference = _finite_number(reference_capacity_kwh)
    efficiency_value = _finite_number(efficiency)
    samples = []
    rejected = {}
    all_records = records or []
    for record in all_records:
        value, reason = session_capacity_sample_diagnostic(record, efficiency)
        if value is not None:
            samples.append(value)
        else:
            rejected[reason] = rejected.get(reason, 0) + 1
    samples = samples[:MAX_SAMPLES]
    diagnostics = {"rejected_sessions": rejected, "total_sessions": len(all_records)}
    if len(samples) < 3:
        return {"soh": None, "capacity_kwh": None, "degradation_kwh": None, "samples": len(samples), "confidence": "insufficient", **diagnostics}
    # Median rejects isolated outliers without a costly statistical dependency.
    capacity = median(samples)
    confidence = "low" if len(samples) < 6 else "medium" if len(samples) < 12 else "good"
    # Capacity can be estimated without a nominal reference, but SOH cannot.
    if reference is None or reference <= 0:
        return {
            "soh": None, "capacity_kwh": round(capacity, 2),
            "degradation_kwh": None, "samples": len(samples),
            "confidence": confidence, "efficiency_assumption": efficiency_value,
            **diagnostics,
        }
    capacity_above_reference = capacity > reference
    soh = max(0.0, min(100.0, capacity / reference * 100))
    return {
        "soh": round(soh, 1),
        "capacity_above_reference": capacity_above_reference,
        "capacity_kwh": round(capacity, 2),
        "degradation_kwh": round(max(0.0, reference - capacity), 2),
        "reference_capacity_kwh": reference,
        "samples": len(samples),
        "confidence": confidence,
        "efficiency_assumption": efficiency_value,
        **diagnostics,
    }
