"""Polls Swile for the meal voucher wallet."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SwileAuthError, SwileClient, SwileError, Wallet
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(minutes=15)

type SwileConfigEntry = ConfigEntry[SwileCoordinator]


class SwileCoordinator(DataUpdateCoordinator[Wallet]):
    """One per config entry (one Swile account)."""

    config_entry: SwileConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: SwileConfigEntry, client: SwileClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> Wallet:
        try:
            return await self.client.get_meal_voucher()
        except SwileAuthError as err:
            # Swile revoked the session: ask the user to sign in again.
            raise ConfigEntryAuthFailed("Swile rejected the stored session") from err
        except SwileError as err:
            # Outage, or the wallet disappeared: entities go unavailable and
            # the next poll tries again. No reauth.
            raise UpdateFailed(str(err)) from err
