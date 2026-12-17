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
    CONF_SOURCE,
    CONF_TOKEN,
    DEFAULT_SCAN_INTERVAL_HOURS,
    DOMAIN,
    SOURCE_PC,
    SOURCE_WECHAT,
    WEGIST_CAID,
)
from .wegist import WegistApi, WegistError

_LOGGER = logging.getLogger(__name__)

STEP_PC = vol.Schema({vol.Required(CONF_PHONE): str})
STEP_CODE = vol.Schema({vol.Required("code"): str})
STEP_WECHAT = vol.Schema({vol.Required(CONF_TOKEN): str})


def _mask_phone(phone: str) -> str:
    """Mask the middle digits so the entry title does not expose the number."""
    if len(phone) == 11:
        return f"{phone[:3]}****{phone[-4:]}"
    return phone


class DeyangWaterConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Deyang Water."""

    VERSION = 1

    def __init__(self) -> None:
        self._phone: str = ""
        self._code_sent = False
        self._reauth_entry: ConfigEntry | None = None

    # --- PC hall (SMS login) ---------------------------------------------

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

    # --- WeChat hall (manual token) --------------------------------------

    async def _async_check_token(self, token: str) -> tuple[int | None, str | None]:
        """Validate a captured token; return (account count, error)."""
        api = WegistApi(
            async_get_clientsession(self.hass), token=token, caid=WEGIST_CAID
        )
        try:
            accounts = await api.async_get_accounts()
        except WegistError as exc:
            return None, str(exc)
        return len(accounts), None

    # --- Steps ------------------------------------------------------------

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Let the user pick which online hall to read from."""
        return self.async_show_menu(step_id="user", menu_options=["pc", "wechat"])

    async def async_step_pc(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            phone = str(user_input[CONF_PHONE]).strip()
            if not phone.isdigit() or len(phone) != 11:
                return self.async_show_form(
                    step_id="pc", data_schema=STEP_PC, errors={CONF_PHONE: "invalid_phone"}
                )
            self._phone = phone
            await self.async_set_unique_id(f"{SOURCE_PC}_{phone}")
            self._abort_if_unique_id_configured()
            error = await self._async_send_code()
            if error:
                return self.async_show_form(
                    step_id="pc", data_schema=STEP_PC, errors={"base": "cannot_send_code"}
                )
            return await self.async_step_code()

        return self.async_show_form(step_id="pc", data_schema=STEP_PC)

    async def async_step_code(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            token, error = await self._async_login(str(user_input["code"]).strip())
            if token and not error:
                return self.async_create_entry(
                    title=f"德阳自来水 {_mask_phone(self._phone)}",
                    data={
                        CONF_SOURCE: SOURCE_PC,
                        CONF_PHONE: self._phone,
                        CONF_TOKEN: token,
                    },
                )
            errors["code"] = "invalid_code"

        return self.async_show_form(step_id="code", data_schema=STEP_CODE, errors=errors)

    async def async_step_wechat(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            token = str(user_input[CONF_TOKEN]).strip()
            count, error = await self._async_check_token(token)
            if error is None and count is not None:
                await self.async_set_unique_id(f"{SOURCE_WECHAT}_{WEGIST_CAID}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"德阳自来水 微信网厅（{count} 个户号）",
                    data={
                        CONF_SOURCE: SOURCE_WECHAT,
                        CONF_TOKEN: token,
                        "caid": WEGIST_CAID,
                    },
                )
            _LOGGER.warning("微信网厅 token 校验失败: %s", error)
            errors["base"] = "invalid_token"

        return self.async_show_form(
            step_id="wechat", data_schema=STEP_WECHAT, errors=errors
        )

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
        """Re-authenticate. WeChat hall entries only need a fresh token."""
        entry = self._reauth_entry
        errors: dict[str, str] = {}

        if entry is not None and entry.data.get(CONF_SOURCE) == SOURCE_WECHAT:
            if user_input is not None:
                token = str(user_input[CONF_TOKEN]).strip()
                _, error = await self._async_check_token(token)
                if error is None:
                    data = dict(entry.data)
                    data[CONF_TOKEN] = token
                    self.hass.config_entries.async_update_entry(entry, data=data)
                    await self.hass.config_entries.async_reload(entry.entry_id)
                    return self.async_abort(reason="reauth_successful")
                errors["base"] = "invalid_token"

            return self.async_show_form(
                step_id="reauth_confirm",
                data_schema=STEP_WECHAT,
                errors=errors,
                description_placeholders={"source": "微信网厅"},
            )

        if not self._code_sent:
            error = await self._async_send_code()
            if error:
                errors["base"] = "cannot_send_code"

        if user_input is not None:
            token, error = await self._async_login(str(user_input["code"]).strip())
            if token and entry is not None and not error:
                data = dict(entry.data)
                data[CONF_TOKEN] = token
                self.hass.config_entries.async_update_entry(entry, data=data)
                await self.hass.config_entries.async_reload(entry.entry_id)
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
