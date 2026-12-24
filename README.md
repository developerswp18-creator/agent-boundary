# Agent Boundary

An execution control plane for autonomous AI agents. Every tool call an agent makes passes one MCP gateway, where deterministic code (never a model) decides allow, deny or hold for a human, inside a task-scoped grant. Every decision becomes evidence in a hash-chained, Ed25519-signed ledger that anyone can verify offline.

## Judge quick-start: run it locally in about 3 minutes

**Prerequisites:** Git and Docker with Compose v2. For the web app, either Node.js 22 with pnpm 10 (`corepack enable` provides it), or Docker alone. No model key is needed; the AI agent and analyst pages show a configuration-required state without one.

**Step 1: clone and start the backend and PostgreSQL**

```bash
git clone https://github.com/developerswp18-creator/agent-boundary.git
cd agent-boundary
./infra/dev-up.sh
```

On first run `dev-up.sh` generates throwaway database secrets in `.docker-data/env`, builds the images and waits until the stack is healthy. The API listens on `http://127.0.0.1:8000`.

**Step 2: start the web app on http://localhost:3000**

Using Docker, with no local Node install:

```bash
docker run --rm -it --network host -v "$PWD:/app" -w /app/apps/web node:22-slim \
  bash -c "corepack enable && pnpm install && pnpm build && pnpm start"
```

Or with local pnpm:

```bash
cd apps/web && pnpm install && pnpm build && pnpm start
```

The web app proxies `/v1` to `http://127.0.0.1:8000`, so it must reach the API on the host. `--network host` does that on Linux and WSL; on Docker Desktop for macOS or Windows, enable host networking in Docker Desktop settings or use the local pnpm option. The Docker option runs as root, so `node_modules` and `.next` in your checkout will be owned by root.

**Step 3: get the generated login passwords**

The API container creates one `dev-*` operator per role with fresh random passwords on first start and writes them inside the container to `/data/credentials.tsv`. Copy them out, then read them:

```bash
docker compose --env-file .docker-data/env -f infra/compose.yaml exec -T api cat /data/credentials.tsv > .docker-data/credentials.tsv
cat .docker-data/credentials.tsv
```

Fallback: `docker exec agent-boundary-api-1 cat /data/credentials.tsv`. The file is tab-separated `username<TAB>password`. `.docker-data/` is gitignored; never commit it. Sign in at http://localhost:3000/login.

| Account | Role | What to try |
|---------|------|-------------|
| `dev-admin` | admin | Everything an admin sees: upstream registry, topology, health and alerts, evidence export, all agent runs and investigations |
| `dev-author` | policy author | **Policy Studio**: edit a policy in the Monaco editor, validate it, save test cases and run them |
| `dev-publisher` | policy publisher | **Policy Studio**: publish and activate a policy version |
| `dev-issuer` | task issuer | **Tasks**: issue a task with a grant; **AI agent**: start a run on your task (needs a configured model, otherwise shows what is missing) |
| `dev-approver` | approver | **Approvals**: approve or reject held calls bound to their exact arguments (you cannot approve your own task) |
| `dev-auditor` | auditor | **Evidence**: export a signed bundle and check it offline at `/app/evidence/verify`, or with `uv run ab-verify bundle.zip --trusted-key <hex public key>` |

