"""The Deyang Water integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DeyangWaterApi
from .const import (
    CONF_SOURCE,
    CONF_TOKEN,
    DOMAIN,
    PLATFORMS,
    SOURCE_WECHAT,
    WEGIST_CAID,
)
from .coordinator import DeyangWaterCoordinator
from .wegist import WegistApi

_LOGGER = logging.getLogger(__name__)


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
