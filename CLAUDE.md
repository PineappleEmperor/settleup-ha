# Settle Up — project instructions

Home Assistant custom integration for [Settle Up](https://settleup.io). Cloud-polling,
Firebase-backed, single config entry, sensor platform only.

## AI sessions

Before writing or modifying integration code (config flow, platforms, manifest, coordinator,
services), invoke the `ha-integration` skill. Re-invoke it after any `/compact`, since
compaction can drop the skill's guidance from context.

This repo deliberately does **not** ship the skill's `scripts/skill_audit.sh` +
`quality_audit.yml` conformance gate. It is a public HACS integration, and outside
contributors do not use the skill — a CI job failing on "missing canonical workflow" is
unactionable for them. Most of what that gate checks is already covered: ruff `G` catches
f-string logging, ruff `PGH` catches bare `# type: ignore`, hassfest checks
`integration_type`, HACS validate checks `issue_tracker`, and Dependabot handles action
pin freshness. What remains is captured as prose below.

## Setup

```bash
git config core.hooksPath .githooks   # once per clone: terse-commit + AI-trailer hook
pip install -r requirements.test.txt
```

## Checks

```bash
ruff check custom_components/
python -m pyright custom_components/
python -m pytest
```

All three must pass before opening a PR. CI runs the same via `python_validate.yml` and
`tests.yml`, plus hassfest and HACS validation.

## HA deprecations to avoid

Not caught by ruff, pyright, or hassfest — check by eye when touching platform code:

- `PlatformNotReady` — config-entry integrations raise `ConfigEntryNotReady`.
- `BaseNotificationService` / `discovery.async_load_platform` — legacy notify and platform
  loading. Use `NotifyEntity` and `async_forward_entry_setups`.
- `OptionsFlowHandler` — renamed to `OptionsFlow`.
- `update_before_add=True` — populate via a property or `_handle_coordinator_update`.

## Conventions

- **Commits:** Conventional Commits, subject-only, one tight imperative, lowercase after the
  colon, no trailing period. Detail belongs in the PR body and release notes, not the commit.
- **No AI-attribution trailers.** Enforced by `.githooks/commit-msg`.
- **PRs:** branch off `main` and push — `create-dev-pr.yml` opens and updates the PR. Never
  hand-create one with `gh pr create`. The PR title mirrors the winning commit subject.
- **Version:** bump `manifest.json` once, as the last commit before merge. The bump size must
  match the PR's label — `check-manifest-version.yml` gates it against the last published
  release via `scripts/manifest_gate.py`.
- **`quality_scale.yaml` stays honest.** Every rule marked `done` needs a test that exercises
  it; hassfest validates structure, never behaviour. Rules that genuinely cannot be tested are
  `exempt` with a comment, not an unproven `done`.
