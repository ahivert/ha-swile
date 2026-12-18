# Swile for Home Assistant

Shows the balance of your **Swile meal voucher** wallet in Home Assistant.

> **Unofficial.** This project is not affiliated with, endorsed by or supported by Swile. It uses
> the private API that Swile's own web app uses, which is undocumented and **can change or stop
> working at any time**. Use it at your own risk, with your own account only.

## What you get

For each Swile account you add, one device `Swile <name>` with two sensors (in EUR):

| Sensor | Meaning |
|---|---|
| `Total` | Balance of the meal voucher wallet |
| `Today` | What you can still spend today under the daily cap (0 once the cap is used) |

Add the integration once per account: several accounts can live in the same Home Assistant, each
with its own device. Only the meal voucher wallet is supported (no gift or mobility wallets,
no transactions, no history).

Values are refreshed every hour (see [Refreshing](#refreshing) to change that or to refresh on demand).

## Refreshing

Swile is polled **once an hour**: your balance rarely changes, and polling a private API more often
than needed is not kind to it.

- **Refresh now** (for example right after paying): call the built-in `homeassistant.update_entity`
  action on one of the sensors, from Developer tools, a dashboard button, a script or an
  automation. One sensor refreshes both.
- **Another schedule**: turn off the automatic polling of the integration (Settings → Devices &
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

  Home Assistant's guidance is that the polling interval is not a setting of the integration; an
  automation is the documented way to get a custom one.

## Installation

### With HACS (custom repository)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ahivert&repository=ha-swile&category=integration)

Click the button above, add the repository, install **Swile** and restart Home Assistant. It
opens the repository in your own Home Assistant (you need HACS, or Home Assistant 2026.11 or newer
where it is built in, and [My Home Assistant](https://my.home-assistant.io/) set up).

To do it by hand instead: in HACS open the menu, choose **Custom repositories**, add
`https://github.com/ahivert/ha-swile` with the category **Integration**, then install **Swile**.

### Manually

Copy the `custom_components/swile` folder of this repository into the `custom_components` folder
of your Home Assistant configuration, then restart Home Assistant.

## Setup

[![Open your Home Assistant instance and start setting up the Swile integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=swile)

1. Click the button above, or go to **Settings → Devices & services → Add integration** and pick **Swile**.
2. Enter the email and password of your Swile account. You can also give the account a name
   (shown after "Swile"); it defaults to your email.
3. Swile sends you a code by SMS. Enter it.

The password and the SMS code are **never stored**. Home Assistant only keeps the access and
refresh tokens Swile returns, so it keeps working after a restart without asking for a new code.

If Swile ever stops accepting the saved session (for example after a password change or a
"sign out everywhere"), Home Assistant shows a **Reconfigure** prompt: sign in again with a new
SMS code and the sensors resume.

## Removal

1. Go to **Settings → Devices & services → Swile**, open the menu of the account and choose
   **Delete**. Repeat for each account.
2. Optionally remove the integration with HACS, or delete `custom_components/swile`, and restart.

Removing the entry deletes the stored tokens from Home Assistant. It does not sign out other Swile
sessions: do that in the Swile app if you want to.

## Troubleshooting

- **"Swile rejected this email or password"**: check that you can sign in with the same
  credentials on the Swile web app.
- **"This account has no active meal voucher wallet"**: the account has no activated,
  non-archived meal voucher wallet.
- **Sensors unavailable**: Swile or your network is unreachable. They recover by themselves at
  the next refresh.
- **Debug logs**: add this to `configuration.yaml`, then restart:

  ```yaml
  logger:
    logs:
      custom_components.swile: debug
  ```

  The logs show request paths, status codes and OAuth error codes only. Passwords, codes and tokens
  are never logged.

## Development

```bash
uv sync                                   # install dev tools
uv run ruff check . && uv run ruff format --check .
uv run mypy custom_components/swile
uv run pytest -q                          # no network, synthetic fixtures only
docker compose up                         # throwaway Home Assistant on http://localhost:8123
```

`docker compose up` starts a Home Assistant with `custom_components/` mounted read-only; state is
kept in `.ha-config/` (git-ignored). Custom components are not hot-reloaded: run
`docker compose restart` after a change. See [SPEC.md](SPEC.md) for the design.

Never commit real tokens, emails, ids or HAR captures. Test fixtures are synthetic.

## License

[MIT](LICENSE)
