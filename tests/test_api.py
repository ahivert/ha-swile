"""Tests for the Swile client."""

import asyncio

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.swile.api import (
    AUTH_URL,
    WALLETS_URL,
    SwileAuthError,
    SwileClient,
    SwileConnectionError,
    SwileNoWalletError,
    Tokens,
    Wallet,
    user_id_from_token,
)

from .conftest import fake_jwt, load_fixture, script_responses

EMAIL = "user@example.com"
PASSWORD = "not-a-real-password"  # noqa: S105
CODE = "123456"
NOW = 1_700_000_000.0

MISSING_CODE = (400, load_fixture("missing_authentication_code.json"))
INVALID_GRANT = (400, load_fixture("invalid_grant.json"))
TOKEN_OK = (200, load_fixture("token_ok.json"))
TOKEN_ROTATED = (200, load_fixture("token_rotated.json"))

FRESH = Tokens("access-1", "refresh-1", expires_at=NOW + 1800)
EXPIRING = Tokens("access-1", "refresh-1", expires_at=NOW + 30)  # inside the margin


@pytest.fixture
async def client(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> SwileClient:
    """Build the client after `aioclient_mock` has patched the HA session."""
    return SwileClient(async_get_clientsession(hass), now=lambda: NOW)


def test_tokens_from_response() -> None:
    tokens = Tokens.from_response(load_fixture("token_ok.json"), now=NOW)
    assert tokens.access_token == "fake-access-token"  # noqa: S105
    assert tokens.refresh_token == "fake-refresh-token"  # noqa: S105
    assert tokens.expires_at == NOW + 1800


async def test_start_login_asks_for_sms(
    client: SwileClient, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, MISSING_CODE, MISSING_CODE)

    await client.start_login(EMAIL, PASSWORD)

    step1, step2 = (call[2] for call in aioclient_mock.mock_calls)
    assert step1["grant_type"] == "password"
    assert step1["username"] == EMAIL
    assert "secondary_factor" not in step1
    assert step2["secondary_factor"] == "sms"
    assert "authentication_code" not in step2


async def test_login_sends_platform_headers_with_one_attempt_id(
    client: SwileClient, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock, "post", AUTH_URL, MISSING_CODE, MISSING_CODE, TOKEN_OK
    )

    await client.start_login(EMAIL, PASSWORD)
    await client.finish_login(EMAIL, PASSWORD, CODE)

    headers = [call[3] for call in aioclient_mock.mock_calls]
    assert len(headers) == 3
    assert all(h["x-swile-platform"] == "web" for h in headers)
    assert len({h["x-swile-signin-attempt-id"] for h in headers}) == 1


async def test_finish_login_returns_tokens(
    client: SwileClient, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, TOKEN_OK)

    tokens = await client.finish_login(EMAIL, PASSWORD, CODE)

    assert tokens.refresh_token == "fake-refresh-token"  # noqa: S105
    assert tokens.expires_at == NOW + 1800
    body = aioclient_mock.mock_calls[0][2]
    assert body["authentication_code"] == CODE
    assert body["secondary_factor"] == "sms"


async def test_start_login_bad_credentials(
    client: SwileClient, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, INVALID_GRANT)

    with pytest.raises(SwileAuthError):
        await client.start_login(EMAIL, PASSWORD)


async def test_finish_login_bad_code(
    client: SwileClient, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, INVALID_GRANT)

    with pytest.raises(SwileAuthError):
        await client.finish_login(EMAIL, PASSWORD, "000000")


async def test_start_login_unexpected_success_is_an_error(
    client: SwileClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """A 200 without any SMS step is not something we support: fail loudly."""
    script_responses(aioclient_mock, "post", AUTH_URL, TOKEN_OK)

    with pytest.raises(SwileConnectionError):
        await client.start_login(EMAIL, PASSWORD)


async def test_server_error_is_a_connection_error(
    client: SwileClient, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, (503, None))

    with pytest.raises(SwileConnectionError):
        await client.start_login(EMAIL, PASSWORD)


async def test_network_error_is_a_connection_error(
    client: SwileClient, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock, "post", AUTH_URL, aiohttp.ClientConnectionError("boom")
    )

    with pytest.raises(SwileConnectionError):
        await client.start_login(EMAIL, PASSWORD)


async def test_errors_do_not_leak_secrets(
    client: SwileClient, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, INVALID_GRANT)

    with pytest.raises(SwileAuthError) as exc:
        await client.finish_login(EMAIL, PASSWORD, CODE)

    assert PASSWORD not in str(exc.value)
    assert CODE not in str(exc.value)


class Persisted:
    """Records the tokens handed to the `on_tokens` callback."""

    def __init__(self) -> None:
        self.saved: list[Tokens] = []

    async def __call__(self, tokens: Tokens) -> None:
        self.saved.append(tokens)


def client_with(
    hass: HomeAssistant, tokens: Tokens | None, persisted: Persisted | None = None
) -> SwileClient:
    return SwileClient(
        async_get_clientsession(hass),
        tokens=tokens,
        on_tokens=persisted,
        now=lambda: NOW,
    )


async def test_valid_token_is_returned_without_refresh(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    client = client_with(hass, FRESH)

    assert await client.access_token() == "access-1"
    assert aioclient_mock.call_count == 0


async def test_token_near_expiry_is_refreshed_and_persisted(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, TOKEN_ROTATED)
    persisted = Persisted()
    client = client_with(hass, EXPIRING, persisted)

    assert await client.access_token() == "fake-access-token-2"

    body = aioclient_mock.mock_calls[0][2]
    assert body["grant_type"] == "refresh_token"
    assert body["refresh_token"] == "refresh-1"
    assert persisted.saved == [client.tokens]
    assert client.tokens == Tokens(
        "fake-access-token-2", "fake-refresh-token-2", NOW + 1800
    )


async def test_rotated_refresh_token_is_used_next_time(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, TOKEN_ROTATED, TOKEN_OK)
    client = client_with(hass, EXPIRING)

    await client.access_token()
    await client.access_token(rejected="fake-access-token-2")

    assert aioclient_mock.mock_calls[1][2]["refresh_token"] == "fake-refresh-token-2"


async def test_new_token_is_not_handed_out_if_persisting_fails(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, TOKEN_ROTATED)

    async def failing_save(_tokens: Tokens) -> None:
        raise OSError("disk full")

    client = SwileClient(
        async_get_clientsession(hass),
        tokens=EXPIRING,
        on_tokens=failing_save,
        now=lambda: NOW,
    )

    with pytest.raises(OSError, match="disk full"):
        await client.access_token()


async def test_concurrent_callers_trigger_one_refresh(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, TOKEN_ROTATED)
    client = client_with(hass, EXPIRING)

    results = await asyncio.gather(*(client.access_token() for _ in range(5)))

    assert results == ["fake-access-token-2"] * 5
    assert aioclient_mock.call_count == 1


async def test_rejected_access_token_forces_a_refresh(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, TOKEN_ROTATED)
    client = client_with(hass, FRESH)

    assert await client.access_token(rejected="access-1") == "fake-access-token-2"


async def test_rejected_token_already_replaced_does_not_refresh_again(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    client = client_with(hass, FRESH)

    assert await client.access_token(rejected="some-older-token") == "access-1"
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize("status", [400, 401])
async def test_refresh_rejected_is_an_auth_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status: int
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, (status, None))
    persisted = Persisted()
    client = client_with(hass, EXPIRING, persisted)

    with pytest.raises(SwileAuthError):
        await client.access_token()

    assert persisted.saved == []


@pytest.mark.parametrize(
    "response", [(503, None), aiohttp.ClientConnectionError("boom")]
)
async def test_refresh_outage_is_a_connection_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    response: tuple[int, None] | Exception,
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, response)
    client = client_with(hass, EXPIRING)

    with pytest.raises(SwileConnectionError):
        await client.access_token()


async def test_without_tokens_the_client_needs_a_login(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    client = client_with(hass, None)

    with pytest.raises(SwileAuthError):
        await client.access_token()


async def test_malformed_token_response_is_a_connection_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "post", AUTH_URL, (200, {"unexpected": "shape"}))
    client = client_with(hass, EXPIRING)

    with pytest.raises(SwileConnectionError):
        await client.access_token()


def test_user_id_comes_from_the_token_subject() -> None:
    token = fake_jwt({"sub": "11111111-2222-3333-4444-555555555555"})
    assert user_id_from_token(token) == "11111111-2222-3333-4444-555555555555"


@pytest.mark.parametrize(
    "token", ["not-a-jwt", "a.b.c", fake_jwt({"email": "no-sub@example.com"})]
)
def test_user_id_from_a_bad_token_is_an_error(token: str) -> None:
    with pytest.raises(SwileConnectionError):
        user_id_from_token(token)


async def test_get_meal_voucher_picks_the_active_wallet(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock, "get", WALLETS_URL, (200, load_fixture("wallets.json"))
    )
    client = client_with(hass, FRESH)

    wallet = await client.get_meal_voucher()

    assert wallet == Wallet(balance=115, daily_available=0)
    headers = aioclient_mock.mock_calls[0][3]
    assert headers["Authorization"] == "Bearer access-1"
    assert "x-api-key" not in headers  # Swile does not require it
    assert headers["x-api-version"] == "0"
    assert headers["x-lunchr-platform"] == "web"


async def test_no_usable_meal_voucher_wallet(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock,
        "get",
        WALLETS_URL,
        (200, load_fixture("wallets_no_meal_voucher.json")),
    )
    client = client_with(hass, FRESH)

    with pytest.raises(SwileNoWalletError):
        await client.get_meal_voucher()


async def test_unauthorized_refreshes_once_then_retries(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(
        aioclient_mock,
        "get",
        WALLETS_URL,
        (401, None),
        (200, load_fixture("wallets.json")),
    )
    script_responses(aioclient_mock, "post", AUTH_URL, TOKEN_ROTATED)
    client = client_with(hass, FRESH)

    wallet = await client.get_meal_voucher()

    assert wallet.balance == 115
    gets = [c for c in aioclient_mock.mock_calls if c[0].lower() == "get"]
    assert gets[0][3]["Authorization"] == "Bearer access-1"
    assert gets[1][3]["Authorization"] == "Bearer fake-access-token-2"
    assert aioclient_mock.call_count == 3


async def test_unauthorized_twice_is_an_auth_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "get", WALLETS_URL, (401, None), (401, None))
    script_responses(aioclient_mock, "post", AUTH_URL, TOKEN_ROTATED)
    client = client_with(hass, FRESH)

    with pytest.raises(SwileAuthError):
        await client.get_meal_voucher()

    assert aioclient_mock.call_count == 3  # no endless retry


@pytest.mark.parametrize(
    "response", [(500, None), aiohttp.ClientConnectionError("boom")]
)
async def test_wallets_outage_is_a_connection_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    response: tuple[int, None] | Exception,
) -> None:
    script_responses(aioclient_mock, "get", WALLETS_URL, response)
    client = client_with(hass, FRESH)

    with pytest.raises(SwileConnectionError):
        await client.get_meal_voucher()


async def test_malformed_wallets_response_is_a_connection_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    script_responses(aioclient_mock, "get", WALLETS_URL, (200, {"unexpected": 1}))
    client = client_with(hass, FRESH)

    with pytest.raises(SwileConnectionError):
        await client.get_meal_voucher()
