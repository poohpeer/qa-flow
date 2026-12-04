# QA flow config

Settings of the `qa-flow` skill. The flow reads this file before every run. Lives in the autotests repository at
`qa/qa-config.md`.

## Production (read-only, see the hard rules)

| Setting | Value |
|---|---|
| Production hosts | `app.example.com`, `api.example.com` |
| Production databases / clusters / accounts | `-` |
| Compare with production when the test environment is unclear | yes |

Nothing on these may be changed without the tester's explicit consent for that one action.

## Test environment

| Setting | Value |
|---|---|
| Web URL | `https://staging.example.com` |
| API base | `https://staging-api.example.com` |
| Start locally | `-` (or the command) |
| Test accounts (role: login; passwords in the tester's password manager, never here) | `admin: qa-admin@example.com`, `user: qa-user@example.com` |
| Test data | where it comes from and how to reset it |

## Tracker (read-only during the work)

| Setting | Value |
|---|---|
| Tracker | jira / linear / github-issues / youtrack / azure-boards / other |
| Project | `PROJ` |
| Key pattern | `PROJ-<n>` |
| Bug type and required fields | `Bug`; priority, component |

## Code under test

| Setting | Value |
|---|---|
| Local checkout | `~/src/product` (or `none`) |
| Remote | `git@host:org/product.git` |
| Main branch | `main` |
| Task branch pattern | `<KEY>-<slug>` |
| Areas and paths | frontend: `web/`; backend: `api/` |

## Autotests

| Setting | Value |
|---|---|
| Project | this repository |
| Remote | `git@host:org/product-autotests.git` |
| Framework | Playwright (UI + API) |
| Run all | `npx playwright test` |
| Run one file / one test | `npx playwright test <file>` / `npx playwright test -g "<name>"` |
| Run a tag | `npx playwright test --grep @<tag>` |
| Area tags | `@ui-<page>`, `@api-<resource>` |
| Push new tests to | branch `qa/<KEY>` (or `main`) |

## Agent and models

| Setting | Value |
|---|---|
| Agent | detected at onboarding, for example Claude Code |
| Strong model | for example `opus` |
| Standard model | for example `sonnet` |
| Preset | balanced (economy / balanced / max, see the skill) |
| Overrides per role | `-` (for example `runner: standard, high`) |

## Other

| Setting | Value |
|---|---|
| Language | English |
| Attribution in commits | none |
