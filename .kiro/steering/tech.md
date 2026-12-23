---
inclusion: always
---

# Technology

Parts of the stack below are installed; the rest is still a proposal. Each component is adopted only when a spec needs it, after its compatibility is verified and the choice is recorded in an ADR (`docs/adr/`) or in `docs/engineering/web-dependencies.md`. Do not add dependencies speculatively. Dependency manifests and lockfiles are changed only by the shared-infrastructure owner (see `docs/engineering/parallel-development.md`).

## Installed (versions from `uv.lock` and `pnpm-lock.yaml`)

- Backend: Python 3.12 (CI and container), FastAPI, Pydantic v2, SQLAlchemy 2 async with asyncpg, Alembic, PostgreSQL 16, the official MCP Python SDK 2.x, `cryptography` (Ed25519), `jcs` (RFC 8785), argon2-cffi, jsonschema, prometheus-client. Policy evaluation is an in-process deterministic evaluator (ADR 0003), not OPA. Event fan-out is PostgreSQL LISTEN/NOTIFY with Server-Sent Events, not Redis.
- Frontend: Next.js 16, React 19, TypeScript 5.9, TanStack Query 5, React Flow (`@xyflow/react`) with elkjs, three with React Three Fiber, Monaco (`monaco-editor` 0.58.0 self-hosted, `@monaco-editor/react` 4.7.0), fflate. Styling is plain CSS with design tokens (no Tailwind, Radix or shadcn/ui). Charts are native SVG.
- Testing: pytest, Hypothesis, Vitest, Playwright with axe.
- Not installed: Redis, OPA/Rego, Celery, Keycloak, Tailwind, Radix, shadcn/ui, Zustand, ECharts, D3, GSAP, Lenis, OpenTelemetry, S3 storage.

The baseline and proposal sections below are kept as the historical record of Phase 001.

## Verified environment baseline (Phase 001, sandbox)

| Item | Result |
|------|--------|
| OS | Amazon Linux 2023, x86_64 |
| Node / npm / pnpm | v24.24.0 / 11.4.2 / 12.28.0 |
| Python / pip / uv | 3.11.15 / 26.3.1 / 0.13.13 |
| git / gh / make / curl | 2.50.1 / 2.95.0 / 4.3 / 8.21.0 |
| Docker | CLI present, daemon unusable (read-only `/var/lib/containers`) |
| psql, redis-server, opa, openssl, poetry | not installed |
| PyPI and npm registries | HTTP 403 via sandbox proxy, so dependencies cannot be installed here |

Consequences: nothing that needs a package install, PostgreSQL, Redis, OPA or containers can be verified in this sandbox until access is granted. Never report such a check as passed. State "not run: <reason>" instead.

Exact dependency versions are **unverified**. Pin them (lockfiles committed) only after resolving them against the real registries.

## Proposed stack

### Backend (Python 3.11+, FastAPI)
- FastAPI + Pydantic v2 for the HTTP/WebSocket API and boundary validation.
- SQLAlchemy 2.x + Alembic + PostgreSQL. Versioned migrations only; no `create_all` outside tests.
- Official MCP Python SDK for MCP client/server behavior. Do not hand-roll protocol framing.
- Policy: OPA/Rego is the leading candidate, with an in-process deterministic evaluator as the alternative. Decide by ADR. Whichever is chosen must be pure, versioned, and replayable from stored inputs.
- Redis Streams for event fan-out; WebSockets/SSE for UI delivery.
- Celery only if a spec shows work that outlives a request and cannot be handled by the Redis Streams consumers. Justify in an ADR.
- Keycloak/OIDC only where operator authentication needs it. A simpler dev auth mode must never ship as a default in non-dev config.

### Frontend (TypeScript, Next.js App Router)
- React, Tailwind CSS, Radix UI, shadcn/ui for the accessible component base.
- Three.js + React Three Fiber, custom GLSL shaders, GSAP + ScrollTrigger, Lenis for the cinematic landing narrative.
- React Flow + ELK.js for execution and policy graphs. ECharts and D3 for charts.
- Monaco Editor for policy/Rego editing.
- TanStack Query for server state, Zustand for client state.

### Security and infrastructure
- `cryptography` (or PyNaCl) for Ed25519; `hashlib` SHA-256. No custom crypto.
- Canonical serialization of signed payloads (RFC 8785 JCS or equivalent), specified in the evidence ADR.
- S3-compatible object storage for evidence artifacts.
- Docker Compose for local integration; OpenTelemetry, Prometheus; GitHub Actions for CI.

### Testing
- Pytest, Hypothesis, Vitest, Playwright. See `testing-strategy.md`.

## Selection criteria

Prefer the standard library or an established, maintained library over custom code. For each new dependency record: why needed, alternatives considered, license, maintenance status, and security posture. Do not choose a project license (pending user approval).

## Tooling decisions to settle before Phase 002

- Python dependency manager (`uv` is installed and is the default candidate).
- JS package manager (`pnpm` is installed and is the default candidate).
- Registry access for installs, and a runnable container runtime plus PostgreSQL/Redis for integration tests.
