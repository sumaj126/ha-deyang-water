"""The Deyang Water integration."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DeyangWaterApi
from .const import (
    CONF_SOURCE,
    CONF_TOKEN,
    DOMAIN,
    PLATFORMS,
    SOURCE_WECHAT,
    WEGIST_CAID,
    device_key,
)
from .coordinator import DeyangWaterCoordinator
from .wegist import WegistApi

_LOGGER = logging.getLogger(__name__)


def _valid_identifiers(items: list[dict[str, Any]]) -> set[tuple[str, str]]:
    """Device identifiers produced by the current data set."""
    valid: set[tuple[str, str]] = set()
    for item in items:
        account = item.get("account") or {}
        customer_code = str(account.get("CustomerCode") or "").strip()
        if not customer_code:
            continue
        meter_code = str(item.get("meter_code") or "").strip()
        valid.add((DOMAIN, device_key(customer_code, meter_code)))
    return valid


def _async_cleanup_stale_devices(
    hass: HomeAssistant, entry: ConfigEntry, items: list[dict[str, Any]] | None
) -> None:
    """Remove devices (and entities) this entry no longer produces.

    Earlier versions identified a device by the account number alone, so
    upgrading leaves behind devices that Home Assistant would otherwise only
    offer to disable. Anything not present in the current data set is dropped
    together with its entities.
    """
    if not items:
        # Never wipe devices on an empty or failed fetch.
        return

    valid = _valid_identifiers(items)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)

    for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        if device.identifiers & valid:
            continue
        if not any(identifier[0] == DOMAIN for identifier in device.identifiers):
            continue

        for entity in er.async_entries_for_device(
            ent_reg, device.id, include_disabled_entities=True
        ):
            ent_reg.async_remove(entity.entity_id)
        _LOGGER.debug("清理残留设备: %s (%s)", device.name, device.id)
        dev_reg.async_remove_device(device.id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Deyang Water from a config entry."""
    session = async_get_clientsession(hass)
    if entry.data.get(CONF_SOURCE) == SOURCE_WECHAT:
        api: DeyangWaterApi | WegistApi = WegistApi(
            session,
            token=entry.data.get(CONF_TOKEN, ""),
            caid=entry.data.get("caid", WEGIST_CAID),
        )
    else:
        api = DeyangWaterApi(session, token=entry.data.get(CONF_TOKEN))

    coordinator = DeyangWaterCoordinator(hass, api, entry)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    _async_cleanup_stale_devices(hass, entry, coordinator.data)
    entry.async_on_unload(
        coordinator.async_add_listener(
            lambda: _async_cleanup_stale_devices(hass, entry, coordinator.data)
        )
    )

    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry after options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device_id: str
) -> bool:
    """Allow removing a device from the UI.

    Devices are derived from the online hall data, so there is nothing to
    clean up on the server side; returning True lets Home Assistant delete
    the device and its entities instead of only offering to disable it.
    """
    return True
