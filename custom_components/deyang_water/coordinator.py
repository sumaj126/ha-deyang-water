"""DataUpdateCoordinator for Deyang Water."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import DeyangWaterApi, DeyangWaterAuthError, DeyangWaterError
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_HOURS, DOMAIN
from .wegist import WegistApi, WegistAuthError, WegistError

_LOGGER = logging.getLogger(__name__)


class DeyangWaterCoordinator(DataUpdateCoordinator[list[dict[str, Any]]]):
    """Fetch water account data periodically."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: DeyangWaterApi | WegistApi,
        entry: ConfigEntry,
    ) -> None:
        hours = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_HOURS)
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(hours=max(1, int(hours))),
        )
        self.api = api
        self.entry = entry
        # 首次刷新（配置完成 / 手动重新加载 / HA 重启）遇到 token 过期才弹
        # 重新认证；定时刷新则静默跳过并保留旧数据，避免每几小时弹一次告警。
        self._strict_auth = True

    async def async_config_entry_first_refresh(self) -> None:
        """首次刷新用严格模式：token 过期时触发重新认证弹窗。"""
        self._strict_auth = True
        try:
            await super().async_config_entry_first_refresh()
        finally:
            self._strict_auth = False

    async def _async_update_data(self) -> list[dict[str, Any]]:
        try:
            return await self.api.async_fetch_all()
        except (DeyangWaterAuthError, WegistAuthError) as exc:
            if self._strict_auth:
                raise ConfigEntryAuthFailed(str(exc)) from exc
            _LOGGER.debug("token 已过期，跳过本次定时刷新并保留上次数据: %s", exc)
            return self.data if self.data is not None else []
        except (DeyangWaterError, WegistError) as exc:
            raise UpdateFailed(str(exc)) from exc
