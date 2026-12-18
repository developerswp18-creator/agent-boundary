# Core Vertical Slice: Tasks

Nothing is started. A box is checked only after implementation exists and its verification has run and passed in CI. Record the CI run URL or commit next to the checked item.

Dependencies follow `docs/product/implementation-roadmap.md`.

## M2 Scaffold (enabler)

- [ ] S-01 Create uv workspace (`apps/api`, `apps/upstreams`, `packages/verifier`) with `pyproject.toml`, `uv.lock`, ruff, mypy strict config. Verify: CI `uv sync --locked`, `ruff check`, `mypy`.
- [ ] S-02 Create pnpm workspace (`apps/web`) with Next.js, TypeScript strict, Tailwind, Vitest, Playwright config. Verify: CI `pnpm install --frozen-lockfile`, `pnpm lint`, `pnpm build`.
- [ ] S-03 Triage the 2 `pnpm audit` findings from the probe; record decision. Verify: audit output attached to the commit message or ADR note.
- [ ] S-04 `infra/compose.yaml` with PostgreSQL 16, networks per design section 1, health checks, throwaway-secret bootstrap script. Verify: CI `docker compose up --wait`.
- [ ] S-05 CI workflow: lint, type, unit, integration (service container), frontend build. Verify: green run.
- [ ] S-06 Alembic baseline and role-creation migration. Verify: upgrade from empty and downgrade in CI.

## M3a Evidence core (EV)

- [ ] S-10 Canonical JSON wrapper over `jcs` with RFC 8785 vectors. Verify: EV-08.
- [ ] S-11 Event envelope model and hash-chain functions (pure). Verify: EV-01 unit and property tests.
- [ ] S-12 Checkpoint creation and Ed25519 signing and verification. Verify: EV-02.
- [ ] S-13 `packages/verifier`: bundle reader, chain and signature verification, report, exit codes, no import of `agent_boundary`. Verify: EV-03 structural test and clean-venv install in CI.
- [ ] S-14 Tamper corpus tests (modify, delete, insert, reorder, wrong key, truncate before and after last checkpoint). Verify: EV-04, EV-10.

## M3b Policy core (PS, GR, AZ state machines)

- [ ] S-20 Policy document models and validator (`extra=forbid`). Verify: PS-01.
- [ ] S-21 Compiler to IR with canonical hash. Verify: PS-02 property test.
- [ ] S-22 Evaluator with default deny and deny-overrides. Verify: GR-01, GR-02, GR-03 property tests.
- [ ] S-23 Path guard and table/column guard with attack corpora and property tests. Verify: GR-05, GR-06.
- [ ] S-24 State machines as transition tables. Verify: AZ-06 property test.
- [ ] S-25 Structural test: no LLM client imports in policy and guardrail packages. Verify: GR-10.
- [ ] S-26 Evaluator benchmark with method recorded. Verify: GR-09 (reported; failure triggers review, not relaxation).

## M4 Persistence

- [ ] S-30 Migrations for events, checkpoints, signing keys, trigger, roles. Verify: integration tests, EV-06.
- [ ] S-31 Ledger appender (advisory lock, same-transaction append). Verify: EV-05 concurrency test and EV-09 failure test.
- [ ] S-32 Checkpoint scheduler (every 100 events, 5 s idle, on export). Verify: integration test.
- [ ] S-33 Ledger throughput benchmark. Verify: NF-04 reported.

## M5 Authorization

- [ ] S-40 Operators, Argon2id, sessions, CSRF, roles, per-route authorization declarations plus enumerating test. Verify: CC-05 API part, PS-07 role part.
- [ ] S-41 Agents, tasks, grants, tokens, idempotency. Verify: AZ-01, AZ-02, AZ-09.
- [ ] S-42 Expiry, revocation, budget reservation. Verify: AZ-03, AZ-04, AZ-05 including concurrency test.
- [ ] S-43 Cross-task isolation tests. Verify: AZ-07.
- [ ] S-44 Grant constraints and intersection with policy. Verify: AZ-08, AZ-10 property test.

## M6 Gateway (see `gateway` spec for detailed tasks)

- [ ] S-50 Upstream servers (filesystem, postgres) built on the MCP SDK with fixtures. Verify: SDK client integration tests.
- [ ] S-51 Gateway per `gateway/tasks.md`. Verify: GW-01..GW-12.
- [ ] S-52 First end-to-end tests for E2E-01, E2E-02, E2E-06 using the SDK client and compose network. Verify: CI run.

## M7 Approvals (see `human-authorization` spec)

- [ ] S-60 Approvals per `human-authorization/tasks.md`. Verify: HA-01..HA-08, E2E-03.

## M8 Evidence end to end

- [ ] S-70 Export endpoint and bundle builder. Verify: integration test; verifier accepts.
- [ ] S-71 E2E-04 tamper test in CI against a real export. Verify: CI run.
- [ ] S-72 Execute live procedures V-01, V-02, V-03, V-04, V-06, V-13 and record `docs/verification-reports/`. Verify: report committed with commit hash and real outputs.

## M9 Command center (see `command-center` spec)

- [ ] S-80 Event stream, summary endpoints, health, alerts per `command-center/tasks.md`. Verify: CC-01, CC-06, CC-07, CC-09.
- [ ] S-81 UI per `command-center/tasks.md`. Verify: CC-02..CC-04, CC-08, CC-10, E2E-05, HA-09.

## M10 Policy studio (see `policy-studio` spec)

- [ ] S-90 Per `policy-studio/tasks.md`. Verify: PS-03..PS-08.

## Slice exit

- [ ] S-99 Slice exit. Verify: all criteria referenced in `requirements.md` pass in one CI run on `develop`; verification report for V-01..V-04, V-06, V-10, V-13 committed; limits documented in `docs/security/`.
