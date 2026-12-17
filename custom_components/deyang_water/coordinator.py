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

    async def _async_update_data(self) -> list[dict[str, Any]]:
        try:
            return await self.api.async_fetch_all()
        except (DeyangWaterAuthError, WegistAuthError) as exc:
            raise ConfigEntryAuthFailed(str(exc)) from exc
        except (DeyangWaterError, WegistError) as exc:
            raise UpdateFailed(str(exc)) from exc
