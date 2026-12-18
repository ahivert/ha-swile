"""Tests for the config flow."""

from unittest.mock import AsyncMock

import aiohttp
import pytest
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_USER
from homeassistant.const import CONF_CODE, CONF_EMAIL, CONF_NAME, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.swile.api import AUTH_URL, WALLETS_URL
from custom_components.swile.const import (
    CONF_ACCESS_TOKEN,
    CONF_EXPIRES_AT,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)

from .conftest import fake_jwt, load_fixture, script_responses

EMAIL = "user@example.com"
PASSWORD = "not-a-real-password"  # noqa: S105
CODE = "123456"
USER_ID = "11111111-2222-3333-4444-555555555555"

MISSING_CODE = (400, load_fixture("missing_authentication_code.json"))
INVALID_GRANT = (400, load_fixture("invalid_grant.json"))
TOKEN_OK = (
    200,
    {**load_fixture("token_ok.json"), "access_token": fake_jwt({"sub": USER_ID})},
)
WALLETS = (200, load_fixture("wallets.json"))
NO_WALLET = (200, load_fixture("wallets_no_meal_voucher.json"))

pytestmark = pytest.mark.usefixtures("mock_setup_entry")


async def start(hass: HomeAssistant):  # noqa: ANN201
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def submit_credentials(hass: HomeAssistant, flow_id: str):  # noqa: ANN201
    return await hass.config_entries.flow.async_configure(
        flow_id, {CONF_EMAIL: EMAIL, CONF_PASSWORD: PASSWORD}
    )


async def submit_code(hass: HomeAssistant, flow_id: str, code: str = CODE):  # noqa: ANN201
    return await hass.config_entries.flow.async_configure(flow_id, {CONF_CODE: code})


async def test_happy_path(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_setup_entry: AsyncMock,
) -> None:
    script_responses(
        aioclient_mock, "post", AUTH_URL, MISSING_CODE, MISSING_CODE, TOKEN_OK
    )
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS)

    result = await start(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await submit_credentials(hass, result["flow_id"])
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "code"

    result = await submit_code(hass, result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == EMAIL
    assert result["result"].unique_id == USER_ID
    mock_setup_entry.assert_called_once()


async def test_entry_stores_only_the_tokens(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock, "post", AUTH_URL, MISSING_CODE, MISSING_CODE, TOKEN_OK
    )
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS)

    result = await start(hass)
    result = await submit_credentials(hass, result["flow_id"])
    result = await submit_code(hass, result["flow_id"])

    data = result["data"]
    assert set(data) == {CONF_ACCESS_TOKEN, CONF_REFRESH_TOKEN, CONF_EXPIRES_AT}
    assert PASSWORD not in str(data)
    assert CODE not in str(data)


async def test_bad_credentials(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, INVALID_GRANT)

    result = await start(hass)
    result = await submit_credentials(hass, result["flow_id"])

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "invalid_auth"}


async def test_cannot_connect_on_credentials(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock, "post", AUTH_URL, aiohttp.ClientConnectionError("boom")
    )

    result = await start(hass)
    result = await submit_credentials(hass, result["flow_id"])

    assert result["errors"] == {"base": "cannot_connect"}


