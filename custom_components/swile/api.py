"""Swile client.

Talks to Swile's private web API. Home Assistant is not imported here so the
client can be tested (and later reused) on its own. Secrets (password, SMS
code, tokens) are never logged and never put in exception messages.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

AUTH_URL = "https://directory.swile.co/oauth/token"
WALLETS_URL = "https://employee-bff-api.swile.co/api/wallets/get-wallets"
# Public constant shipped in Swile's web app bundle (verified on a real login).
CLIENT_ID = "533bf5c8dbd05ef18fd01e2bbbab3d7f69e3511dd08402862b5de63b9a238923"

_MISSING_CODE = "missing_authentication_code"
# Refresh this long before the access token expires.
REFRESH_MARGIN = 60.0


class SwileError(Exception):
    """Base class for client errors."""


class SwileAuthError(SwileError):
    """Credentials, SMS code or refresh token rejected."""


class SwileConnectionError(SwileError):
    """Network failure, server error or an unexpected response."""


class SwileNoWalletError(SwileError):
    """The account has no active meal voucher wallet."""


@dataclass(frozen=True, slots=True)
class Wallet:
    """The meal voucher wallet, amounts in euros."""

    balance: float
    daily_available: float


def user_id_from_token(access_token: str) -> str:
    """Stable Swile user id: the `sub` claim of the access token (a JWT).

    The token is only read, not verified: Swile validates it on every call.
    """
    try:
        payload = access_token.split(".")[1]
        claims = json.loads(
            base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        )
        return str(claims["sub"])
    except (IndexError, KeyError, TypeError, ValueError) as err:
        raise SwileConnectionError("unexpected access token format") from err


@dataclass(frozen=True, slots=True)
class Tokens:
    """OAuth tokens. `expires_at` is a unix timestamp for the access token."""

    access_token: str
    refresh_token: str
    expires_at: float

    @classmethod
    def from_response(cls, data: dict[str, Any], now: float) -> Tokens:
        try:
            return cls(
                access_token=data["access_token"],
                refresh_token=data["refresh_token"],
                expires_at=now + float(data["expires_in"]),
            )
        except (KeyError, TypeError, ValueError) as err:
            raise SwileConnectionError("unexpected token response") from err


class SwileClient:
    """Async client for the Swile web API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        *,
        tokens: Tokens | None = None,
        on_tokens: Callable[[Tokens], Awaitable[None]] | None = None,
        client_id: str = CLIENT_ID,
        now: Callable[[], float] = time.time,
    ) -> None:
        """Create a client.

        `on_tokens` is awaited with every new set of tokens, before the new
        access token is handed to anyone: refresh tokens are rotated, so a
        token that was not saved is a token lost.
        """
        self._session = session
        self._tokens = tokens
        self._on_tokens = on_tokens
        self._client_id = client_id
        self._now = now
        self._attempt_id = str(uuid.uuid4())
        self._lock = asyncio.Lock()

    @property
    def tokens(self) -> Tokens | None:
        return self._tokens

    async def access_token(self, *, rejected: str | None = None) -> str:
        """Return a valid access token, refreshing it if needed.

        Pass the token Swile answered 401 to as `rejected`: it is refreshed
        unless another caller already replaced it. One refresh at a time.
        """
        async with self._lock:
            tokens = self._tokens
            if tokens is None:
                raise SwileAuthError("not logged in")
            if (
                tokens.expires_at - REFRESH_MARGIN <= self._now()
                or tokens.access_token == rejected
            ):
                tokens = await self._refresh(tokens)
            return tokens.access_token

    async def get_meal_voucher(self) -> Wallet:
        """The first activated, non-archived meal voucher wallet."""
        data = await self._get(WALLETS_URL)
        try:
            for wallet in data["wallets"]:
                if (
                    wallet["type"] == "meal_voucher"
                    and wallet.get("isActivated")
                    and not wallet.get("archivedAt")
                ):
                    return Wallet(
                        balance=float(wallet["balance"]["value"]),
                        daily_available=float(wallet["dailyAvailableBalance"]["value"]),
                    )
        except (KeyError, TypeError, ValueError) as err:
            raise SwileConnectionError("unexpected wallets response") from err
        raise SwileNoWalletError("no active meal voucher wallet")

    async def _get(self, url: str) -> dict[str, Any]:
        """GET with the bearer token; on a 401 refresh once and retry once."""
        token = await self.access_token()
        status, data = await self._get_once(url, token)
        if status == 401:
            token = await self.access_token(rejected=token)
            status, data = await self._get_once(url, token)
        if status == 200:
            return data
        raise _error_for(status)

    async def _get_once(self, url: str, token: str) -> tuple[int, dict[str, Any]]:
        headers = {
            "Authorization": f"Bearer {token}",
            "x-api-version": "0",
            "x-lunchr-platform": "web",
        }
        try:
            async with self._session.get(url, headers=headers) as resp:
                return await _read(resp)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SwileConnectionError("cannot reach Swile") from err

    async def _refresh(self, tokens: Tokens) -> Tokens:
        status, data = await self._post_token(
            {"grant_type": "refresh_token", "refresh_token": tokens.refresh_token}
        )
        if status != 200:
            raise _error_for(status)
        new_tokens = Tokens.from_response(data, self._now())
        self._tokens = new_tokens
        if self._on_tokens is not None:
            await self._on_tokens(new_tokens)
        return new_tokens

    async def start_login(self, email: str, password: str) -> None:
        """Steps 1 and 2: check the credentials, then trigger the SMS."""
        base = {"grant_type": "password", "username": email, "password": password}
        await self._expect_code_required(base)
        await self._expect_code_required({**base, "secondary_factor": "sms"})

    async def finish_login(self, email: str, password: str, code: str) -> Tokens:
        """Step 3: exchange the SMS code for tokens."""
        status, data = await self._post_token(
            {
                "grant_type": "password",
                "username": email,
                "password": password,
                "secondary_factor": "sms",
                "authentication_code": code,
            }
        )
        if status == 200:
            return Tokens.from_response(data, self._now())
        raise _error_for(status)

    async def _expect_code_required(self, payload: dict[str, str]) -> None:
        status, data = await self._post_token(payload)
        if status == 400 and data.get("error") == _MISSING_CODE:
            return
        if status == 200:
            raise SwileConnectionError("unexpected login response (no SMS step)")
        raise _error_for(status)

    async def _post_token(self, payload: dict[str, str]) -> tuple[int, dict[str, Any]]:
        headers = {
            "x-swile-platform": "web",
            "x-swile-signin-attempt-id": self._attempt_id,
        }
        try:
            async with self._session.post(
                AUTH_URL,
                json={"client_id": self._client_id, **payload},
                headers=headers,
            ) as resp:
                return await _read(resp)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SwileConnectionError("cannot reach Swile") from err


async def _read(resp: aiohttp.ClientResponse) -> tuple[int, dict[str, Any]]:
    """Status and body, logging only the path, status and OAuth error code."""
    body = await _json_body(resp)
    _LOGGER.debug(
        "%s %s -> %s %s", resp.method, resp.url.path, resp.status, body.get("error", "")
    )
    return resp.status, body


async def _json_body(resp: aiohttp.ClientResponse) -> dict[str, Any]:
    """Body as a dict; empty when it is missing or not a JSON object."""
    try:
        data = await resp.json(content_type=None)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _error_for(status: int) -> SwileError:
    if status in (400, 401, 403):
        return SwileAuthError("Swile rejected the credentials or code")
    return SwileConnectionError(f"Swile answered HTTP {status}")
