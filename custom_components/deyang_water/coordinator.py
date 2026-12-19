"""DataUpdateCoordinator for Deyang Water."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CoreState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import DeyangWaterApi, DeyangWaterAuthError, DeyangWaterError
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_HOURS, DOMAIN
from .wegist import WegistApi, WegistAuthError, WegistError

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}_last_data"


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
        self._store: Store[list[dict[str, Any]]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        # True = token 过期时抛 ConfigEntryAuthFailed 弹重新认证。
        # 只有「用户手动重新加载」(HA 已 running) 才为 True；
        # HA 启动/重启 (CoreState.starting) 时为 False，静默读缓存不弹告警。
        self._strict_auth = False

    async def _async_load_cache(self) -> list[dict[str, Any]] | None:
        """Load last successful data from disk, if any."""
        try:
            return await self._store.async_load()
        except (OSError, ValueError) as err:
            _LOGGER.debug("读取水表缓存失败: %s", err)
            return None

    async def async_config_entry_first_refresh(self) -> None:
        """首次刷新：HA 启动阶段不弹认证，手动重载才弹。

        - HA 启动/重启：hass.state 为 starting。此时 token 多半已过期
          （约 3 小时有效期），若抛 ConfigEntryAuthFailed，HA 会一直挂一个
          「需要重新认证」修复告警。改为静默用磁盘缓存，不打扰用户。
        - 用户在 HA 运行中点「重新加载」：hass.state 为 running，token 过期
          时才严格抛错，弹出输入框让用户粘新 token。
        """
        self._strict_auth = self.hass.state == CoreState.running
        if not self._strict_auth:
            cached = await self._async_load_cache()
            if cached:
                self.async_set_updated_data(cached)
                return
        try:
            await super().async_config_entry_first_refresh()
        finally:
            self._strict_auth = False

    async def _async_update_data(self) -> list[dict[str, Any]]:
        try:
            data = await self.api.async_fetch_all()
            # 成功后缓存，供 HA 重启 / token 过期时显示旧数据。
            try:
                await self._store.async_save(data)
            except (OSError, TypeError, ValueError) as err:
                _LOGGER.debug("缓存水表数据失败: %s", err)
            return data
        except (DeyangWaterAuthError, WegistAuthError) as exc:
            if self._strict_auth:
                raise ConfigEntryAuthFailed(str(exc)) from exc
            # 定时刷新 / HA 启动：静默跳过，保留上次数据。
            _LOGGER.debug("token 已过期，静默跳过刷新并保留上次数据: %s", exc)
            if self.data is not None:
                return self.data
            cached = await self._async_load_cache()
            return cached if cached is not None else []
        except (DeyangWaterError, WegistError) as exc:
            raise UpdateFailed(str(exc)) from exc