async def test_wrong_code_then_retry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock,
        "post",
        AUTH_URL,
        MISSING_CODE,
        MISSING_CODE,
        INVALID_GRANT,
        TOKEN_OK,
    )
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS)

    result = await start(hass)
    result = await submit_credentials(hass, result["flow_id"])
    result = await submit_code(hass, result["flow_id"], "000000")
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "code"
    assert result["errors"] == {"base": "invalid_code"}

    result = await submit_code(hass, result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_cannot_connect_on_code(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock,
        "post",
        AUTH_URL,
        MISSING_CODE,
        MISSING_CODE,
        aiohttp.ClientConnectionError("boom"),
    )

    result = await start(hass)
    result = await submit_credentials(hass, result["flow_id"])
    result = await submit_code(hass, result["flow_id"])

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_no_meal_voucher_wallet(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock, "post", AUTH_URL, MISSING_CODE, MISSING_CODE, TOKEN_OK
    )
    script_responses(aioclient_mock, "get", WALLETS_URL, NO_WALLET)

    result = await start(hass)
    result = await submit_credentials(hass, result["flow_id"])
    result = await submit_code(hass, result["flow_id"])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_meal_voucher_wallet"


@pytest.mark.parametrize(
    ("wallets_response", "reason"),
    [
        ((401, None), "invalid_auth"),
        ((500, None), "cannot_connect"),
    ],
)
async def test_wallets_failure_aborts(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    wallets_response: tuple[int, None],
    reason: str,
) -> None:
    # A 401 on get-wallets triggers a refresh and a retry, so allow for both.
    script_responses(
        aioclient_mock,
        "post",
        AUTH_URL,
        MISSING_CODE,
        MISSING_CODE,
        TOKEN_OK,
        TOKEN_OK,
    )
    script_responses(
        aioclient_mock, "get", WALLETS_URL, wallets_response, wallets_response
    )

    result = await start(hass)
    result = await submit_credentials(hass, result["flow_id"])
    result = await submit_code(hass, result["flow_id"])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


async def test_same_account_twice_is_rejected(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=USER_ID, data={}).add_to_hass(hass)
    script_responses(
        aioclient_mock, "post", AUTH_URL, MISSING_CODE, MISSING_CODE, TOKEN_OK
    )

    result = await start(hass)
    result = await submit_credentials(hass, result["flow_id"])
    result = await submit_code(hass, result["flow_id"])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_custom_name_becomes_the_title(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock, "post", AUTH_URL, MISSING_CODE, MISSING_CODE, TOKEN_OK
    )
    script_responses(aioclient_mock, "get", WALLETS_URL, WALLETS)

    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_EMAIL: EMAIL, CONF_PASSWORD: PASSWORD, CONF_NAME: "  Anthony  "},
    )
    result = await submit_code(hass, result["flow_id"])

    assert result["title"] == "Anthony"


# --- reauth -----------------------------------------------------------------


def old_entry(hass: HomeAssistant, unique_id: str = USER_ID) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Anthony",
        unique_id=unique_id,
        data={
            CONF_ACCESS_TOKEN: "old-access",
            CONF_REFRESH_TOKEN: "old-refresh",
            CONF_EXPIRES_AT: 0,
        },
    )
    entry.add_to_hass(hass)
    return entry


async def start_reauth(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    entry.async_start_reauth(hass)
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flow["context"]["source"] == SOURCE_REAUTH
    return flow["flow_id"]


async def test_reauth_replaces_the_tokens(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock, "post", AUTH_URL, MISSING_CODE, MISSING_CODE, TOKEN_OK
    )
    entry = old_entry(hass)
    flow_id = await start_reauth(hass, entry)

    result = await hass.config_entries.flow.async_configure(flow_id)
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"] == {"name": "Anthony"}

    result = await submit_credentials(hass, flow_id)
    assert result["step_id"] == "code"
    result = await submit_code(hass, flow_id)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_REFRESH_TOKEN] == "fake-refresh-token"
    assert entry.title == "Anthony"  # the name chosen by the user is kept


async def test_reauth_with_another_account_is_refused(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock, "post", AUTH_URL, MISSING_CODE, MISSING_CODE, TOKEN_OK
    )
    entry = old_entry(hass, unique_id="another-account")
    flow_id = await start_reauth(hass, entry)

    await submit_credentials(hass, flow_id)
    result = await submit_code(hass, flow_id)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unique_id_mismatch"
    assert entry.data[CONF_REFRESH_TOKEN] == "old-refresh"


async def test_reauth_wrong_credentials(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, INVALID_GRANT)
    flow_id = await start_reauth(hass, old_entry(hass))

    result = await submit_credentials(hass, flow_id)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "invalid_auth"}
