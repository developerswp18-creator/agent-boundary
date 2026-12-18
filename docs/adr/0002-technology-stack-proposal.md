# 0002. Technology stack

- Status: accepted (revised from "proposed" after CI verification and review)
- Date: 2026-12-18

## Context

The brief proposed a broad stack. The sandbox cannot reach PyPI or npm (network mode `INTEGRATIONS_ONLY`, Squid `ERR_ACCESS_DENIED`), so compatibility was verified in GitHub Actions with `infra/probes/` (workflow `dependency-probe`, run on commit `2babf23`).

## What this ADR decides beyond package managers

The original draft contained architectural decisions, not only tooling choices. They are now explicit:

| Decision | Implication |
|----------|-------------|
| Package managers: `uv` (Python), `pnpm` (JS/TS) | Lockfiles `uv.lock` and `pnpm-lock.yaml` are committed. CI uses `astral-sh/setup-uv` and `pnpm/action-setup`. |
| Adopt a core set now, defer the rest | Deferred components (OPA, Redis, Celery, Keycloak, S3) have no code or compose service until a spec needs them. See ADR 0005. |
| FastAPI + SQLAlchemy + Alembic + PostgreSQL as the persistence/API base | Async SQLAlchemy over asyncpg; migrations are the only schema path. |
| Official MCP SDK is the only MCP protocol implementation | Target major version is decided below. |
| Next.js App Router + React as the frontend base | Server and client components share one app. |
| Policy engine, evidence format and slice topology | Moved out to ADRs 0003, 0004, 0005 because they are product architecture. |

## Verified in CI (2026-12-18)

All of the following were resolved from the real registries and installed together. `uv pip check` passed. Peer-dependency conflicts were not reported by pnpm on Node 22 and 24.

| Area | Resolved versions |
|------|-------------------|
| Python runtimes | 3.11.18, 3.12.3 |
| Backend | fastapi 0.168.3, pydantic 2.14.4, sqlalchemy 2.1.10, alembic 1.20.1, asyncpg 0.32.0, cryptography 51.0.1, jcs 0.3.0 |
| MCP SDK | mcp 2.3.0 (3.11, 3.12) and mcp 1.30.0 (3.12) both passed the stdio list-tools and call-tool checks |
| Database | PostgreSQL 16.16 via SQLAlchemy async (create temp table, parameterized insert/select) |
| Policy tooling | OPA 1.23.3 evaluated a Rego allow/deny policy (kept for P1 differential testing only) |
| Frontend | next 16.5.3, react 19.3.1, three 0.187.0, @react-three/fiber 9.8.2, @react-three/drei 10.7.9, gsap 3.15.1, lenis 1.3.31, @xyflow/react 13.1.0, elkjs 0.12.2, echarts 6.1.0, d3 7.9.2, @monaco-editor/react 4.7.0, @tanstack/react-query 5.108.8, zustand 5.1.0, tailwindcss 4.3.5, typescript 7.1.2, vitest 5.1.2, @playwright/test 1.66.1 |
| Node runtimes | 22 and 24 (pnpm 10.34.10 in CI) |

Not verified: runtime behavior of any frontend library in a browser, WebGL performance, Next.js build of an actual app, `pnpm audit` reported "2 vulnerabilities found" in the probe and has not been triaged, and these versions are unpinned until lockfiles exist.

`pip-audit` reported no known vulnerabilities for the resolved Python set at that time.

## MCP SDK major version

Decision: target **mcp 2.x**. It is the current major. It passed the stdio probe on both Python versions. It exposes a low-level `Server` with `add_request_handler`, a `streamable_http_app` factory with `stateless_http`, `token_verifier` and `max_request_body_size` options, and an `on_list_tools` constructor callback (observed in the signature). mcp 1.x remains a fallback because it passed too. The v2 renames (for example `FastMCP` to `MCPServer`, `isError` to `is_error`) were observed at runtime.

Open item: the exact v2 interception hook for `tools/call` was not visible in the truncated signature. Task T-GW-01 in the gateway spec verifies it with a real client before design work builds on it. If v2 cannot intercept as needed, fall back to mcp 1.x by a new ADR.

## Deferred components

OPA/Rego (ADR 0003), Redis Streams, Celery, Keycloak/OIDC, S3-compatible storage (ADR 0005). Each needs its own ADR before adoption.

## Consequences

- Python floor is 3.11. Node floor is 22.
- Exact versions are pinned only when lockfiles are committed in the scaffold milestone.
- `pnpm audit` findings must be triaged before the frontend scaffold merges.

## Update: MCP SDK 2.x interception verified (task T-GW-01)

Verified in CI with the real SDK (mcp 2.3.0): the low-level `Server` accepts `on_list_tools` and `on_call_tool` constructor callbacks receiving `(ServerRequestContext, params)`. `ServerRequestContext.request` carries the HTTP request, so an ASGI wrapper can authenticate each request and pass the task through the ASGI scope. `streamable_http_app(stateless_http=True, max_request_body_size=..., transport_security=...)` works with per-request authentication and with tool errors returned as results. The client side uses `streamable_http_client(url, http_client=httpx2.AsyncClient(headers=...))`. The 1.x fallback is not needed. Spike sources: `infra/probes/python/spike_*.py`. The gateway is covered by integration tests that use the real SDK client against the real server on a socket.
