"""EV Charge Tracker integration."""

from __future__ import annotations

import logging
from pathlib import Path
import re
from urllib.parse import urlsplit

from homeassistant.components.http import StaticPathConfig
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, add_extra_js_url, remove_extra_js_url
from homeassistant.components.lovelace.const import LOVELACE_DATA, MODE_STORAGE
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.loader import async_get_integration

from .const import DOMAIN, PLATFORMS
from .coordinator import EVChargeCoordinator
from .profile_registry import build_profile_registry
from .websocket import async_register as async_register_websocket

EVChargeConfigEntry = ConfigEntry[EVChargeCoordinator]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
REGISTRY_DATA_KEY = "_profile_registry"
FRONTEND_PROFILES_KEY = "_frontend_profiles"
FRONTEND_MODULE_URL_KEY = "_frontend_module_url"
_LOGGER = logging.getLogger(__name__)
CARD_URL = "/ev_charge_tracker/ev-charge-tracker-card.js"
_VERSIONED_CARD_PATH = re.compile(
    r"/ev_charge_tracker/releases/v[0-9]+\.[0-9]+\.[0-9]+(?:-(?:alpha|beta|rc)\.[0-9]+)?/ev-charge-tracker-card\.js"
)
STATE_SCENES_URL = "/ev_charge_tracker/state-scenes"
PIXEL_ART_URL = "/ev_charge_tracker/pixel-art"


def _refresh_profile_registry(hass: HomeAssistant) -> None:
    """Refresh read-only vehicle, charger and profile indexes."""
    entries = hass.config_entries.async_entries(DOMAIN)
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][REGISTRY_DATA_KEY] = build_profile_registry(entries)


def _versioned_card_url(version: str) -> str:
    """Version the path, not only the query, so reverse proxies cannot reuse it."""
    url = f"/ev_charge_tracker/releases/v{version}/ev-charge-tracker-card.js"
    if not _VERSIONED_CARD_PATH.fullmatch(url):
        raise ValueError(f"Invalid ChargeTrack release version: {version}")
    return url


def _is_bundled_card_resource(url: object) -> bool:
    """Match only the integration's own local module, never similar or external URLs."""
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (
        not parts.scheme
        and not parts.netloc
        and not parts.fragment
        and (parts.path == CARD_URL or _VERSIONED_CARD_PATH.fullmatch(parts.path) is not None)
    )


async def _async_sync_lovelace_resources(hass: HomeAssistant, module_url: str) -> None:
    """Upgrade existing UI-managed ChargeTrack resources, without adding or deleting rows.

    The automatic extra module and any legacy resources resolve to the *same*
    versioned URL. Home Assistant/browser module loading then deduplicates them.
    Other integrations, YAML resources, dashboards and charge data are untouched.
    A frontend/resource error must never prevent charging profiles from loading.
    """
    if DATA_EXTRA_MODULE_URL not in hass.data:
        return
    lovelace = hass.data.get(LOVELACE_DATA)
    if lovelace is None:
        return
    try:
        resources = lovelace.resources
        if lovelace.resource_mode != MODE_STORAGE:
            # YAML belongs to its owner. Do not edit it or create a database row.
            if any(
                item.get("type") == "module"
                and _is_bundled_card_resource(item.get("url"))
                and item.get("url") != module_url
                for item in resources.async_items()
            ):
                _LOGGER.warning(
                    "ChargeTrack is loaded automatically. Remove the obsolete manual "
                    "ChargeTrack module from Lovelace YAML resources to avoid a cached duplicate."
                )
            return

        # Public collection API in HA Core 2026.12.2 ensures storage is loaded.
        # Do not call internal _async_ensure_loaded or write .storage files.
        await resources.async_get_info()
        for item in list(resources.async_items()):
            if (
                item.get("type") != "module"
                or not _is_bundled_card_resource(item.get("url"))
                or item.get("url") == module_url
                or not isinstance(item.get("id"), str)
            ):
                continue
            try:
                await resources.async_update_item(item["id"], {"url": module_url})
            except Exception:
                _LOGGER.warning(
                    "Could not update an existing ChargeTrack Lovelace resource; "
                    "the automatic versioned module remains available.",
                    exc_info=True,
                )
    except Exception:
        _LOGGER.warning(
            "Could not synchronize ChargeTrack Lovelace resources; "
            "the automatic versioned module remains available.",
            exc_info=True,
        )


def _register_card_for_profile(hass: HomeAssistant, entry_id: str) -> None:
    """Load the module once on frontend-enabled HA; headless HA still works."""
    if DATA_EXTRA_MODULE_URL not in hass.data:
        return
    profiles = hass.data[DOMAIN].setdefault(FRONTEND_PROFILES_KEY, set())
    if not profiles:
        add_extra_js_url(hass, hass.data[DOMAIN][FRONTEND_MODULE_URL_KEY])
    profiles.add(entry_id)


def _unregister_card_for_profile(hass: HomeAssistant, entry_id: str) -> None:
    profiles = hass.data.get(DOMAIN, {}).get(FRONTEND_PROFILES_KEY)
    if not profiles or entry_id not in profiles:
        return
    profiles.discard(entry_id)
    if not profiles:
        if DATA_EXTRA_MODULE_URL in hass.data:
            remove_extra_js_url(hass, hass.data[DOMAIN][FRONTEND_MODULE_URL_KEY])
        hass.data[DOMAIN].pop(FRONTEND_PROFILES_KEY, None)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the integration and serve its bundled Lovelace card."""
    hass.data.setdefault(DOMAIN, {})
    _refresh_profile_registry(hass)
    async_register_websocket(hass)
    # The HA loader resolves the installed manifest, which CI verifies against
    # CARD_VERSION. No extra version counter needs to be maintained.
    integration = await async_get_integration(hass, DOMAIN)
    module_url = _versioned_card_url(str(integration.version))
    hass.data[DOMAIN][FRONTEND_MODULE_URL_KEY] = module_url
    card_path = Path(__file__).parent / "frontend" / "ev-charge-tracker-card.js"
    state_scenes_path = Path(__file__).parent / "frontend" / "state-scenes"
    pixel_art_path = Path(__file__).parent / "frontend" / "pixel-art"
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(CARD_URL, str(card_path), cache_headers=False),
            StaticPathConfig(module_url, str(card_path), cache_headers=False),
            StaticPathConfig(STATE_SCENES_URL, str(state_scenes_path), cache_headers=False),
            StaticPathConfig(PIXEL_ART_URL, str(pixel_art_path), cache_headers=False),
        ]
    )
    # Lovelace (when configured) is an after-dependency, so its collection is
    # available before profile registration. Do this once per integration setup.
    await _async_sync_lovelace_resources(hass, module_url)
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
        # One release-specific module shared by every configured profile. The
        # matching UI-managed resource has already been migrated automatically.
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
