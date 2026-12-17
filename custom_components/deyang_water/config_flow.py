"""Config flow for Deyang Water."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import voluptuous as vol

from .api import DeyangWaterApi, DeyangWaterError
from .const import (
    CONF_PHONE,
    CONF_SCAN_INTERVAL,
    CONF_TOKEN,
    DEFAULT_SCAN_INTERVAL_HOURS,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER = vol.Schema({vol.Required(CONF_PHONE): str})
STEP_CODE = vol.Schema({vol.Required("code"): str})


class DeyangWaterConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Deyang Water."""

    VERSION = 1

    def __init__(self) -> None:
        self._phone: str = ""
        self._code_sent = False
        self._reauth_entry: ConfigEntry | None = None

    async def _async_send_code(self) -> str | None:
        api = DeyangWaterApi(async_get_clientsession(self.hass))
        try:
            await api.async_send_sms(self._phone)
        except DeyangWaterError as exc:
            _LOGGER.warning("发送验证码失败: %s", exc)
            return str(exc)
        self._code_sent = True
        return None

    async def _async_login(self, code: str) -> tuple[str | None, str | None]:
        api = DeyangWaterApi(async_get_clientsession(self.hass))
        try:
            user_info = await api.async_login_by_phone(self._phone, code)
        except DeyangWaterError as exc:
            return None, str(exc)
        return user_info.get("Token"), None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        if user_input is not None:
            phone = str(user_input[CONF_PHONE]).strip()
            if not phone.isdigit() or len(phone) != 11:
                return self.async_show_form(
                    step_id="user", data_schema=STEP_USER, errors={CONF_PHONE: "invalid_phone"}
                )
            self._phone = phone
            await self.async_set_unique_id(phone)
            self._abort_if_unique_id_configured()
            error = await self._async_send_code()
            if error:
                return self.async_show_form(
                    step_id="user", data_schema=STEP_USER, errors={"base": "cannot_send_code"}
                )
            return await self.async_step_code()

        return self.async_show_form(step_id="user", data_schema=STEP_USER)

    async def async_step_code(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            token, error = await self._async_login(str(user_input["code"]).strip())
            if token and not error:
                return self.async_create_entry(
                    title=f"德阳自来水 {self._phone}",
                    data={CONF_PHONE: self._phone, CONF_TOKEN: token},
                )
            errors["code"] = "invalid_code"

        return self.async_show_form(step_id="code", data_schema=STEP_CODE, errors=errors)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> FlowResult:
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        self._phone = entry_data.get(CONF_PHONE, "")
        self._code_sent = False
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if not self._code_sent:
            error = await self._async_send_code()
            if error:
                errors["base"] = "cannot_send_code"

        if user_input is not None:
            token, error = await self._async_login(str(user_input["code"]).strip())
            if token and self._reauth_entry is not None and not error:
                data = dict(self._reauth_entry.data)
                data[CONF_TOKEN] = token
                self.hass.config_entries.async_update_entry(self._reauth_entry, data=data)
                await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
                return self.async_abort(reason="reauth_successful")
            errors["code"] = "invalid_code"

        return self.async_show_form(
            step_id="reauth_confirm", data_schema=STEP_CODE, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return DeyangWaterOptionsFlow(config_entry)


class DeyangWaterOptionsFlow(OptionsFlow):
    """Options flow for update interval."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self.config_entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_HOURS
        )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SCAN_INTERVAL, default=current): vol.All(
                        vol.Coerce(int), vol.Range(min=1, max=168)
                    )
                }
            ),
        )
