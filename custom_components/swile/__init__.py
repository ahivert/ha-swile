"""Swile meal voucher balance (unofficial)."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SwileClient, Tokens
from .const import CONF_ACCESS_TOKEN, CONF_EXPIRES_AT, CONF_REFRESH_TOKEN
from .coordinator import SwileConfigEntry, SwileCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: SwileConfigEntry) -> bool:
    """Set up one Swile account."""

    async def save_tokens(tokens: Tokens) -> None:
        # Swile rotates the refresh token: keep the newest one in the entry.
        hass.config_entries.async_update_entry(
            entry,
            data={
                **entry.data,
                CONF_ACCESS_TOKEN: tokens.access_token,
                CONF_REFRESH_TOKEN: tokens.refresh_token,
                CONF_EXPIRES_AT: tokens.expires_at,
            },
        )

    client = SwileClient(
        async_get_clientsession(hass),
        tokens=Tokens(
            access_token=entry.data[CONF_ACCESS_TOKEN],
            refresh_token=entry.data[CONF_REFRESH_TOKEN],
            expires_at=entry.data[CONF_EXPIRES_AT],
        ),
        on_tokens=save_tokens,
    )
    coordinator = SwileCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SwileConfigEntry) -> bool:
    """Unload a Swile account."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
