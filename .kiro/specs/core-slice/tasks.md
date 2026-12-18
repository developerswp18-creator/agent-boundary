# Core Vertical Slice: Tasks

Nothing is started. A box is checked only after implementation exists and its verification has run and passed in CI. Record the CI run URL or commit next to the checked item.

Dependencies follow `docs/product/implementation-roadmap.md`.

## M2 Scaffold (enabler)

- [x] S-01 Create uv workspace (`apps/api`, `apps/upstreams`, `packages/verifier`) with `pyproject.toml`, `uv.lock`, ruff, mypy strict config. Verify: CI `uv sync --locked`, `ruff check`, `mypy`. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-02 Create pnpm workspace (`apps/web`) with Next.js, TypeScript strict, Tailwind, Vitest, Playwright config. Verify: CI `pnpm install --frozen-lockfile`, `pnpm lint`, `pnpm build`. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] S-03 Triage the 2 `pnpm audit` findings from the probe; record decision. Verify: audit output attached to the commit message or ADR note. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] S-04 `infra/compose.yaml` with PostgreSQL 16, networks per design section 1, health checks, throwaway-secret bootstrap script. Verify: CI `docker compose up --wait`. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852740)
- [x] S-05 CI workflow: lint, type, unit, integration (service container), frontend build. Verify: green run. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] S-06 Alembic baseline and role-creation migration. Verify: upgrade from empty and downgrade in CI. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)

## M3a Evidence core (EV)

- [x] S-10 Canonical JSON wrapper over `jcs` with RFC 8785 vectors. Verify: EV-08. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-11 Event envelope model and hash-chain functions (pure). Verify: EV-01 unit and property tests. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-12 Checkpoint creation and Ed25519 signing and verification. Verify: EV-02. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-13 `packages/verifier`: bundle reader, chain and signature verification, report, exit codes, no import of `agent_boundary`. Verify: EV-03 structural test and clean-venv install in CI. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-14 Tamper corpus tests (modify, delete, insert, reorder, wrong key, truncate before and after last checkpoint). Verify: EV-04, EV-10. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)

## M3b Policy core (PS, GR, AZ state machines)

- [x] S-20 Policy document models and validator (`extra=forbid`). Verify: PS-01. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-21 Compiler to IR with canonical hash. Verify: PS-02 property test. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-22 Evaluator with default deny and deny-overrides. Verify: GR-01, GR-02, GR-03 property tests. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-23 Path guard and table/column guard with attack corpora and property tests. Verify: GR-05, GR-06. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-24 State machines as transition tables. Verify: AZ-06 property test. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-25 Structural test: no LLM client imports in policy and guardrail packages. Verify: GR-10. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-26 Evaluator benchmark with method recorded. Verify: GR-09 (reported; failure triggers review, not relaxation). (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)

## M4 Persistence

- [x] S-30 Migrations for events, checkpoints, signing keys, trigger, roles. Verify: integration tests, EV-06. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-31 Ledger appender (advisory lock, same-transaction append). Verify: EV-05 concurrency test and EV-09 failure test. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-32 Checkpoint scheduler (every 100 events, 5 s idle, on export). Verify: integration test. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-33 Ledger throughput benchmark. Verify: NF-04 reported. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)

## M5 Authorization

- [x] S-40 Operators, Argon2id, sessions, CSRF, roles, per-route authorization declarations plus enumerating test. Verify: CC-05 API part, PS-07 role part. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-41 Agents, tasks, grants, tokens, idempotency. Verify: AZ-01, AZ-02, AZ-09. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-42 Expiry, revocation, budget reservation. Verify: AZ-03, AZ-04, AZ-05 including concurrency test. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-43 Cross-task isolation tests. Verify: AZ-07. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-44 Grant constraints and intersection with policy. Verify: AZ-08, AZ-10 property test. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)

## M6 Gateway (see `gateway` spec for detailed tasks)

- [x] S-50 Upstream servers (filesystem, postgres) built on the MCP SDK with fixtures. Verify: SDK client integration tests. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-51 Gateway per `gateway/tasks.md`. Verify: GW-01..GW-12. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-52 First end-to-end tests for E2E-01, E2E-02, E2E-06 using the SDK client and compose network. Verify: CI run. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852740)

## M7 Approvals (see `human-authorization` spec)

- [x] S-60 Approvals per `human-authorization/tasks.md`. Verify: HA-01..HA-08, E2E-03. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)

## M8 Evidence end to end

- [x] S-70 Export endpoint and bundle builder. Verify: integration test; verifier accepts. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-71 E2E-04 tamper test in CI against a real export. Verify: CI run. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] S-72 Execute live procedures V-01, V-02, V-03, V-04, V-06, V-13 and record `docs/verification-reports/`. Verify: report committed with commit hash and real outputs. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852740)

## M9 Command center (see `command-center` spec)

- [x] S-80 Event stream, summary endpoints, health, alerts per `command-center/tasks.md`. Verify: CC-01, CC-06, CC-07, CC-09. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] S-81 UI per `command-center/tasks.md`. Verify: CC-02..CC-04, CC-08, CC-10, E2E-05, HA-09. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)

## M10 Policy studio (see `policy-studio` spec)

- [x] S-90 Per `policy-studio/tasks.md`. Verify: PS-03..PS-08. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50264319355)

## Slice exit

- [x] S-99 Slice exit. Verify: all criteria referenced in `requirements.md` pass in one CI run on `develop`; verification report for V-01..V-04, V-06, V-10, V-13 committed; limits documented in `docs/security/`. Checklist: docs/verification-reports/slice-exit-checklist.md (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50270657626; live: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50270657425; web: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50270657492)
