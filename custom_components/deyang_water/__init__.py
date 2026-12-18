"""The Deyang Water integration."""

from __future__ import annotations

import json
import logging
from typing import Any

from aiohttp import web
from homeassistant.components import webhook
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
    WEBHOOK_ID,
    WEGIST_CAID,
    device_key,
)
from .coordinator import DeyangWaterCoordinator
from .wegist import WegistApi, WegistError

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Register the webhook used to push a fresh WeChat hall token."""
    webhook.async_register(
        hass, DOMAIN, "Push WeChat token", WEBHOOK_ID, _async_handle_token_webhook
    )
    return True


async def _async_handle_token_webhook(
    hass: HomeAssistant, webhook_id: str, request: web.Request
) -> web.Response:
    """Validate a pushed token and store it on the WeChat config entry.

    The webhook id itself is the shared secret (standard HA webhook model).
    A token is only accepted after a live call to the WeChat hall succeeds,
    so a stray or forged request cannot poison the stored credential.
    """
    token = ""
    if request.method == "POST":
        try:
            payload = await request.json()
            if isinstance(payload, dict):
                token = str(payload.get(CONF_TOKEN) or "").strip()
        except (ValueError, json.JSONDecodeError):
            token = ""
        if not token:
            token = (await request.text()).strip()
    if not token:
        token = str(request.query.get(CONF_TOKEN) or "").strip()
    token = token.strip().strip('"').strip("'")

    if not token:
        return web.Response(status=400, text="missing token")

    entry = next(
        (
            item
            for item in hass.config_entries.async_entries(DOMAIN)
            if item.data.get(CONF_SOURCE) == SOURCE_WECHAT
        ),
        None,
    )
    if entry is None:
        return web.Response(status=404, text="no WeChat hall entry configured")

    api = WegistApi(
        async_get_clientsession(hass),
        token=token,
        caid=entry.data.get("caid", WEGIST_CAID),
    )
    try:
        accounts = await api.async_get_accounts()
    except WegistError as exc:
        _LOGGER.warning("推送的微信网厅 token 校验失败: %s", exc)
        return web.Response(status=401, text=f"invalid token: {exc}")

    data = dict(entry.data)
    data[CONF_TOKEN] = token
    hass.config_entries.async_update_entry(entry, data=data)
    # The entry's update listener reloads it with the new token.
    _LOGGER.info("微信网厅 token 已通过 webhook 更新，户号数=%d", len(accounts))
    return web.json_response({"ok": True, "accounts": len(accounts)})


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
