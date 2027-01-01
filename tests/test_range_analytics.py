"""Range estimators distinguish vehicle extrapolation from consumption evidence."""
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
import pytest
from custom_components.ev_charge_tracker.range_analytics import (
    range_projection, consumption_range, consumption_energy_basis,
)

NOW=datetime(2027,1,1,11,tzinfo=timezone.utc)

def state(value, unit, age=0, restored=False):
    return SimpleNamespace(state=str(value),attributes={"unit_of_measurement":unit,"restored":restored},last_reported=NOW-timedelta(seconds=age))


def test_coherent_retained_projection_not_recomputed_from_different_report_times():
    first=range_projection(state(50,"%",3600),state(200,"km",3601),NOW)
    assert first["projection_status"]=="last_reading"
    assert first["projection_km"]==400
    assert first["source_age_seconds"]==3601
    later=range_projection(state(80,"%"),state(200,"km",3600),NOW,first)
    assert later["projection_status"]=="retained"
    assert later["projection_km"]==400 # not the fictitious 250 km
    assert range_projection(state(80,"%"),state(200,"km",3600),NOW)["projection_status"]=="asynchronous"
    assert range_projection(state(4,"%"),state(20,"km"),NOW)["projection_status"]=="low_soc"
    assert range_projection(state(50,"%",restored=True),state(200,"km"),NOW)["projection_km"] is None


def test_consumption_range_is_independent_and_uses_reference_capacity():
    cfg={"battery_reference_capacity_kwh":81.9,"consumption_six_week_average":"sensor.avg"}
    result=consumption_range(cfg,{"sensor.avg":state(200,"Wh/km",3600)}.get,NOW)
    assert result["consumption_range_km"]==410
    assert result["consumption_kwh_per_100km"]==20
    assert result["consumption_range_basis"]=="vehicle_average"
    assert result["consumption_age_seconds"]==3600


def test_lifetime_range_requires_declared_vehicle_source_and_aligned_counters():
    cfg={"battery_reference_capacity_kwh":80,"consumption_total_energy":"sensor.energy","odometer_entity":"sensor.odo"}
    data={"sensor.energy":state(1000,"kWh"),"sensor.odo":state(5000,"km")}
    assert consumption_range(cfg,data.get,NOW)["consumption_range_km"] is None
    cfg["consumption_energy_basis"]="vehicle"
    assert consumption_range(cfg,data.get,NOW)["consumption_range_km"]==400
    cfg["energy_entity"]="sensor.energy"
    assert consumption_energy_basis(cfg)=="charger"
    assert consumption_range(cfg,data.get,NOW)["consumption_range_km"] is None
    cfg.pop("energy_entity")
    data["sensor.odo"]=state(5000,"km",3600)
    assert consumption_range(cfg,data.get,NOW)["consumption_range_km"] is None
