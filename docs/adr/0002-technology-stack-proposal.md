# 0002. Technology stack proposal

- Status: proposed
- Date: 2026-12-18

## Context

The brief proposes a broad stack. The sandbox cannot reach PyPI or npm, so no version or compatibility has been verified. Installing everything up front would add unjustified attack surface and maintenance cost.

## Options considered

| Option | Correctness | Simplicity | Reversibility | Consistency | Notes |
|--------|-------------|------------|---------------|-------------|-------|
| Adopt the full list immediately | Unverified | Low | Medium | High | Rejected: unjustified dependencies |
| Adopt a core, add the rest per spec with ADR | Verifiable per step | Medium | High | High | Proposed |
| Minimal custom stack | Reinvents protocols | Low | Low | Low | Rejected: violates "use official SDK" |

## Decision (proposed)

Core, adopted in the first implementation phase once registries are reachable: FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL, official MCP SDK, `cryptography`, Pytest, Hypothesis, Next.js, TypeScript, Tailwind, Vitest, Playwright.

Deferred until a spec needs them, each with a justification: OPA/Rego (versus in-process evaluator), Redis Streams, Celery, Keycloak/OIDC, S3-compatible storage, OpenTelemetry and Prometheus wiring, React Three Fiber, GSAP, Lenis, React Flow, ELK.js, ECharts, D3, Monaco.

Package managers: `uv` (Python) and `pnpm` (JS) as default candidates because they are installed.

## Consequences

- Exact versions are pinned and lockfiles committed only after resolution from real registries.
- Celery in particular needs a demonstrated need beyond Redis Streams consumers.
- This ADR moves to accepted after the user reviews it and compatibility is verified.
