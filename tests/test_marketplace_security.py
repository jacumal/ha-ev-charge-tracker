"""Public Marketplace safety: permissions, redacted diagnostics and frontend lifecycle."""
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock, patch
import json

import pytest

from homeassistant.auth.permissions.const import POLICY_READ, POLICY_CONTROL
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from custom_components.ev_charge_tracker import (
    DOMAIN, FRONTEND_MODULE_URL_KEY, _versioned_card_url, _register_card_for_profile, _unregister_card_for_profile,
)
from custom_components.ev_charge_tracker import websocket as ws
from custom_components.ev_charge_tracker.diagnostics import async_get_config_entry_diagnostics


def connection(read=(), control=(), active=True):
    return SimpleNamespace(
        user=SimpleNamespace(is_active=active,
            permissions=SimpleNamespace(check_entity=lambda entity,policy: entity in (read if policy==POLICY_READ else control))),
        send_error=Mock(),send_result=Mock(),
    )


def registry():
    def get_entity_id(domain, integration, unique_id):
        return domain+"."+unique_id.replace("-","_")
    return SimpleNamespace(async_get_entity_id=get_entity_id)


def setup_profiles():
    p1=SimpleNamespace(async_correct_session_location=AsyncMock(return_value=True),
                       async_correct_session_charging_type=AsyncMock(return_value=True),
                       async_set_public_session_cost=AsyncMock(return_value=True),
                       async_set_public_session_receipt_energy=AsyncMock(return_value=True))
    p2=SimpleNamespace(async_correct_session_location=AsyncMock(return_value=True),
                       async_correct_session_charging_type=AsyncMock(return_value=True),
                       async_set_public_session_cost=AsyncMock(return_value=True),
                       async_set_public_session_receipt_energy=AsyncMock(return_value=True))
    hass=SimpleNamespace(data={DOMAIN:{"p1":p1,"p2":p2,"_profile_registry":{"profiles":{
        "p1":{"vehicle_name":"Authorized EV","soc_entity":"sensor.allowed_soc","energy_entity":"sensor.restricted_energy"},
        "p2":{"vehicle_name":"PRIVATE OTHER EV","soc_entity":"sensor.private_soc"},
        "unloaded":{"vehicle_name":"UNLOADED PROFILE"},
    }}}})
    return hass,p1,p2


@pytest.mark.asyncio
async def test_profile_discovery_filters_unreadable_profiles_and_sources():
    hass,_,_=setup_profiles()
    user=connection(read={"sensor.p1_history","sensor.allowed_soc","button.p1_manual_finalize"},control=set())
    with patch.object(ws.er,"async_get",return_value=registry()):
        await ws.websocket_get_profiles.__wrapped__(hass,user,{"id":1})
    profiles=user.send_result.call_args.args[1]["profiles"]
    assert len(profiles)==1 and profiles[0]["entry_id"]=="p1"
    assert profiles[0]["can_edit_history"] is False
    assert profiles[0]["entities"]["current_soc"]=="sensor.allowed_soc"
    assert profiles[0]["entities"]["energy_source"] is None
    assert profiles[0]["entities"]["manual_finalize"] is None
    assert "PRIVATE OTHER EV" not in json.dumps(profiles)


@pytest.mark.parametrize("handler,method,extra",[
    (ws.websocket_correct_session_location,"async_correct_session_location",{"location_type":"public"}),
    (ws.websocket_correct_session_charging_type,"async_correct_session_charging_type",{"charging_type":"dc"}),
    (ws.websocket_set_public_session_cost,"async_set_public_session_cost",{"cost_eur":2.5}),
    (ws.websocket_set_public_session_receipt_energy,"async_set_public_session_receipt_energy",{"energy_kwh":3.5}),
])
@pytest.mark.asyncio
async def test_mutations_require_read_and_control_on_correct_profile(handler,method,extra):
    hass,p1,p2=setup_profiles()
    message={"id":2,"entry_id":"p1","session_id":"fixture",**extra}
    with patch.object(ws.er,"async_get",return_value=registry()):
        for read,control,active in [(set(),set(),True),({"sensor.p1_history"},set(),True),
                                    ({"sensor.p2_history"},{"sensor.p2_history"},True),
                                    ({"sensor.p1_history"},{"sensor.p1_history"},False)]:
            denied=connection(read,control,active)
            await handler.__wrapped__(hass,denied,message)
            assert denied.send_error.call_args.args[1]=="unauthorized"
            denied.send_result.assert_not_called()
        getattr(p1,method).assert_not_awaited()
        getattr(p2,method).assert_not_awaited()
        authorized=connection({"sensor.p1_history"},{"sensor.p1_history"})
        await handler.__wrapped__(hass,authorized,message)
        authorized.send_result.assert_called_once_with(2,{"success":True})
        getattr(p1,method).assert_awaited_once()
        getattr(p2,method).assert_not_awaited()


def test_explicit_cost_clear_and_input_validation():
    assert ws._optional_cost(None) is None
    assert ws._optional_cost("2.50")==2.5
    for value in (True,False,-1,float("nan"),float("inf"),"bad",{}):
        with pytest.raises(ws.vol.Invalid):
            ws._optional_cost(value)


@pytest.mark.asyncio
async def test_diagnostics_contains_no_session_records_entity_ids_or_personal_data():
    entry=SimpleNamespace(entry_id="private-entry",data={"vehicle_name":"PRIVATE-CAR","soc_entity":"sensor.private_soc",
        "api_token":"SECRET-TOKEN","energy_entity":"sensor.private_energy"},options={})
    state=SimpleNamespace(state="78",attributes={"friendly_name":"PRIVATE-NAME"})
    data={"status":"idle","diagnostic":"private-address","source_diagnostics":{"sensor.private_energy":"PRIVATE"},
          "history":[{"status":"completed","session_id":"PRIVATE-SESSION","started_at":"2027-01-01T10:00:00Z",
                      "energy_kwh":123.456,"cost":45.67,"soc_start":22,"soc_end":90,"location_type":"domestic",
                      "charging_type":"ac","soc_start_quality":"confirmed","soc_end_quality":"confirmed","energy_meter_complete":True}]}
    hass=SimpleNamespace(data={DOMAIN:{"private-entry":SimpleNamespace(data=data)}},states=SimpleNamespace(get=lambda id:state))
    result=await async_get_config_entry_diagnostics(hass,entry)
    serialized=json.dumps(result)
    for private in ("PRIVATE","SECRET","sensor.private","private-entry","private-address","2027-01-01","123.456","45.67"):
        assert private not in serialized
    assert result["history_quality"]["sessions"]==1
    assert result["history_quality"]["categories"]=={"domestic_ac":1}
    assert result["configuration"]["source_roles"]["soc_entity"]=="available"


def test_frontend_module_shared_between_profiles_and_safe_for_headless():
    manager=set()
    module_url=_versioned_card_url("0.2.52")
    hass=SimpleNamespace(data={DOMAIN:{FRONTEND_MODULE_URL_KEY:module_url},DATA_EXTRA_MODULE_URL:manager})
    _register_card_for_profile(hass,"p1")
    _register_card_for_profile(hass,"p2")
    _register_card_for_profile(hass,"p1")
    assert manager=={module_url}
    _unregister_card_for_profile(hass,"p1")
    assert manager=={module_url}
    _unregister_card_for_profile(hass,"p2")
    assert manager==set()
    _unregister_card_for_profile(hass,"p2")
    headless=SimpleNamespace(data={DOMAIN:{}})
    _register_card_for_profile(headless,"p1")
    _unregister_card_for_profile(headless,"p1")
    assert headless.data[DOMAIN]=={}
