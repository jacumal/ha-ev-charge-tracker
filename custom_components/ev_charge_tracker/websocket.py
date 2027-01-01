"""Authenticated WebSocket API for the Lovelace card."""

from __future__ import annotations

from homeassistant.components import websocket_api
from homeassistant.auth.permissions.const import POLICY_READ, POLICY_CONTROL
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


def _may_access(connection, entity_id: str | None, policy: str) -> bool:
    """Respect HA's entity permissions; deny absent, inactive or unknown users."""
    user = getattr(connection, "user", None)
    if user is None or not user.is_active or not entity_id:
        return False
    return bool(user.permissions.check_entity(entity_id, policy))


def _history_entity(registry, entry_id: str) -> str | None:
    return registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_history")


def _may_edit_history(connection, history_entity: str | None) -> bool:
    return (_may_access(connection, history_entity, POLICY_READ)
            and _may_access(connection, history_entity, POLICY_CONTROL))


def _authorized_coordinator(hass, connection, msg):
    """Authorize a mutation before looking up or revealing any session details."""
    entry_id = msg["entry_id"]
    registry = er.async_get(hass)
    if not _may_edit_history(connection, _history_entity(registry, entry_id)):
        connection.send_error(msg["id"], "unauthorized", "ChargeTrack history is read-only or unavailable to this user")
        return None
    coordinator = hass.data.get(DOMAIN, {}).get(entry_id)
    if coordinator is None or entry_id == "_profile_registry":
        connection.send_error(msg["id"], "profile_not_found", "ChargeTrack profile not found")
        return None
    return coordinator


def _optional_cost(value):
    """Require explicit null for clearing; reject booleans and non-finite amounts."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise vol.Invalid("cost_eur must be numeric, not boolean")
    try:
        converted = float(value)
    except (TypeError, ValueError, OverflowError):
        raise vol.Invalid("cost_eur must be numeric or null") from None
    if not 0 <= converted < float("inf"):
        raise vol.Invalid("cost_eur must be finite and non-negative")
    return converted


@websocket_api.websocket_command({vol.Required("type"): PROFILE_COMMAND})
@websocket_api.async_response
async def websocket_get_profiles(hass, connection, msg):
    """Return configured profiles and their generated tracker sensor entities."""
    registry = er.async_get(hass)
    data = hass.data.get(DOMAIN, {}).get("_profile_registry", {})
    profiles = []
    for entry_id, profile in data.get("profiles", {}).items():
        if entry_id not in hass.data.get(DOMAIN, {}):
            continue
        history_entity = _history_entity(registry, entry_id)
        if not _may_access(connection, history_entity, POLICY_READ):
            continue
        can_edit_history = _may_edit_history(connection, history_entity)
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
        # Do not expose entity IDs for sources that this Home Assistant user
        # cannot read. Scalar profile metadata is not an entity ID.
        for key, entity_id in tuple(entities.items()):
            if key in ("profile_entry_id", "soc_target_manual"):
                continue
            if entity_id is not None and not _may_access(connection, entity_id, POLICY_READ):
                entities[key] = None
        if not _may_access(connection, entities.get("manual_finalize"), POLICY_CONTROL):
            entities["manual_finalize"] = None
        profiles.append(
            {
                "entry_id": entry_id,
                "can_edit_history": can_edit_history,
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
    coordinator = _authorized_coordinator(hass, connection, msg)
    if coordinator is None:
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
    coordinator = _authorized_coordinator(hass, connection, msg)
    if coordinator is None:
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
    vol.Required("cost_eur"): _optional_cost,
})
@websocket_api.async_response
async def websocket_set_public_session_cost(hass, connection, msg):
    """Set or clear the manually entered cost of a completed public session."""
    coordinator = _authorized_coordinator(hass, connection, msg)
    if coordinator is None:
        return
    try:
        updated = await coordinator.async_set_public_session_cost(
            msg["session_id"], _optional_cost(msg["cost_eur"])
        )
    except (ValueError, vol.Invalid, KeyError) as err:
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
    coordinator = _authorized_coordinator(hass, connection, msg)
    if coordinator is None:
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
