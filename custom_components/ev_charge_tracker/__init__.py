"""EV Charge Tracker integration."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, add_extra_js_url, remove_extra_js_url
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, PLATFORMS
from .coordinator import EVChargeCoordinator
from .profile_registry import build_profile_registry
from .websocket import async_register as async_register_websocket

EVChargeConfigEntry = ConfigEntry[EVChargeCoordinator]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
REGISTRY_DATA_KEY = "_profile_registry"
FRONTEND_PROFILES_KEY = "_frontend_profiles"
CARD_URL = "/ev_charge_tracker/ev-charge-tracker-card.js"
STATE_SCENES_URL = "/ev_charge_tracker/state-scenes"
PIXEL_ART_URL = "/ev_charge_tracker/pixel-art"


def _refresh_profile_registry(hass: HomeAssistant) -> None:
    """Refresh read-only vehicle, charger and profile indexes."""
    entries = hass.config_entries.async_entries(DOMAIN)
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][REGISTRY_DATA_KEY] = build_profile_registry(entries)


def _register_card_for_profile(hass: HomeAssistant, entry_id: str) -> None:
    """Load the module once on frontend-enabled HA; headless HA still works."""
    if DATA_EXTRA_MODULE_URL not in hass.data:
        return
    profiles = hass.data[DOMAIN].setdefault(FRONTEND_PROFILES_KEY, set())
    if not profiles:
        add_extra_js_url(hass, CARD_URL)
    profiles.add(entry_id)


def _unregister_card_for_profile(hass: HomeAssistant, entry_id: str) -> None:
    profiles = hass.data.get(DOMAIN, {}).get(FRONTEND_PROFILES_KEY)
    if not profiles or entry_id not in profiles:
        return
    profiles.discard(entry_id)
    if not profiles:
        if DATA_EXTRA_MODULE_URL in hass.data:
            remove_extra_js_url(hass, CARD_URL)
        hass.data[DOMAIN].pop(FRONTEND_PROFILES_KEY, None)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the integration and serve its bundled Lovelace card."""
    hass.data.setdefault(DOMAIN, {})
    _refresh_profile_registry(hass)
    async_register_websocket(hass)
    card_path = Path(__file__).parent / "frontend" / "ev-charge-tracker-card.js"
    state_scenes_path = Path(__file__).parent / "frontend" / "state-scenes"
    pixel_art_path = Path(__file__).parent / "frontend" / "pixel-art"
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(CARD_URL, str(card_path), cache_headers=False),
            StaticPathConfig(STATE_SCENES_URL, str(state_scenes_path), cache_headers=False),
            StaticPathConfig(PIXEL_ART_URL, str(pixel_art_path), cache_headers=False),
        ]
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EVChargeConfigEntry) -> bool:
    """Set up a configured vehicle/charger profile."""
    coordinator = EVChargeCoordinator(hass, entry)
    hass.data.setdefault(DOMAIN, {})
    platform_setup_started = False
    try:
        await coordinator.async_setup()
        await coordinator.async_config_entry_first_refresh()

        hass.data[DOMAIN][entry.entry_id] = coordinator
        _refresh_profile_registry(hass)

        platform_setup_started = True
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        # One stable module URL, shared across every configured profile. HA
        # deduplicates the extra URL; legacy manual Lovelace resource remains
        # valid, and the card guards duplicate registration.
        _register_card_for_profile(hass, entry.entry_id)
        entry.async_on_unload(entry.add_update_listener(async_reload_entry))
        return True
    except Exception:
        # Platform forwarding may have loaded some platforms before failing.
        # Best-effort unload them while preserving the original setup error.
        if platform_setup_started:
            try:
                await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
            except Exception:  # noqa: BLE001
                pass
        # async_setup() subscribes to source entities before the first refresh
        # and platform forwarding can still fail afterwards. Always release
        # those listeners and persist the restored session on failed setup.
        hass.data[DOMAIN].pop(entry.entry_id, None)
        _unregister_card_for_profile(hass, entry.entry_id)
        await coordinator.async_shutdown()
        _refresh_profile_registry(hass)
        raise


async def async_unload_entry(hass: HomeAssistant, entry: EVChargeConfigEntry) -> bool:
    """Unload a configured profile."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator = hass.data[DOMAIN].pop(entry.entry_id)
        _unregister_card_for_profile(hass, entry.entry_id)
        await coordinator.async_shutdown()
        _refresh_profile_registry(hass)
    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: EVChargeConfigEntry) -> None:
    """Reload the config entry."""
    await hass.config_entries.async_reload(entry.entry_id)
