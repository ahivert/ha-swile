"""Config flow: email + password, then the SMS code."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_CODE, CONF_EMAIL, CONF_NAME, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    SwileAuthError,
    SwileClient,
    SwileConnectionError,
    SwileNoWalletError,
    Tokens,
    user_id_from_token,
)
from .const import CONF_ACCESS_TOKEN, CONF_EXPIRES_AT, CONF_REFRESH_TOKEN, DOMAIN

CREDENTIALS = {
    probatio.Required(CONF_EMAIL): TextSelector(
        TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="email")
    ),
    probatio.Required(CONF_PASSWORD): TextSelector(
        TextSelectorConfig(type=TextSelectorType.PASSWORD)
    ),
}
# The name is only asked when adding an account; it defaults to the email.
USER_SCHEMA = probatio.Schema(
    {**CREDENTIALS, probatio.Optional(CONF_NAME): TextSelector()}
)
REAUTH_SCHEMA = probatio.Schema(CREDENTIALS)
CODE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_CODE): TextSelector(
            TextSelectorConfig(type=TextSelectorType.TEXT, autocomplete="one-time-code")
        )
    }
)


class SwileConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a Swile account. The password only lives in memory during the flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._client: SwileClient | None = None
        self._email = ""
        self._password = ""
        self._name = ""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_credentials("user", USER_SCHEMA, user_input)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Swile rejected our tokens: sign in again to replace them."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_credentials(
            "reauth_confirm", REAUTH_SCHEMA, user_input
        )

    async def _async_credentials(
        self,
        step_id: str,
        schema: probatio.Schema,
        user_input: dict[str, Any] | None,
    ) -> ConfigFlowResult:
        """Check the credentials; Swile then sends the SMS code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._email = user_input[CONF_EMAIL]
            self._password = user_input[CONF_PASSWORD]
            self._name = user_input.get(CONF_NAME, "").strip()
            self._client = SwileClient(async_get_clientsession(self.hass))
            try:
                await self._client.start_login(self._email, self._password)
            except SwileAuthError:
                errors["base"] = "invalid_auth"
            except SwileConnectionError:
                errors["base"] = "cannot_connect"
            else:
                return await self.async_step_code()
        placeholders = {}
        if self.source == SOURCE_REAUTH:
            placeholders["name"] = self._get_reauth_entry().title
        return self.async_show_form(
            step_id=step_id,
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._client is not None:
            try:
                tokens = await self._client.finish_login(
                    self._email, self._password, user_input[CONF_CODE].strip()
                )
            except SwileAuthError:
                errors["base"] = "invalid_code"
            except SwileConnectionError:
                errors["base"] = "cannot_connect"
            else:
                return await self._finish(tokens)
        return self.async_show_form(
            step_id="code", data_schema=CODE_SCHEMA, errors=errors
        )

    async def _finish(self, tokens: Tokens) -> ConfigFlowResult:
        """Create the entry, or replace the tokens when re-authenticating."""
        data = {
            CONF_ACCESS_TOKEN: tokens.access_token,
            CONF_REFRESH_TOKEN: tokens.refresh_token,
            CONF_EXPIRES_AT: tokens.expires_at,
        }
        try:
            await self.async_set_unique_id(user_id_from_token(tokens.access_token))
            if self.source == SOURCE_REAUTH:
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(), data_updates=data
                )
            self._abort_if_unique_id_configured()
            await SwileClient(
                async_get_clientsession(self.hass), tokens=tokens
            ).get_meal_voucher()
        except SwileNoWalletError:
            return self.async_abort(reason="no_meal_voucher_wallet")
        except SwileAuthError:
            return self.async_abort(reason="invalid_auth")
        except SwileConnectionError:
            return self.async_abort(reason="cannot_connect")
        return self.async_create_entry(title=self._name or self._email, data=data)
