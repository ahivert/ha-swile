# Swile for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![Release](https://img.shields.io/github/v/release/ahivert/ha-swile)](https://github.com/ahivert/ha-swile/releases)
[![CI](https://github.com/ahivert/ha-swile/actions/workflows/ci.yml/badge.svg)](https://github.com/ahivert/ha-swile/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/ahivert/ha-swile)](LICENSE)

Shows the balance of your **Swile meal voucher** wallet in Home Assistant.

> [!CAUTION]
> **Unofficial.** Not affiliated with, endorsed by or supported by Swile. It uses the private API
> of Swile's web app, which is undocumented and **can change or stop working at any time**. Use it
> at your own risk, with your own account only.

## Features

- One device per Swile account, with two sensors in EUR:

  | Sensor | Meaning |
  |---|---|
  | `Total` | Balance of the meal voucher wallet |
  | `Today` | What you can still spend today under the daily cap (0 once it is used) |

- Several accounts side by side, each with its own device (and an optional name).
- Sign in from the Home Assistant UI with email, password and the SMS code Swile sends.
  The password and the code are **never stored**, only the tokens Swile returns.
- Keeps working across restarts without a new code. If Swile revokes the session, Home Assistant
  asks you to sign in again.
- English and French.

Only the meal voucher wallet is supported (no other wallets, transactions or history).

## Installation

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ahivert&repository=ha-swile&category=integration)

Click the button, install **Swile** and restart Home Assistant. It needs
[My Home Assistant](https://my.home-assistant.io/) and HACS (built in from Home Assistant 2026.11).

<details>
<summary>Without the button</summary>

- **HACS:** open the menu, choose **Custom repositories**, add
  `https://github.com/ahivert/ha-swile` with the category **Integration**, install **Swile**,
  restart Home Assistant.
- **Manually:** copy `custom_components/swile` into the `custom_components` folder of your
  configuration and restart Home Assistant.

</details>

## Configuration

1. Go to **Settings → Devices & services → Add integration** and pick **Swile**.
2. Enter your Swile email and password. You can also name the account (shown after "Swile");
   it defaults to your email.
3. Enter the code Swile sends you by SMS.

Repeat for each account.

## Refreshing

Swile is polled **once an hour**: your balance rarely changes, and polling a private API more
often than needed is not kind to it.

- **Refresh now** (for example right after paying): call the built-in `homeassistant.update_entity`
  action on one of the sensors, from Developer tools, a dashboard button, a script or an
  automation. One sensor refreshes both.
- **Another schedule:** turn off the automatic polling of the integration (Settings → Devices &
  services → Swile → the menu of the entry → System options → *Enable polling for updates*), then
  trigger the refresh yourself. For example, every hour during the day only:

  ```yaml
  automation:
    - alias: Refresh Swile hourly during the day
      triggers:
        - trigger: time_pattern
          minutes: 0
      conditions:
        - condition: time
          after: "07:00:00"
          before: "21:00:00"
      actions:
        - action: homeassistant.update_entity
          target:
            entity_id: sensor.swile_my_name_total
  ```

  Home Assistant's guidance is that the polling interval is not a setting of the integration;
  an automation is the documented way to get a custom one.

## Troubleshooting

- **"Swile rejected this email or password"**: check that the same credentials work on the Swile
  web app.
- **"This account has no active meal voucher wallet"**: the account has no activated,
  non-archived meal voucher wallet.
- **Sensors unavailable**: Swile or your network is unreachable. They recover by themselves at the
  next refresh.
- **Reconfigure prompt**: Swile no longer accepts the saved session (password change, "sign out
  everywhere"). Sign in again with a new SMS code.
- **Debug logs**: add this to `configuration.yaml` and restart. Only request paths, status codes and
  OAuth error codes are logged, never passwords, codes or tokens.

  ```yaml
  logger:
    logs:
      custom_components.swile: debug
  ```

## Removal

1. **Settings → Devices & services → Swile**, open the menu of each account and choose **Delete**.
2. Optionally remove the integration with HACS (or delete `custom_components/swile`) and restart.

Deleting an account removes its stored tokens from Home Assistant. It does not sign out your other
Swile sessions: do that in the Swile app if you want to.

## Development

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run mypy custom_components/swile
uv run pytest -q          # no network, synthetic fixtures only
docker compose up         # throwaway Home Assistant on http://localhost:8123
```

`docker compose up` mounts `custom_components/` into a Home Assistant whose state lives in
`.ha-config/` (git-ignored). Run `docker compose restart` after a change. The design is in
[SPEC.md](SPEC.md) and the release steps in [RELEASING.md](RELEASING.md). Never commit real
tokens, emails or ids: the fixtures are synthetic.

## License

[MIT](LICENSE)