To fill the dashboards with real calls through the gateway (allowed, denied, approval and revocation flows), run the live verification from [Getting started](#getting-started). To try the real AI agent and analyst, follow [Optional: the real model](#optional-the-real-model-agent-and-analyst).

## Why

Autonomous agents call tools with real side effects. A prompt is advice to a model, and a standing role is wider than any single task, so neither stops an injected or confused agent. Agent Boundary enforces limits outside the model, deny by default, and leaves evidence a third party can check without trusting the operator.

## What it does

- **Governed MCP gateway.** Official MCP SDK over Streamable HTTP. Per-request task tokens, pinned tool schemas with drift quarantine, a fail-closed call pipeline. Real filesystem and PostgreSQL upstreams over labeled synthetic fixtures.
- **Task-scoped authority.** Grants name tools, argument limits and a call budget; they expire, can be revoked, and cannot exceed the active policy.
- **Deterministic policy engine and guardrails.** Versioned policies compiled to an IR and evaluated in process. Path and table guards, data labels, post-execution redaction and withholding. A Policy Studio with a schema-aware Monaco editor, a visual composer and saved policy tests.
- **Human-in-the-loop approvals.** A held call is bound to its exact normalized arguments, decided by a different operator, executed at most once, and re-checked against the task and policy.
- **Real AI agent, governed.** An OpenAI-compatible provider adapter (GroqCloud `openai/gpt-oss-120b` by default) drives a tool-calling agent that acts only as an MCP client of the gateway. Off until the owner configures it.
- **Restricted AI security analyst.** Answers questions about recorded executions with read-only evidence tools under its own grant (one task, one snapshot), through the same gateway. Every citation is validated against the ledger; output is labeled "AI-generated analysis. Non-authoritative."
- **Tamper-evident evidence.** RFC 8785 canonical events in a SHA-256 hash chain with Ed25519-signed checkpoints, exportable bundles, the standalone `ab-verify` CLI, and offline in-browser verification at `/app/evidence/verify` (no upload). A second-language (TypeScript) verifier agrees with the Python reference on 82 shared vectors.
- **Command center.** Live SSE timeline with cursor resume, overview with time ranges and accessible charts, call detail with the decision explanation, topology, health and alerts, OpenTelemetry spans and Prometheus metrics.

## Status

Verified on `develop` by the `ci`, `web`, `compose-integration`, `live-verification` and `docs` GitHub Actions workflows. Merge of PR #8 at `bf51cf7`: [ci 51594658866](https://github.com/developerswp18-creator/agent-boundary/actions/runs/51594658866) 635 Python tests passed; [web 51594658849](https://github.com/developerswp18-creator/agent-boundary/actions/runs/51594658849) 323 web unit tests and 83 Playwright tests passed, and the verifier agreement check reported 82 vectors, 83 checks (81 same result, 1 documented difference: `zip-bzip2`, unsupported in the browser). Spec tasks: 161 of 210 done (`python scripts/task_status.py`); the open ones are mostly the replay and verification lab drafts.

**Live runs with a real model (2026-12-24, owner's WSL Compose stack):** core gateway and ledger run `4c9fbb26`, PASS 19 of 19; real GroqCloud `openai/gpt-oss-120b` agent and analyst run `celeb26f` (ID as reported), PASS 31, FAIL 4, using 19 of 42 allowed model requests. The four failures were one model-generated tool argument error, one unstructured analyst reply and two free-tier `rate_limited` responses; no security control failed and no canary leaked. Live-model acceptance (AG-12, T-AN-09) is still open. Record: [`docs/engineering/live-runs/2026-12-24-groq-live-verification.md`](docs/engineering/live-runs/2026-12-24-groq-live-verification.md).

Not built: cross-tool data lineage (05), isolated execution (07), the verification laboratory (09) and execution replay (10); replay and lab are specified as drafts. Limits: [`docs/security/implemented-controls.md`](docs/security/implemented-controls.md).

## Capabilities

State per module, mirrored from [`docs/product/capability-status.json`](docs/product/capability-status.json) (the file the landing page reads):

| # | Module | State |
|---|--------|-------|
| 1 | Universal AI Agent and MCP Gateway | backend verified |
| 2 | Task-Bound Authorization Engine | backend verified |
| 3 | Visual Policy Studio | in progress |
| 4 | Runtime Guardrail Engine | backend verified |
| 5 | Cross-Tool Data Lineage | planned |
| 6 | Human Authorization Center | backend verified |
| 7 | Isolated Execution Environment | planned |
| 8 | Real-Time Command Center | in progress |
| 9 | Boundary Verification Laboratory | planned |
| 10 | Execution Replay and Policy Time Machine | planned |
| 11 | Cryptographic Evidence Vault | backend verified |
| 12 | Restricted AI Security Analyst | planned (implemented behind configuration and CI-tested with a scripted model; the status value is pinned until the story track updates its test) |

## Principles

- Deny by default, fail closed.
- Policy decisions are deterministic; an LLM never makes the allow/deny decision.
- No simulated results presented as real. Fixtures are labeled, and decisions in them are computed by the real code.
- Claims are limited to what is tested. Lineage covers only data observable at the gateway.

## Stack

Python 3.12, FastAPI, SQLAlchemy and Alembic on PostgreSQL 16, the official MCP SDK, an in-process deterministic policy evaluator (ADR 0003), PostgreSQL LISTEN/NOTIFY with Server-Sent Events, OpenTelemetry and Prometheus; httpx for the model provider adapter. Next.js 16, React 19, TypeScript, TanStack Query, React Flow with ELK, three with React Three Fiber, self-hosted Monaco, fflate and native WebCrypto. Not used: Redis, OPA/Rego, Tailwind, chart libraries. Details: [`.kiro/steering/tech.md`](.kiro/steering/tech.md) and [`docs/adr/`](docs/adr/).

## Repository map

| Path | Content |
|------|---------|
| `.kiro/steering/` | Persistent engineering rules for AI-assisted and human contributors |
| `.kiro/specs/` | Per-module requirements, design and tasks |
| `apps/api/`, `apps/upstreams/`, `apps/web/` | API and gateway, fixture MCP upstreams, web app |
| `packages/verifier/` | Standalone offline evidence verifier (`ab-verify`) |
| `tools/`, `infra/`, `scripts/` | Live verification and harness agent, Compose stack, repository checks |
| `docs/engineering/parallel-development.md` | Contracts and file ownership for parallel work |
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

Web app (Node 22, pnpm 10), with the stack above running:

```sh
pnpm install && pnpm --filter @agent-boundary/web build
cd apps/web && API_URL=http://127.0.0.1:8000 pnpm exec next start -p 3000   # then open http://127.0.0.1:3000
```

Sign in with a `dev-*` operator from `.docker-data/credentials.tsv`. WSL notes and credential rotation: [`docs/operations/live-verification.md`](docs/operations/live-verification.md), [`docs/operations/credentials.md`](docs/operations/credentials.md).

### Verify evidence yourself

Export a bundle (Evidence page, or `POST /v1/evidence/exports` as an auditor or admin), then check it offline with a public key you obtained out of band:

```sh
uv run ab-verify bundle.zip --trusted-key <hex Ed25519 public key>          # human-readable report
uv run ab-verify bundle.zip --trusted-key <hex Ed25519 public key> --json   # machine-readable
```

Without `--trusted-key` the result is integrity only. The same check runs in the browser at `/app/evidence/verify`, offline; a key copied from this service is not independent. Guide: [`docs/verification-reports/2026-12-24-evidence-verification-guide.md`](docs/verification-reports/2026-12-24-evidence-verification-guide.md).

### Optional: the real model (agent and analyst)

Off by default; no model request is made without owner configuration, and keys are never committed or entered in the browser. Configure GroqCloud with the key as a Docker secret ([`docs/engineering/security-analyst.md`](docs/engineering/security-analyst.md) section 5), then run the budgeted live check (at most 42 model requests):

```sh
uv run python tools/agent_live_verify.py --credentials .docker-data/credentials.tsv \
  --report .cache/agent-live-report.md --json-report .cache/agent-live-report.json \
  --max-model-requests-per-run 6 --max-tool-calls-per-run 4 --max-total-model-requests 42
```

### Tests

```sh
export AB_TEST_DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@127.0.0.1:5432/DBNAME   # PostgreSQL 16; example URL
uv sync --all-packages --locked && uv run pytest
pnpm --filter @agent-boundary/web test
```

Connect any MCP client to `http://127.0.0.1:8000/mcp` with `Authorization: Bearer <task token>`; tokens are issued by `POST /v1/tasks`. `tools/ab-agent/ab_agent.py` is a small harness client.

## Contributing and security

See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`SECURITY.md`](SECURITY.md).

## AI tooling disclosure

AI coding and engineering assistants were used during development: **Kiro**, **ChatGPT / Codex** and **Google Gemini**. They were used for architectural planning, code drafting, test generation, documentation and technical review. Commits written with an AI agent carry an `Assisted-by` trailer.

The human team, Hamza Azam, Atiya and Gulshair, verified and integrated the following:

- architectural decisions;
- security invariants;
- database privilege boundaries;
- live verification runs;
- final code reviews.

AI output was accepted only after it passed the repository's automated tests and checks and human review. Details: [`docs/ai-assisted-development.md`](docs/ai-assisted-development.md).

## License

No license has been selected. Until one is added, all rights are reserved by the repository owner.
