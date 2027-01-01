"""Authenticated WebSocket API for the Lovelace card."""

from __future__ import annotations

from homeassistant.components import websocket_api
from homeassistant.helpers import entity_registry as er
import voluptuous as vol

from .const import DOMAIN

PROFILE_COMMAND = "ev_charge_tracker/profiles"
CORRECT_SESSION_LOCATION_COMMAND = "ev_charge_tracker/correct_session_location"
CORRECT_SESSION_CHARGING_TYPE_COMMAND = "ev_charge_tracker/correct_session_charging_type"
SET_PUBLIC_SESSION_COST_COMMAND = "ev_charge_tracker/set_public_session_cost"
SET_PUBLIC_SESSION_RECEIPT_ENERGY_COMMAND = "ev_charge_tracker/set_public_session_receipt_energy"
SENSOR_KEYS = (
    "status",
    "energy",
    "cost",
    "soc_start",
    "soc_end",
    "soc_increase",
    "soc_rate",
    "range_rate",
    "vampire_drain",
    "categorized_energy_efficiency",
    "categorized_input_energy",
    "duration",
    "history",
    "range_estimated",
    "range_cltc_estimated",
    "battery_health_soh",
    "battery_health_capacity",
    "battery_health_degradation",
    "battery_health_samples",
    "battery_health_confidence",
)


@websocket_api.websocket_command({vol.Required("type"): PROFILE_COMMAND})
@websocket_api.async_response
async def websocket_get_profiles(hass, connection, msg):
    """Return configured profiles and their generated tracker sensor entities."""
    registry = er.async_get(hass)
    data = hass.data.get(DOMAIN, {}).get("_profile_registry", {})
    profiles = []
    for entry_id, profile in data.get("profiles", {}).items():
        entities = {
            key: registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_{key}")
            for key in SENSOR_KEYS
        }
        # Registry entries can survive a removed optional source even when
        # its derived sensor is no longer registered by the entity platform.
        if not profile.get("range_entity"):
            entities["range_rate"] = None
        if not (profile.get("soc_entity") and profile.get("range_entity")):
            entities["range_estimated"] = None
        if not (profile.get("soc_entity") and profile.get("range_cltc_entity")):
            entities["range_cltc_estimated"] = None
        entities["profile_entry_id"] = entry_id
        entities["manual_finalize"] = registry.async_get_entity_id(
            "button", DOMAIN, f"{entry_id}_manual_finalize"
        )
        # Expose the source telemetry selected in the profile as read-only card
        # entities. These are existing HA entities, not new tracker sensors.
        entities["current_soc"] = profile.get("soc_entity")
        entities["soc_target"] = profile.get("soc_target_entity")
        entities["soc_target_manual"] = profile.get("soc_target")
        entities["range"] = profile.get("range_entity")
        entities["range_cltc"] = profile.get("range_cltc_entity")
        entities["consumption_total_energy"] = profile.get("consumption_total_energy")
        entities["consumption_total_mileage"] = profile.get("odometer_entity")
        entities["consumption_six_week_average"] = profile.get("consumption_six_week_average")
        entities["odometer"] = profile.get("odometer_entity")
        entities["plugged"] = profile.get("plugged_entity")
        entities["parked"] = profile.get("parked_entity")
        entities["charging"] = profile.get("charging_entity")
        entities["charging_confirm"] = profile.get("charging_confirm_entity")
        entities["energy_source"] = profile.get("energy_entity")
        entities["dc_energy"] = profile.get("dc_energy_entity")
        entities["price"] = profile.get("price_entity")
        entities["power"] = profile.get("power_entity")
        profiles.append(
            {
                "entry_id": entry_id,
                "vehicle_name": profile.get("vehicle_name") or "Vehículo",
                "charger_name": profile.get("charger_name") or "Cargador",
                "battery_reference_capacity_kwh": profile.get("battery_reference_capacity_kwh", 0),
                "battery_charging_efficiency": profile.get("battery_charging_efficiency", 0.90),
                "consumption_energy_basis": profile.get("consumption_energy_basis", "unspecified"),
                "vehicle_visual": profile.get("vehicle_visual") or {},
                "entities": entities,
            }
        )
    connection.send_result(msg["id"], {"profiles": profiles})


