"""DataUpdateCoordinator for the SettleUp integration."""
from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SettleUpAPI, SettleUpAuthError, SettleUpGroup
from .const import (
    CONF_API_KEY,
    CONF_EMAIL,
    CONF_REFRESH_TOKEN,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    OPT_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type SettleUpConfigEntry = ConfigEntry[SettleUpCoordinator]

OPT_KNOWN_GROUPS = "known_groups"


class SettleUpCoordinator(DataUpdateCoordinator[list[SettleUpGroup]]):
    """Coordinator that fetches all groups."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialise with config entry credentials."""
        self.api = SettleUpAPI(
            api_key       = entry.data[CONF_API_KEY],
            session       = async_get_clientsession(hass),
            email         = entry.data.get(CONF_EMAIL, ""),
            password      = entry.data.get(CONF_PASSWORD, ""),
            sandbox       = entry.data.get("sandbox", False),
            refresh_token = entry.data.get(CONF_REFRESH_TOKEN),
        )
        super().__init__(
            hass,
            _LOGGER,
            name            = f"{DOMAIN} ({entry.unique_id})",
            update_method   = self._async_update_data,
            update_interval = timedelta(
                minutes=entry.options.get(OPT_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL // 60)
            ),
            config_entry    = entry,
        )

    async def _async_update_data(self) -> list[SettleUpGroup]:
        """Fetch the latest data from SettleUp."""
        try:
            raw_groups = await self.api.get_user_groups()
            groups: list[SettleUpGroup] = []
            for group_id, group_info in raw_groups.items():
                member_id = group_info.get("memberId", "")
                group = await SettleUpGroup.from_api(self.api, group_id, member_id)
                groups.append(group)
        except SettleUpAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except RuntimeError as err:
            raise UpdateFailed(str(err)) from err
        except Exception as err:
            raise UpdateFailed(f"Unexpected error communicating with SettleUp: {err}") from err

        self._persist_known_entities(groups)
        return groups

    def _persist_known_entities(self, groups: list[SettleUpGroup]) -> None:
        """Cache data for startup."""
        assert self.config_entry is not None
        known: dict[str, dict[str, Any]] = {
            g.group_id: {
                "name"     : g.name,
                "currency" : g.converted_to_currency,
                "members"  : {m.member_id: m.name for m in g.members},
            }
            for g in groups
        }
        if known != self.config_entry.options.get(OPT_KNOWN_GROUPS):
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                options={**self.config_entry.options, OPT_KNOWN_GROUPS: known},
            )
