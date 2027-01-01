"""Automatic browser-cache busting and non-destructive Lovelace migration."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.components.lovelace.const import LOVELACE_DATA
from custom_components.ev_charge_tracker import (
    CARD_URL,
    DOMAIN,
    FRONTEND_MODULE_URL_KEY,
    _async_sync_lovelace_resources,
    _is_bundled_card_resource,
    _register_card_for_profile,
    _unregister_card_for_profile,
    _versioned_card_url,
)


@pytest.mark.parametrize("version", ["0.2.52", "0.2.53", "1.0.0-beta.2"])
def test_cache_key_is_release_specific_versioned_path(version):
    url = _versioned_card_url(version)
    assert url == f"/ev_charge_tracker/releases/v{version}/ev-charge-tracker-card.js"
    assert _is_bundled_card_resource(url)
    assert "?" not in url
    assert _versioned_card_url("0.2.51") != _versioned_card_url("0.2.52")


def _storage_fixture(items, mode="storage", *, frontend=True):
    stored = {item["id"]: dict(item) for item in items}

    def update_item(item_id, updates):
        stored[item_id].update(updates)
        return stored[item_id].copy()

    resources = SimpleNamespace(
        async_get_info=AsyncMock(return_value={"resources": len(items)}),
        async_items=Mock(side_effect=lambda: [item.copy() for item in stored.values()]),
        async_update_item=AsyncMock(side_effect=update_item),
        async_create_item=AsyncMock(),
        async_delete_item=AsyncMock(),
    )
    data = {DOMAIN: {}, LOVELACE_DATA: SimpleNamespace(
        resource_mode=mode, resources=resources,
    )}
    if frontend:
        data[DATA_EXTRA_MODULE_URL] = set()
    return SimpleNamespace(data=data), resources, stored


def item(id, url, type="module"):
    return {"id": id, "type": type, "url": url}


@pytest.mark.asyncio
async def test_migrates_existing_resource_observed_in_ha_and_advances_on_every_release():
    old = [
        item("legacy", CARD_URL + "?v=0.2.48"),
        item("unversioned", CARD_URL),
        item("prior_release", _versioned_card_url("0.2.50")),
        item("other", "/aemet_alertas/aemet-alertas-card.js?v=1.0.6"),
        item("unrelated_same_filename", "/local/ev_charge_tracker/ev-charge-tracker-card.js?v=1"),
        item("external", "https://example.com" + CARD_URL + "?v=9"),
        item("relative_other", "/external/ev_charge_tracker/ev-charge-tracker-card.js"),
        item("css", CARD_URL, "css"),
    ]
    hass, resources, stored = _storage_fixture(old)
    module_url = _versioned_card_url("0.2.52")
    await _async_sync_lovelace_resources(hass, module_url)
    resources.async_get_info.assert_awaited_once()
    assert [call.args[0] for call in resources.async_update_item.await_args_list] == [
        "legacy", "unversioned", "prior_release"
    ]
    assert [stored[k]["url"] for k in ("legacy", "unversioned", "prior_release")] == [module_url] * 3
    assert [stored[x["id"]] for x in old[3:]] == old[3:]
    assert set(stored) == {x["id"] for x in old}
    assert [stored[x["id"]]["type"] for x in old] == [x["type"] for x in old]
    # No extra persistent row and no destructive cleanup.
    resources.async_create_item.assert_not_called()
    resources.async_delete_item.assert_not_called()
    await _async_sync_lovelace_resources(hass, module_url)
    assert resources.async_update_item.await_count == 3
    # Next release updates the same IDs automatically, including prior versioned paths.
    next_url = _versioned_card_url("0.2.53")
    await _async_sync_lovelace_resources(hass, next_url)
    assert resources.async_update_item.await_count == 6
    assert [stored[k]["url"] for k in ("legacy", "unversioned", "prior_release")] == [next_url] * 3
    assert [stored[x["id"]] for x in old[3:]] == old[3:]
    # Automatic registration resolves to the same module as the stored resource.
    hass.data[DOMAIN][FRONTEND_MODULE_URL_KEY] = next_url
    _register_card_for_profile(hass, "one")
    _register_card_for_profile(hass, "two")
    assert hass.data[DATA_EXTRA_MODULE_URL] == {next_url}
    _unregister_card_for_profile(hass, "one")
    assert hass.data[DATA_EXTRA_MODULE_URL] == {next_url}
    _unregister_card_for_profile(hass, "two")
    assert hass.data[DATA_EXTRA_MODULE_URL] == set()


@pytest.mark.asyncio
async def test_fresh_install_does_not_create_persistent_duplicate():
    hass, resources, stored = _storage_fixture([item("other", "/local/other.js")])
    module_url = _versioned_card_url("0.2.52")
    await _async_sync_lovelace_resources(hass, module_url)
    resources.async_update_item.assert_not_called()
    resources.async_create_item.assert_not_called()
    assert stored == {"other": item("other", "/local/other.js")}


@pytest.mark.asyncio
async def test_yaml_mode_remains_read_only_and_headless_skips_migration(caplog):
    original = item("yaml", CARD_URL + "?v=0.2.48")
    hass, resources, stored = _storage_fixture([original], "yaml")
    await _async_sync_lovelace_resources(hass, _versioned_card_url("0.2.52"))
    resources.async_get_info.assert_not_called()
    resources.async_update_item.assert_not_called()
    assert stored["yaml"] == original
    assert "obsolete manual" in caplog.text
    hass, resources, stored = _storage_fixture([original], frontend=False)
    await _async_sync_lovelace_resources(hass, _versioned_card_url("0.2.52"))
    resources.async_get_info.assert_not_called()
    resources.async_update_item.assert_not_called()
    assert stored["yaml"] == original


@pytest.mark.asyncio
async def test_storage_errors_do_not_block_profiles_and_other_resources(caplog):
    hass, resources, stored = _storage_fixture([item("legacy", CARD_URL)])
    resources.async_get_info.side_effect = RuntimeError("unavailable")
    await _async_sync_lovelace_resources(hass, _versioned_card_url("0.2.52"))
    assert "Could not synchronize ChargeTrack Lovelace resources" in caplog.text
    resources.async_update_item.assert_not_called()
    hass, resources, stored = _storage_fixture([item("legacy", CARD_URL)])
    resources.async_update_item.side_effect = RuntimeError("unavailable")
    await _async_sync_lovelace_resources(hass, _versioned_card_url("0.2.52"))
    assert "Could not update an existing ChargeTrack Lovelace resource" in caplog.text
    assert stored["legacy"]["url"] == CARD_URL
    # An error in UI-managed storage must not stop automatic frontend registration.
    module_url = _versioned_card_url("0.2.52")
    hass.data[DOMAIN][FRONTEND_MODULE_URL_KEY] = module_url
    _register_card_for_profile(hass, "profile")
    assert hass.data[DATA_EXTRA_MODULE_URL] == {module_url}


@pytest.mark.parametrize("url", [
    "https://evil.example/ev_charge_tracker/ev-charge-tracker-card.js",
    "//evil.example/ev_charge_tracker/ev-charge-tracker-card.js",
    "/ev_charge_tracker/other.js",
    "/ev_charge_tracker/ev-charge-tracker-card.js.map",
    "/ev_charge_tracker/ev-charge-tracker-card.js#custom",
    "/ev_charge_tracker/releases/v0.2.52/other.js",
    "/ev_charge_tracker/releases/v../ev-charge-tracker-card.js",
    "not-an-url", None, 42,
])
def test_resource_matching_does_not_touch_other_or_external_urls(url):
    assert not _is_bundled_card_resource(url)


@pytest.mark.asyncio
async def test_real_ha_storage_persists_resource_id_and_updates_after_restart(tmp_path):
    """Use Core's actual storage collection, not a simulated updater."""
    from homeassistant.components.lovelace.dashboard import LovelaceStorage
    from homeassistant.components.lovelace.resources import ResourceStorageCollection
    from homeassistant.core import HomeAssistant

    def boot_collection():
        hass = HomeAssistant(str(tmp_path))
        hass.data[DATA_EXTRA_MODULE_URL] = set()
        resources = ResourceStorageCollection(hass, LovelaceStorage(hass, None))
        hass.data[LOVELACE_DATA] = SimpleNamespace(resource_mode="storage", resources=resources)
        return hass, resources

    hass, resources = boot_collection()
    try:
        # Seed the exact legacy resource from the reported dashboard.
        legacy = await resources.async_create_item({"url": CARD_URL + "?v=0.2.48", "res_type": "module"})
        unrelated = await resources.async_create_item({"url": "/local/another-card.js?v=3", "res_type": "module"})
        await _async_sync_lovelace_resources(hass, _versioned_card_url("0.2.52"))
        entries = {entry["id"]: entry for entry in resources.async_items()}
        assert len(entries) == 2
        assert entries[legacy["id"]]["url"] == _versioned_card_url("0.2.52")
        assert entries[legacy["id"]]["type"] == "module"
        assert entries[unrelated["id"]] == unrelated
    finally:
        # Core's final-write event flushes normal collection changes.
        await hass.async_stop(force=True)

    hass, resources = boot_collection()
    try:
        await resources.async_get_info()
        entries = {entry["id"]: entry for entry in resources.async_items()}
        assert entries[legacy["id"]]["url"] == _versioned_card_url("0.2.52")
        await _async_sync_lovelace_resources(hass, _versioned_card_url("0.2.53"))
        entries = {entry["id"]: entry for entry in resources.async_items()}
        assert len(entries) == 2
        assert entries[legacy["id"]]["url"] == _versioned_card_url("0.2.53")
        assert entries[unrelated["id"]] == unrelated
    finally:
        await hass.async_stop(force=True)
