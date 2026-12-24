"""Regression tests for public-session isolation in the coordinator."""

import asyncio
from unittest.mock import AsyncMock

from custom_components.ev_charge_tracker.coordinator import EVChargeCoordinator
from custom_components.ev_charge_tracker.const import CONF_FINALIZATION, FINALIZE_ODOMETER


def _public_coordinator():
    coordinator = object.__new__(EVChargeCoordinator)
    coordinator.config = {CONF_FINALIZATION: FINALIZE_ODOMETER}
    coordinator.data = {
        "status": "charging",
        "session": {
            "location_type": "public",
            "started_at": "2026-12-24T08:00:00+00:00",
            "ended_at": None,
            "status": "charging",
            "public_energy_kwh": 0.0,
        },
        "history": [],
        "latest": None,
    }
    return coordinator


def test_generic_finalizer_never_processes_a_public_session():
    coordinator = _public_coordinator()
    called = []
    coordinator._try_finalize_v2c_automation = lambda *_: called.append("v2c")

    coordinator._try_finalize()

    assert called == []
    assert coordinator.data["session"]["ended_at"] is None
    assert coordinator.data["status"] == "charging"


def test_periodic_update_uses_public_stop_gate_without_domestic_measurements():
    coordinator = _public_coordinator()
    calls = []
    coordinator._reconcile_source_diagnostics = lambda: False
    coordinator._check_public_stop_timeout = lambda: calls.append("public_stop")
    coordinator._refresh_source_diagnostic = lambda: None
    coordinator._async_save = AsyncMock()

    def domestic_path_must_not_run():
        raise AssertionError("Domestic measurement path ran during a public session")

    coordinator._capture_soc_observation = domestic_path_must_not_run
    coordinator._capture_curve_sample = domestic_path_must_not_run
    coordinator._capture_vampire_drain_observation = domestic_path_must_not_run
    coordinator._try_finalize = domestic_path_must_not_run
    coordinator._refresh_energy_efficiency = domestic_path_must_not_run
    coordinator._async_check_vampire_drain_alert = domestic_path_must_not_run

    result = asyncio.run(coordinator._async_update_data())

    assert result is coordinator.data
    assert calls == ["public_stop"]
    coordinator._async_save.assert_not_awaited()
    assert coordinator.data["session"]["location_type"] == "public"
