# Tasks: Swile for Home Assistant (v1)

Plan: [plan.md](plan.md) | Spec: [../SPEC.md](../SPEC.md)
Order matters. Each task is test-first and leaves `ruff`, `mypy` and `pytest` green.
No commit/push without an explicit request.

## Phase 1: Foundation

### [x] T1: Project scaffold  (S)
Dependencies: none. Files: `pyproject.toml`, `custom_components/swile/{__init__,const,manifest.json}`,
`hacs.json`, `LICENSE`, `tests/conftest.py`.
- [x] `uv sync` works; `pytest-homeassistant` resolves, pinned to the HA version of the dev image
- [x] `ruff`, `mypy`, `pytest` configured (pytest collects 0 tests without error)
- [x] `manifest.json` has the keys and order from the SPEC "Manifest" section; `hacs.json` has `name`
- [x] Verify: `uv run ruff check . && uv run mypy custom_components/swile && uv run pytest -q`;
      `docker compose up` loads HA without errors about `swile` in the logs

### [x] T2: Client: models, errors, 3-step login  (M)
Dependencies: T1. Files: `api.py`, `tests/fixtures/*.json`, `tests/test_api.py`.
- [x] `SwileError`, `SwileAuthError`, `SwileConnectionError`; `Tokens` model (`expires_at` computed)
- [x] Login steps 1-3 per the SPEC table, with the documented headers; password and code never logged
- [x] Tests (HA `aioclient_mock`, synthetic fixtures): happy path, bad credentials, bad/expired code, network error
- [x] Verify: `uv run pytest tests/test_api.py -q`; `api.py` imports nothing from `homeassistant`

### [x] T3: Client: token refresh, rotation, lock  (M)
Dependencies: T2. Files: `api.py`, `tests/test_api.py`.
- [x] Refresh with margin before expiry; `on_tokens` awaited **before** the new access token is used
- [x] One lock: concurrent callers trigger a single refresh
- [x] 400/401 on refresh -> `SwileAuthError`; 5xx/network -> `SwileConnectionError`
- [x] Tests: rotation persisted first, concurrency (two tasks, one refresh), rejected refresh
- [x] Verify: `uv run pytest tests/test_api.py -q`

### [x] T4: Client: user id, wallets, selection, 401-retry  (M)
Dependencies: T3. Files: `api.py`, `tests/fixtures/wallets*.json`, `tests/test_api.py`.
- [x] `user_id_from_token()` returns the stable user id (JWT `sub`); no `get-identity` call
- [x] `get_meal_voucher()` returns the selected `meal_voucher` (first activated, non-archived) or raises `SwileNoWalletError`
- [x] A 401 on an API call triggers one refresh and one retry, then `SwileAuthError`
- [x] Tests: selection with several wallets, none, archived, 401-retry-once
- [x] Verify: `uv run pytest -q`; `uv run mypy custom_components/swile`

### Checkpoint A: client complete
- [ ] `ruff`, `mypy`, `pytest` green
- [ ] Review with the human before building on the client

## Phase 2: First working slice

### [x] T5: Config flow: add an account  (M)
Dependencies: T4. Files: `config_flow.py`, `translations/en.json`, `tests/test_config_flow.py`.
- [x] `user` (email + password) -> `code` (SMS) -> `async_create_entry` with `{access_token, refresh_token, expires_at}` only
- [x] `unique_id` = Swile user id; duplicate account aborts with `already_configured`
- [x] Errors: invalid auth, invalid code, cannot connect, no meal voucher wallet (strings written out in `en.json`)
- [x] Verify: `uv run pytest tests/test_config_flow.py -q`; `config_flow.py` 100% covered (`--cov` report)

### [x] T6: Coordinator, setup/unload, `Total` + `Today` sensors  (M)
Dependencies: T5. Files: `__init__.py`, `coordinator.py`, `sensor.py`, `translations/en.json`, `tests/test_{coordinator,sensor}.py`.
- [x] Coordinator: `config_entry` passed, 1 h interval (was 15 min), client built on `async_get_clientsession(hass)`, `entry.runtime_data`
- [x] `on_tokens` callback writes the rotated tokens to the config entry
- [x] Sensors per SPEC (monetary, EUR, `total` / no state class, `has_entity_name`, `translation_key`, unique ids, device)
- [x] Verify: `uv run pytest -q`; entry setup and unload tested; tokens persisted in a test

### Checkpoint B: real account on the dev HA
- [x] `docker compose up`, add the real account through the UI (done headless, screenshots in the session): `Total` 94.13 EUR / `Today` 25.00 EUR shown; user to confirm they match the Swile app
- [x] `docker compose restart` with an expired access token: refresh ran, refresh token rotated and saved, sensors back without a new SMS code
- [ ] Add the partner's account: independent device; note its wallet shape (SPEC open question 3)
- [ ] Review with the human before continuing

## Phase 3: Resilience

### [x] T7: Failure handling and reauth  (M)
Dependencies: T6. Files: `coordinator.py`, `config_flow.py`, `translations/en.json`, tests.
- [x] `SwileAuthError` -> `ConfigEntryAuthFailed`; connection errors -> `UpdateFailed` (entities unavailable, no reauth)
- [x] Reauth flow per the SPEC (`reauth_confirm`, `_abort_if_unique_id_mismatch`, `async_update_reload_and_abort`), `unique_id_mismatch` defined
- [x] Tests: auth failure starts reauth, outage then recovery without reauth, reauth with another account aborts
- [x] Verify: `uv run pytest -q`; manual: invalidate the token in `.ha-config/.storage`, HA shows the reauth prompt and completing it restores the sensors

### Checkpoint C: behaviour complete
- [ ] SPEC success criteria 1-7 verified (criteria 5-6 on the dev HA)

## Phase 4: Publication readiness

### [x] T8: Translations, icons, README  (M)
Dependencies: T7. Files: `translations/fr.json`, `brand/icon.png`, `brand/icon@2x.png`, `README.md`.
- [x] `fr.json` complete and keys identical to `en.json` (test)
- [x] Own icon 256x256 and 512x512, no Swile or Home Assistant branding
- [x] README: description, unofficial/private-API disclaimer, installation (HACS custom repository + manual), setup, removal, known limits
- [x] Verify: key-parity test; README reviewed by the human

### [x] T9: CI and release readiness  (S)
Dependencies: T8. Files: `.github/workflows/{hassfest,validate,ci}.yml`.
- [x] hassfest and `hacs/action` (`category: integration`) workflows as in the official docs, versions pinned, no `ignore:`
- [x] CI job runs ruff, mypy, pytest
- [x] Release checklist in the README or a short doc: GitHub release (not only a tag), repo description and topics
- [x] Verify: workflows pass on a pushed branch (hassfest, HACS, CI all green on the first push to main)

### Checkpoint D: ready to use
- [ ] SPEC success criterion 8 passes
- [ ] Week of real use started (criterion 9); then decide on tagging a release and the HACS default list
