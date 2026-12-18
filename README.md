# Agent Boundary

An execution control plane for autonomous AI agents: MCP-native governance, task-scoped authorization, deterministic runtime policy enforcement, cross-tool data lineage, and independently verifiable security evidence.

## Status

**The core vertical slice (backend, operational web app, visual policy composer, live verification) is implemented and verified in CI. See the task counts below.**

What exists and is tested (develop `b8bcb24`: [ci](https://github.com/developerswp18-creator/agent-boundary/actions/runs/50270657626) 278 tests, [web](https://github.com/developerswp18-creator/agent-boundary/actions/runs/50270657492) 17 Vitest and 22 Playwright, [live verification](https://github.com/developerswp18-creator/agent-boundary/actions/runs/50270657425) run twice against the compose stack; counts from `python scripts/task_status.py`):

- An MCP gateway on the official SDK (Streamable HTTP) with per-request task-token authentication, pinned tool schemas, drift quarantine, and a fail-closed call pipeline.
- Task-scoped grants with expiry, revocation, budgets and a policy ceiling. Deterministic policy evaluator with guards, post-execution redaction, and human approvals bound to exact arguments.
- Real upstream MCP servers: a filesystem server and a PostgreSQL server over labeled synthetic fixtures.
- A hash-chained, Ed25519-checkpointed evidence ledger, export bundles, and an independent offline verifier (`ab-verify`).
- Operator REST API, SSE event stream with cursor resume, backend alert rules, metrics.

- A Next.js web app: live timeline over SSE, tasks and issuance, call detail with decision explanation, approvals with exact arguments, policies (JSON editor), evidence export, topology, health and alerts, and a narrative page with custom shaders and a static fallback. Verified by 9 unit tests and 18 Playwright tests against the real stack (web run [50234961320](https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)).

Not built: Monaco editor, OpenTelemetry tracing, charts, the P1 evidence features, and modules 05, 07, 09, 10 and 12. Task reconciliation and workarounds: [`docs/engineering/task-reconciliation.md`](docs/engineering/task-reconciliation.md). See [`.kiro/specs/core-slice/tasks.md`](.kiro/specs/core-slice/tasks.md) for exact task state with CI evidence, and [`docs/security/implemented-controls.md`](docs/security/implemented-controls.md) for limits.

## Problem

Autonomous agents call tools with real side effects. Prompt-level instructions do not reliably restrict them, and a compromised or confused agent can read, move or destroy data across tools. Agent Boundary aims to enforce limits outside the model, in deterministic code, and to leave evidence that a third party can check.

## Planned capabilities

| # | Module | State |
|---|--------|-------|
| 1 | Universal AI Agent and MCP Gateway | planned |
| 2 | Task-Bound Authorization Engine | planned |
| 3 | Visual Policy Studio | planned |
| 4 | Runtime Guardrail Engine | planned |
| 5 | Cross-Tool Data Lineage | planned |
| 6 | Human Authorization Center | planned |
| 7 | Isolated Execution Environment | planned |
| 8 | Real-Time Command Center | planned |
| 9 | Boundary Verification Laboratory | planned |
| 10 | Execution Replay and Policy Time Machine | planned |
| 11 | Cryptographic Evidence Vault | planned |
| 12 | Restricted AI Security Analyst | planned |

Delivery order: one working end-to-end path first (agent, gateway, task grant, policy decision, upstream tool, event stream, evidence record, command center), then the remaining modules. See [`.kiro/steering/product.md`](.kiro/steering/product.md).

## Principles

- Deny by default, fail closed.
- Policy decisions are deterministic; an LLM never makes the allow/deny decision.
- No simulated results presented as real. Fixtures are labeled, and decisions in them are computed by the real code.
- Claims are limited to what is tested. Lineage covers only data observable at the gateway.

## Proposed stack (not installed)

Python, FastAPI, PostgreSQL, the official MCP SDK, Redis Streams, and OPA/Rego on the backend. Next.js, TypeScript, Three.js with custom shaders, React Flow and Monaco on the frontend. Details and open decisions are in [`.kiro/steering/tech.md`](.kiro/steering/tech.md) and [`docs/adr/`](docs/adr/).

## Repository map

| Path | Content |
|------|---------|
| `.kiro/steering/` | Persistent engineering rules for AI-assisted and human contributors |
| `.kiro/specs/` | Per-module requirements, design and tasks (to be written and reviewed first) |
| `docs/architecture/` | Architecture and environment baseline |
| `docs/adr/` | Architecture decision records |
| `docs/security/` | Trust model, threat modeling approach, limitations |
| `docs/ai-assisted-development.md` | How AI is used in this project |

## Getting started

Requirements: Docker with Compose, and [uv](https://docs.astral.sh/uv/) for host-side tools.

```sh
./infra/dev-up.sh                      # generates throwaway secrets in .docker-data/, builds, starts the stack
docker compose --env-file .docker-data/env -f infra/compose.yaml exec -T api cat /data/credentials.tsv > .docker-data/credentials.tsv
uv sync --all-packages --locked
uv run python tools/live_verify.py --credentials .docker-data/credentials.tsv \
    --report live-report.md --json-report live-report.json   # preflight, idempotent, PASS/FAIL/SKIPPED/BLOCKED
```

WSL notes, statuses and credential rotation: [`docs/operations/live-verification.md`](docs/operations/live-verification.md), [`docs/operations/credentials.md`](docs/operations/credentials.md).

Run the test suite (needs PostgreSQL 16; the URL below is an example):

```sh
export AB_TEST_DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@127.0.0.1:5432/DBNAME
uv sync --all-packages --locked && uv run pytest
```

Connect any MCP client to `http://127.0.0.1:8000/mcp` with `Authorization: Bearer <task token>`; tokens are issued by `POST /v1/tasks`. `tools/ab-agent/ab_agent.py` is a small harness client. Verify an exported bundle offline with `ab-verify bundle.zip --trusted-key <hex public key>`.

Web app (Node 22, pnpm 10), with the stack above running:

```sh
pnpm install && pnpm --filter @agent-boundary/web build
cd apps/web && API_URL=http://127.0.0.1:8000 pnpm exec next start -p 3000   # then open http://127.0.0.1:3000
```

These commands were executed in CI on GitHub-hosted runners. They have not been run on a developer workstation by the authoring agent.

## Contributing and security

See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`SECURITY.md`](SECURITY.md).

## AI-assisted development

This project is built with an AI coding agent (Kiro). Commits carry an `Assisted-by` trailer. See [`docs/ai-assisted-development.md`](docs/ai-assisted-development.md).

## License

No license has been selected. Until one is added, all rights are reserved by the repository owner.
