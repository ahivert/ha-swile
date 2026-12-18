# Spec: Swile balance for Home Assistant (v1)

Status: draft for review. Source intent: confirmed in the interview (see "Objective").

## Objective

A Home Assistant custom integration (HACS) that shows the **meal voucher** balance of one or more
Swile accounts.

- **Users:** first the author and their partner, each with their own Swile account, all added to the
  author's HA. Later, any Swile user, via an open-source release.
- **Why:** each person only sees their own balance in the Swile app. Nothing exists for HA today.
- **What, per account (one config entry, one HA device):**
  - `Total` sensor: `balance` of the `meal_voucher` wallet, in EUR.
  - `Today` sensor: `dailyAvailableBalance` of the same wallet, in EUR (what can still be spent
    today under the daily cap; 0 once the cap is used).
- **Login:** email + password + SMS code, entered in the HA UI. The password is **not stored**;
  only the OAuth tokens are.
- **Unofficial:** uses Swile's private API (the one their web app uses). Not affiliated with Swile.

### Out of scope (v1)
Other wallets (gift, mobility, ...), alerts/automations, history/transactions, a combined total
across accounts, push notifications (FCM), submission to HA core, a separate PyPI package.

## Assumptions

1. Current stable Home Assistant (2026.12 at time of writing, runs Python 3.14), `aiohttp` (provided
   by HA). The integration follows the official Home Assistant developer docs
   (https://contributors.home-assistant.io) so that it can be published through HACS later; where
   the docs and this spec disagree, the docs win.
2. Polling every hour (`cloud_polling`). Not user-configurable: Home Assistant guidance says the interval is the developer's choice (https://contributors.home-assistant.io/core/quality-scale/appropriate-polling/). Users who want another schedule disable polling and use an automation with `homeassistant.update_entity` (see README).
3. One `meal_voucher` wallet per account. If several are returned, use the first activated,
   non-archived one (see Open Questions).
4. Swile's web client id and `x-api-key` are public constants shipped in their web app; they live as
   constants in the client module.
5. Strings: English, with a French translation. Custom integrations ship finished
   `translations/<lang>.json` files; `strings.json` and `[%key:...%]` references are core-only
   (https://contributors.home-assistant.io/core/integrations/translations/#custom-integrations).
6. Project lives in `~/Projects/ha-swile`. No commit or push without an explicit request.

## Swile API (observed on the web app, Nov 2026; private, may change)

All calls are JSON over HTTPS.

| Purpose | Request | Notes |
|---|---|---|
| Login step 1 | `POST https://directory.swile.co/oauth/token` `{client_id, grant_type: "password", username, password}` | 400 `missing_authentication_code`, lists channels (`sms`, `whatsapp`, `rcs`, `email`) |
| Login step 2 | same + `secondary_factor: "sms"` | 400 again; triggers the SMS |
| Login step 3 | same + `authentication_code: "<6 digits>"` | 200 `{access_token, refresh_token, expires_in: 1800, token_type, scope, created_at}` |
| Refresh | `POST .../oauth/token` `{client_id, grant_type: "refresh_token", refresh_token}` | 200, returns a **rotated** refresh token |
| Identity | none: the `sub` claim of the access token (a JWT, which the web app itself reads) | stable user id for `unique_id`; the entry title is the email typed in the config flow. No `get-identity` call: its response shape is unknown to us and not needed |
| Balances | `GET https://employee-bff-api.swile.co/api/wallets/get-wallets` | `wallets[]`: `type`, `balance.value`, `dailyAvailableBalance.value`, `isActivated`, `archivedAt` |

Token-endpoint headers: `x-swile-platform: web`, `x-swile-signin-attempt-id: <uuid>`.
API headers: `Authorization: Bearer <access_token>`, `x-api-version: 0`, `x-lunchr-platform: web`.
The web app also sends an `x-api-key` (a hash computed from a build secret); Swile accepts calls
without it, so we do not send it (open question 10).
Amounts are euros as JSON numbers, possibly with cents (`94.13` = 94.13 EUR); to be re-checked against the app.

## Behaviour

### Config flow
1. `user` step: email + password + optional name (the entry title; defaults to the email; the device is named "Swile <title>"). Call login step 1 then step 2 (sends the SMS).
2. `code` step: SMS code. Call login step 3.
3. Read the user id from the token and fetch wallets. Abort with a clear error if there is no usable `meal_voucher` wallet.
4. `unique_id` = Swile user id. Adding the same account twice is rejected.
5. Store `{access_token, refresh_token, expires_at}` in the config entry. The password and the SMS
   code are never persisted nor logged.
6. Errors shown in the UI: invalid credentials, invalid/expired code, cannot connect, no meal voucher
   wallet.

### Reauth flow (official pattern)
Source: https://contributors.home-assistant.io/core/integrations/reauth-reconfigure/#reauthentication
- `async_step_reauth(entry_data)` -> `async_step_reauth_confirm()`; uses `self._get_reauth_entry()`,
  `self._abort_if_unique_id_mismatch()` and `async_update_reload_and_abort(entry, data_updates=...)`.
  It must not call `async_create_entry`.
- `ConfigEntryAuthFailed` is only effective when raised from `async_setup_entry` or the coordinator's
  `_async_update_data`.
- `reauth_successful` is provided by HA; `unique_id_mismatch` must be defined in our translations.

### Token handling
- Refresh when the access token is within a safety margin of expiry, and on a 401 (once).
- Persist the **new refresh token to the config entry before** using the new access token.
- One `asyncio.Lock` per entry: never two concurrent refreshes with the same refresh token.
- Refresh rejected (400/401) -> `ConfigEntryAuthFailed` -> HA reauth flow (`reauth_confirm`, same
  email/password/SMS steps, same `unique_id` check).
- Network/5xx errors -> `UpdateFailed` (entities unavailable, retry next interval), no reauth.

### Entities
Per entry, one device named "Swile <entry title>" (the title is the user-chosen name, default the email), so entity ids start with `sensor.swile_`, `has_entity_name = True`, with:

| Entity | Source | Device class | State class | Unit |
|---|---|---|---|---|
| `Total` | `balance.value` | `monetary` | `total` | EUR |
| `Today` | `dailyAvailableBalance.value` | `monetary` | none | EUR |

- `monetary` only allows the `total` state class (or none); the unit is an ISO 4217 code, set with
  the `CURRENCY_EURO` constant (https://contributors.home-assistant.io/core/entities/sensor/#device-classes).
- `unique_id` = `<user id>_total` / `<user id>_today`. Names come from `translation_key` entries in
  `translations/*.json`.
- `suggested_display_precision` only affects display; the state is not rounded.

## Tech Stack

- Python 3.14 (what current HA runs), Home Assistant custom integration (`config_flow`,
  `DataUpdateCoordinator`, `entry.runtime_data`, `config_entry` passed to the coordinator)
- `aiohttp` (HA-provided) through `async_get_clientsession(hass)`, injected into the client
  (https://contributors.home-assistant.io/core/quality-scale/inject-websession/#example);
  no extra runtime dependency, so `requirements` is empty
- Dev: `uv`, `ruff`, `mypy`, `pytest`, `pytest-homeassistant` (official test package, pinned to the HA
  version, not combined with the community `pytest-homeassistant-custom-component`; see
  https://contributors.home-assistant.io/marketplace/guides/testing/)
- CI: `hassfest` and the HACS validation action (see "Publication readiness")

## Commands

```
Setup:   uv sync
Lint:    uv run ruff check . && uv run ruff format --check .
Format:  uv run ruff format .
Types:   uv run mypy custom_components/swile
Test:    uv run pytest -q
Coverage:uv run pytest --cov=custom_components/swile --cov-report=term-missing
Dev HA:  `docker compose up` in the repo root, then http://localhost:8123 (state in .ha-config/,
         mounts custom_components/; restart the container after a code change)
```

## Project Structure

```
ha-swile/
  custom_components/swile/
    __init__.py        entry setup/unload, coordinator wiring
    manifest.json      see "Manifest" below
    config_flow.py     user -> code -> create entry; reauth
    coordinator.py     DataUpdateCoordinator (1 h), token refresh + persistence
    api.py             Swile client: no HA imports, aiohttp only
    sensor.py          Total + Today
    const.py           domain, constants (client id, api key, intervals)
    translations/en.json (required), fr.json
    brand/icon.png, icon@2x.png
  tests/
    fixtures/          fake JSON responses (no real data)
    test_api.py        client + token refresh/rotation
    test_config_flow.py
    test_coordinator.py / test_sensor.py
  hacs.json
  README.md            install, setup, removal, disclaimers
  LICENSE
  SPEC.md
  pyproject.toml
  docker-compose.yaml, dev/configuration.yaml   local test HA
  .github/workflows/   hassfest.yml, validate.yml (HACS)
```

### Manifest
Source: https://contributors.home-assistant.io/core/integrations/manifest/ and
https://www.hacs.xyz/docs/publish/integration/#manifestjson

Keys: `domain` ("swile", never changes), `name`, then alphabetical: `codeowners`, `config_flow: true`,
`documentation` (https URL of our README), `integration_type: "service"`, `iot_class: "cloud_polling"`,
`issue_tracker`, `loggers`, `requirements: []`, `version` (SemVer, required for custom integrations).
`hassfest` checks the key order and the schema.

### Publication readiness (official requirements)
- Public GitHub repo with a description, topics and a README; one integration under
  `custom_components/swile/` (https://www.hacs.xyz/docs/publish/start/).
- `hacs.json` at the repo root: `name` (required), `homeassistant` (minimum HA version).
- Brand assets in `custom_components/swile/brand/`: square `icon.png` 256x256 and `icon@2x.png`
  512x512. Custom integrations must not use Home Assistant branded images
  (https://github.com/home-assistant/brands/blob/master/README.md#icon-image-requirements).
- GitHub **releases**, not only tags; the release tag drives the version HACS shows.
- CI on push/PR/nightly: `home-assistant/actions/hassfest` and `hacs/action` with
  `category: integration`, both pinned to a version, no `ignore:` entries.
- Quality scale: follow the Bronze rules that apply to a cloud-polling config-flow integration
  (config-flow, config-flow-test-coverage, test-before-configure, test-before-setup,
  unique-config-entry, runtime-data, entity-unique-id, has-entity-name, appropriate-polling, brands,
  docs-high-level-description, docs-installation-instructions, docs-removal-instructions)
  (https://contributors.home-assistant.io/core/quality-scale/rules/#bronze). Reauth (Silver) is
  already in scope.
- Inclusion in the HACS default list needs: passing HACS action and hassfest, a full GitHub release,
  and a PR to `hacs/default` by the repo owner (https://hacs.xyz/docs/publish/include/). Until then,
  users add the repo as a custom repository.

## Code Style

Small, typed, async, no speculative abstraction. The client raises its own exceptions; HA code maps
them.

```python
class SwileAuthError(SwileError):
    """Credentials, SMS code or refresh token rejected."""


async def refresh(self) -> Tokens:
    async with self._lock:
        resp = await self._post_token(
            {"grant_type": "refresh_token", "refresh_token": self._tokens.refresh_token}
        )
        if resp.status in (400, 401):
            raise SwileAuthError("refresh token rejected")
        resp.raise_for_status()
        self._tokens = Tokens.from_response(await resp.json())
        await self._on_tokens(self._tokens)  # persist before first use
        return self._tokens
```

Conventions: `ruff` defaults + isort; type hints everywhere; English identifiers and logs; no
`print`; never log tokens, passwords, codes or full response bodies.

## Testing Strategy

- **Client (`api.py`)** unit tests with the HA `aioclient_mock`: login 3-step happy path, bad code, refresh
  rotation, refresh rejected, 401-then-retry once, no-wallet case, wallet selection.
- **Config flow** with the HA test harness: happy path, each error, duplicate account, reauth,
  `unique_id_mismatch`. `config_flow.py` must be 100% covered (Bronze `config-flow-test-coverage`);
  overall coverage above 95% is the Silver target.
- **Coordinator/sensors:** values and units from a fixture, `UpdateFailed` vs `ConfigEntryAuthFailed`,
  token persisted before use.
- All fixtures are synthetic. No network in tests. Target: every branch above covered; coverage
  gate to be set after the first full run (not lowered afterwards without approval).
- Manual check on the dev HA with the real account before declaring v1 done.

## Boundaries

- **Always:** run lint, types and tests before saying "done"; keep the client free of HA imports;
  redact secrets in logs and fixtures; update this spec when a decision changes.
- **Ask first:** adding a runtime dependency, changing the polling interval, changing the storage
  of credentials/tokens, anything that adds Swile API calls beyond get-wallets, any
  commit/push/tag/publish.
- **Never:** store the password; commit real tokens, emails, ids or HAR captures; weaken or skip a
  failing test to get green; call Swile in automated tests; claim affiliation with Swile.

## Success Criteria

1. Adding an account in the UI (email + password + SMS code) creates a device with `Total` and
   `Today` sensors showing the same values as the Swile app.
2. A second account can be added; both stay independent. Adding the same one twice is refused.
3. After a restart of HA, sensors work without any new SMS code (tokens restored from the entry).
4. The access token is renewed automatically; the rotated refresh token is persisted each time.
5. When Swile rejects the refresh token, HA shows a re-authentication prompt, and completing it
   restores the sensors.
6. A network outage makes the entities unavailable and they recover on their own, without reauth.
7. The password, SMS code and tokens never appear in logs, diagnostics or the repo.
8. `ruff`, `mypy`, `pytest`, `hassfest` and the HACS validation action all pass; the README states
   clearly that the integration is unofficial and relies on a private API, and documents
   installation and removal.
9. Used for at least a week on the author's HA without a surprise re-authentication that was not
   caused by Swile revoking the session. Only then do we publish.

## Open Questions

1. **Refresh token lifetime:** unknown. Test: run the spike `refresh` after a few hours, a day, and
   several days; compare with real use in the dev HA.
2. **Web vs mobile client id:** we use the web app's client id and API key. Are they stable, and
   could Swile restrict them? To watch.
3. **Several `meal_voucher` wallets** (e.g. an expired one next to an active one): what does the
   API return, and does "first activated, non-archived" pick the right one? Needs a second
   account's data (the partner's) to check.
4. **"Today" on days off / weekends:** `isDayOff` and `dailyAvailableBalanceWithoutDayOffCents`
   exist; do we show `dailyAvailableBalance` as is? v1: yes.
5. **SMS rate limits** on Swile's side if reauth is retried repeatedly. Show a clear message and
   do not retry automatically.
6. **Diagnostics:** v1 provides none unless a redacted version is clearly needed (it is a Gold rule,
   not required for Bronze/Silver).
7. **Icon:** we need our own `icon.png`; Swile's logo is their trademark, so using it needs a
   decision before publication.
8. **HACS built into HA** ("Marketplace", HA 2026.11 per the HACS docs): effect on the default list
   and `hacs.json` not verified (the marketplace page returned 404).
9. **Development environment:** the official dev docs only describe a VS Code dev container or a
   manual core setup, for core development. A Docker compose for manual testing is not documented
   there; we keep it as a local convenience and add a dev container only if we want a debugger.
10. **`x-api-key`:** resolved. The web app computes it from a build secret, but Swile accepts
    `get-wallets` without it (verified on a real account, Dec 2026), so the client does not send it.
