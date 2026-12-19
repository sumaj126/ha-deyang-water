"""DataUpdateCoordinator for Deyang Water."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CoreState, HomeAssistant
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

    async def _async_load_cache(self) -> list[dict[str, Any]] | None:
        """Load last successful data from disk, if any."""
        try:
            return await self._store.async_load()
        except (OSError, ValueError) as err:
            _LOGGER.debug("读取水表缓存失败: %s", err)
            return None

    async def _async_update_data(self) -> list[dict[str, Any]]:
        try:
            data = await self.api.async_fetch_all()
            # 成功后缓存，供 HA 重启后 token 过期时显示上次数据。
            try:
                await self._store.async_save(data)
            except (OSError, TypeError, ValueError) as err:
                _LOGGER.debug("缓存水表数据失败: %s", err)
            return data
        except (DeyangWaterAuthError, WegistAuthError) as exc:
            # token 约 3 小时过期。分三种情况，只有「手动重新加载」才弹认证框：
            #   1. 定时轮询（self.data 已有旧值）：静默保留，不打扰。
            #   2. HA 启动/重启（首次刷新，state 未 running）：静默用缓存。
            #   3. 手动重新加载（首次刷新，state=running）：弹框让用户粘 token。
            cached = self.data
            if cached is None:
                cached = await self._async_load_cache()
            if self.data is not None or self.hass.state != CoreState.running:
                _LOGGER.debug("token 过期，静默保留上次数据: %s", exc)
                return cached if cached is not None else []
            raise ConfigEntryAuthFailed(str(exc)) from exc
        except (DeyangWaterError, WegistError) as exc:
            raise UpdateFailed(str(exc)) from exc
