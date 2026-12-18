"""Shared test fixtures."""

import base64
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict[str, Any]:
    """Load a synthetic JSON response from tests/fixtures."""
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text())
    return data


def fake_jwt(claims: dict[str, str]) -> str:
    """An unsigned JWT-shaped token carrying `claims` (tests only)."""

    def part(data: dict[str, str]) -> str:
        raw = json.dumps(data).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return f"{part({'alg': 'none'})}.{part(claims)}.signature"


def script_responses(
    mocker: AiohttpClientMocker,
    method: str,
    url: str,
    *responses: tuple[int, dict[str, Any] | None] | Exception,
) -> None:
    """Answer successive calls to `url` with the given responses, in order.

    Each response is `(status, json_body)` or an exception to raise. The mocker
    itself always returns the first registered match, hence this helper.
    """
    queue = [
        AiohttpClientMockResponse(method, URL(url), exc=r)
        if isinstance(r, Exception)
        else AiohttpClientMockResponse(method, URL(url), status=r[0], json=r[1])
        for r in responses
    ]

    async def side_effect(
        _method: str, _url: URL, _data: Any
    ) -> AiohttpClientMockResponse:
        return queue.pop(0)

    mocker.request(method, url, side_effect=side_effect)


@pytest.fixture
def mock_setup_entry() -> Iterator[AsyncMock]:
    """Stop config flow tests from setting the entry up (T6 adds the setup)."""
    with patch("custom_components.swile.async_setup_entry", return_value=True) as mock:
        yield mock


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let the test Home Assistant load custom_components/swile."""
