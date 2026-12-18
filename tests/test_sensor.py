"""Tests for setup, unload, polling, token persistence and the sensors."""

import time
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CURRENCY_EURO
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.swile.api import AUTH_URL, WALLETS_URL
from custom_components.swile.const import (
    CONF_ACCESS_TOKEN,
    CONF_EXPIRES_AT,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)
from custom_components.swile.coordinator import UPDATE_INTERVAL

from .conftest import load_fixture, script_responses

USER_ID = "11111111-2222-3333-4444-555555555555"
WALLETS = (200, load_fixture("wallets.json"))
TOKEN_ROTATED = (200, load_fixture("token_rotated.json"))


def make_entry(expires_in: float = 3600) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="user@example.com",
        unique_id=USER_ID,
        data={
            CONF_ACCESS_TOKEN: "access-1",
            CONF_REFRESH_TOKEN: "refresh-1",
            CONF_EXPIRES_AT: time.time() + expires_in,
        },
    )


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def entity_id(hass: HomeAssistant, key: str) -> str:
    found = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{USER_ID}_{key}")
    assert found is not None
    return found


async def test_setup_creates_the_two_sensors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS)
    entry = make_entry()

    await setup(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    total = hass.states.get(entity_id(hass, "total"))
    today = hass.states.get(entity_id(hass, "today"))
    assert total is not None
    assert today is not None
    assert float(total.state) == 115
    assert float(today.state) == 0
    for state in (total, today):
        assert state.attributes["unit_of_measurement"] == CURRENCY_EURO
        assert state.attributes["device_class"] == "monetary"
    assert total.attributes["state_class"] == "total"
    assert "state_class" not in today.attributes


async def test_one_device_per_account(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS)

    entry = make_entry()
    await setup(hass, entry)

    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, USER_ID), entry.entry_id
    )
    assert device is not None
    assert device.manufacturer == "Swile"
    assert device.name == "Swile user@example.com"
    entries = er.async_entries_for_device(er.async_get(hass), device.id)
    assert len(entries) == 2


async def test_polls_every_hour(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    assert timedelta(hours=1) == UPDATE_INTERVAL
    after_spend = {
        "wallets": [
            {
                "type": "meal_voucher",
                "balance": {"value": 100},
                "dailyAvailableBalance": {"value": 10},
                "isActivated": True,
                "archivedAt": None,
            }
        ]
    }
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS, (200, after_spend))
    await setup(hass, make_entry())

    async_fire_time_changed(hass, dt_util.utcnow() + UPDATE_INTERVAL)
    await hass.async_block_till_done()

    assert float(hass.states.get(entity_id(hass, "total")).state) == 100
    assert float(hass.states.get(entity_id(hass, "today")).state) == 10


async def test_unload(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS)
    entry = make_entry()
    await setup(hass, entry)

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get(entity_id(hass, "total")).state == "unavailable"


async def test_rotated_tokens_are_saved_before_they_are_used(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The refresh token is single-use: the entry must hold the new one first."""
    entry = make_entry(expires_in=10)  # inside the refresh margin
    script_responses(aioclient_mock, "post", AUTH_URL, TOKEN_ROTATED)
    seen_by_wallets_call: dict[str, Any] = {}

    async def wallets(_method: str, _url: URL, _data: Any) -> AiohttpClientMockResponse:
        seen_by_wallets_call.update(entry.data)
        return AiohttpClientMockResponse("get", URL(WALLETS_URL), json=WALLETS[1])

    aioclient_mock.get(WALLETS_URL, side_effect=wallets)

    await setup(hass, entry)

    assert seen_by_wallets_call[CONF_REFRESH_TOKEN] == "fake-refresh-token-2"
    assert seen_by_wallets_call[CONF_ACCESS_TOKEN] == "fake-access-token-2"
    assert entry.data[CONF_REFRESH_TOKEN] == "fake-refresh-token-2"
    assert aioclient_mock.mock_calls[-1][3]["Authorization"] == (
        "Bearer fake-access-token-2"
    )


@pytest.mark.parametrize("key", ["total", "today"])
async def test_entities_are_named_from_translations(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, key: str
) -> None:
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS)
    await setup(hass, make_entry())

    state = hass.states.get(entity_id(hass, key))

    assert state is not None
    assert state.attributes["friendly_name"].endswith(key.capitalize())


# --- failures ---------------------------------------------------------------


async def poll(hass: HomeAssistant) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + UPDATE_INTERVAL)
    await hass.async_block_till_done()


async def test_outage_makes_entities_unavailable_then_they_recover(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS, (503, None), WALLETS)
    entry = make_entry()
    await setup(hass, entry)
    total = entity_id(hass, "total")

    await poll(hass)
    assert hass.states.get(total).state == "unavailable"
    assert entry.state is ConfigEntryState.LOADED
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)  # no reauth

    await poll(hass)
    assert float(hass.states.get(total).state) == 115


async def test_wallet_gone_makes_entities_unavailable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock,
        "get",
        WALLETS_URL,
        WALLETS,
        (200, load_fixture("wallets_no_meal_voucher.json")),
    )
    entry = make_entry()
    await setup(hass, entry)

    await poll(hass)

    assert hass.states.get(entity_id(hass, "total")).state == "unavailable"
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)


async def test_rejected_session_starts_reauth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A 401 whose refresh is also refused: Swile revoked the session."""
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS, (401, None))
    script_responses(aioclient_mock, "post", AUTH_URL, (400, None))
    entry = make_entry()
    await setup(hass, entry)

    await poll(hass)

    (flow,) = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flow["context"]["source"] == "reauth"
    assert flow["context"]["entry_id"] == entry.entry_id
    assert hass.states.get(entity_id(hass, "total")).state == "unavailable"


async def test_rejected_session_at_startup_starts_reauth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, (400, None))
    entry = make_entry(expires_in=0)  # forces a refresh, which Swile refuses

    await setup(hass, entry)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    (flow,) = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flow["context"]["source"] == "reauth"


async def test_entity_ids_are_scoped_with_swile(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS)
    await setup(hass, make_entry())

    assert entity_id(hass, "total") == "sensor.swile_user_example_com_total"
    assert entity_id(hass, "today") == "sensor.swile_user_example_com_today"


async def test_update_entity_action_refreshes_on_demand(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The README tells users to call `homeassistant.update_entity`."""
    after_spend = {
        "wallets": [
            {
                "type": "meal_voucher",
                "balance": {"value": 90},
                "dailyAvailableBalance": {"value": 5},
                "isActivated": True,
                "archivedAt": None,
            }
        ]
    }
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS, (200, after_spend))
    assert await async_setup_component(hass, "homeassistant", {})
    await setup(hass, make_entry())

    await hass.services.async_call(
        "homeassistant",
        "update_entity",
        {"entity_id": entity_id(hass, "total")},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert float(hass.states.get(entity_id(hass, "total")).state) == 90
    assert float(hass.states.get(entity_id(hass, "today")).state) == 5