@websocket_api.websocket_command({
    vol.Required("type"): CORRECT_SESSION_LOCATION_COMMAND,
    vol.Required("entry_id"): str,
    vol.Required("session_id"): str,
    vol.Required("location_type"): vol.In(("domestic", "public")),
})
@websocket_api.async_response
async def websocket_correct_session_location(hass, connection, msg):
    """Correct a consolidated session's domestic/public classification."""
    coordinator = hass.data.get(DOMAIN, {}).get(msg["entry_id"])
    if coordinator is None:
        connection.send_error(msg["id"], "profile_not_found", "ChargeTrack profile not found")
        return
    try:
        updated = await coordinator.async_correct_session_location(
            msg["session_id"], msg["location_type"]
        )
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_location", str(err))
        return
    if not updated:
        connection.send_error(msg["id"], "session_not_found", "Consolidated session not found")
        return
    connection.send_result(msg["id"], {"success": True})



@websocket_api.websocket_command({
    vol.Required("type"): CORRECT_SESSION_CHARGING_TYPE_COMMAND,
    vol.Required("entry_id"): str,
    vol.Required("session_id"): str,
    vol.Required("charging_type"): vol.In(("ac", "dc", "unknown")),
})
@websocket_api.async_response
async def websocket_correct_session_charging_type(hass, connection, msg):
    """Correct AC/DC independently of the completed session's location."""
    coordinator = hass.data.get(DOMAIN, {}).get(msg["entry_id"])
    if coordinator is None:
        connection.send_error(msg["id"], "profile_not_found", "ChargeTrack profile not found")
        return
    try:
        updated = await coordinator.async_correct_session_charging_type(
            msg["session_id"], msg["charging_type"]
        )
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_charging_type", str(err))
        return
    if not updated:
        connection.send_error(msg["id"], "session_not_found", "Consolidated domestic or public session not found")
        return
    connection.send_result(msg["id"], {"success": True})


@websocket_api.websocket_command({
    vol.Required("type"): SET_PUBLIC_SESSION_COST_COMMAND,
    vol.Required("entry_id"): str,
    vol.Required("session_id"): str,
    vol.Optional("cost_eur", default=None): vol.Any(None, vol.Coerce(float)),
})
@websocket_api.async_response
async def websocket_set_public_session_cost(hass, connection, msg):
    """Set or clear the manually entered cost of a completed public session."""
    coordinator = hass.data.get(DOMAIN, {}).get(msg["entry_id"])
    if coordinator is None:
        connection.send_error(msg["id"], "profile_not_found", "ChargeTrack profile not found")
        return
    try:
        updated = await coordinator.async_set_public_session_cost(
            msg["session_id"], msg.get("cost_eur")
        )
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_cost", str(err))
        return
    if not updated:
        connection.send_error(msg["id"], "session_not_found", "Completed public session not found")
        return
    connection.send_result(msg["id"], {"success": True})


@websocket_api.websocket_command({
    vol.Required("type"): SET_PUBLIC_SESSION_RECEIPT_ENERGY_COMMAND,
    vol.Required("entry_id"): str,
    vol.Required("session_id"): str,
    vol.Required("energy_kwh"): vol.Any(None, float, int),
})
@websocket_api.async_response
async def websocket_set_public_session_receipt_energy(hass, connection, msg):
    """Set or clear independent charger energy from the receipt after completion."""
    coordinator = hass.data.get(DOMAIN, {}).get(msg["entry_id"])
    if coordinator is None:
        connection.send_error(msg["id"], "profile_not_found", "ChargeTrack profile not found")
        return
    try:
        updated = await coordinator.async_set_public_session_receipt_energy(
            msg["session_id"], msg["energy_kwh"]
        )
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_energy", str(err))
        return
    if not updated:
        connection.send_error(msg["id"], "session_not_found", "Completed public session not found")
        return
    connection.send_result(msg["id"], {"success": True})


def async_register(hass) -> None:
    """Register the card's profile discovery command."""
    websocket_api.async_register_command(hass, websocket_get_profiles)
    websocket_api.async_register_command(hass, websocket_correct_session_location)
    websocket_api.async_register_command(hass, websocket_correct_session_charging_type)
    websocket_api.async_register_command(hass, websocket_set_public_session_cost)
    websocket_api.async_register_command(hass, websocket_set_public_session_receipt_energy)
