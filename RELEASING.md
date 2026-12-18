# Releasing

HACS shows the latest **GitHub release** (a bare tag is not enough) and falls back to the default
branch when there is none. See https://www.hacs.xyz/docs/publish/start/#versions.

## One-time repository setup (GitHub, public repository)

- A **description** and **topics** (for example `home-assistant`, `hacs`, `swile`): the HACS action
  fails without them. The README and `hacs.json` already exist.
- Issues enabled (the manifest `issue_tracker` points to them).
- The `hassfest`, `Validate with HACS` and `CI` workflows pass on the default branch, with no
  `ignore:` in the HACS action.

## Each release

1. Make sure `uv run ruff check . && uv run mypy custom_components/swile && uv run pytest -q` pass.
2. Bump `version` in `custom_components/swile/manifest.json` (SemVer, `loggers`/keys stay in order).
3. Raise `homeassistant` in `hacs.json` only if the integration needs a newer Home Assistant.
4. Commit, push, wait for the three workflows to pass.
5. Create a GitHub **release** whose tag matches the manifest version (for example `v0.1.0`).

## Later: the HACS default list

Needs a passing HACS action and hassfest, a full GitHub release, and a pull request to
`hacs/default` by the repository owner. Until then, users add the repository as a custom
repository. See https://www.hacs.xyz/docs/publish/include/.
