# Implementation Plan: Swile balance for Home Assistant (v1)

Source spec: [SPEC.md](../SPEC.md)

## Overview
A HACS-publishable custom integration that exposes the `meal_voucher` balance (`Total`) and daily
available amount (`Today`) of one or more Swile accounts. The work is cut into thin vertical
slices. The Swile client comes first because every other piece depends on it and because the login
and token behaviour is the riskiest part. A first real run on the Docker dev HA happens as soon as
one sensor works (Checkpoint B), not at the end.

Tasks are tracked in [todo.md](todo.md) (checklist, with acceptance criteria and verification).

## Architecture Decisions
- **Client first, HA-free.** `api.py` has no Home Assistant imports and takes an injected
  `aiohttp.ClientSession` and an `on_tokens` callback. It is unit-tested without HA.
- **Rotated refresh token is persisted before the new access token is used** (callback into the
  config entry), with one `asyncio.Lock` per entry. This is the central correctness rule.
- **Official docs win** over habits: `translations/en.json` (no `strings.json`), `entry.runtime_data`,
  coordinator gets `config_entry`, official `pytest-homeassistant`, hassfest + HACS action in CI.
- **Local test HA** is a convenience (`docker compose up`), not the test suite. Automated tests never
  call Swile and use synthetic fixtures.
- **No speculative features.** One wallet type, two sensors, no diagnostics, no push (see SPEC
  "Out of scope").

## Task List

### Phase 1: Foundation
- [ ] T1: Project scaffold (tooling, manifest, hacs.json, license)
- [ ] T2: Client: models, errors, 3-step login
- [ ] T3: Client: token refresh, rotation, lock
- [ ] T4: Client: identity, wallets, wallet selection, 401-retry

### Checkpoint A: Client complete
- [ ] `ruff`, `mypy`, `pytest` green; client has no HA imports

### Phase 2: First working slice
- [ ] T5: Config flow: add an account (user -> code -> entry)
- [ ] T6: Coordinator, setup/unload and the `Total` + `Today` sensors

### Checkpoint B: Real account on the dev HA
- [ ] Add the real account via `docker compose up`; values match the Swile app
- [ ] Restart HA: sensors come back with no new SMS code

### Phase 3: Resilience
- [ ] T7: Failure handling and reauth flow

### Checkpoint C: Behaviour complete
- [ ] All success criteria 1-7 of the SPEC pass (criteria 5-6 simulated on the dev HA)

### Phase 4: Publication readiness
- [ ] T8: Translations (en + fr), icons, README
- [ ] T9: CI (hassfest, HACS action, lint/type/test) and release readiness

### Checkpoint D: Ready to use
- [ ] Success criteria 8 passes; week of real use started (criterion 9), then decide on publishing

## Risks and Mitigations
| Risk | Impact | Mitigation |
|------|--------|------------|
| Refresh token expires after N days regardless of use | High | Reauth flow (T7) is part of v1; observe during the week of use; document in README |
| Swile changes its private API or restricts the web client id | High | All HTTP in one module; README disclaimer; fixtures make breakage obvious |
| Lost rotated token (crash between refresh and persist) | Med | Persist before use; on failure the user reauths, never loops |
| Several `meal_voucher` wallets / day-off behaviour unknown | Med | Selection logic isolated and tested; verify with the partner's account at Checkpoint B |
| SMS rate limiting on repeated reauth | Low | No automatic retries; clear error message |
| `pytest-homeassistant` pin for 2026.12 not resolvable | Low | Checked in T1; fall back by asking before using the community package |
| Swile logo trademark for the icon | Low | Own neutral icon (T8); decision recorded in SPEC |

## Open Questions
- SPEC open questions 1-9 still apply; 3 (several wallets) and 1 (token lifetime) are answered by
  Checkpoint B and the week of use, not by code.
