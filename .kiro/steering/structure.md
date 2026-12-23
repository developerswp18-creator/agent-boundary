---
inclusion: always
---

# Repository Structure

Monorepo. Directories below are the Phase 001 **target** layout. Create a directory only when it gets real content in the same change; do not commit empty scaffolding. Exception: the parallel-development extension points (`apps/api/src/agent_boundary/api/routers/*.py`, `apps/web/src/features/*/nav.ts` and `*.css`) exist empty on purpose so each area owns its file before it has content.

Actual layout differences (Phase 005.1): there is no `events/` package (events are written by `persistence/ledger.py` and streamed by `api/stream.py`), no `packages/contracts/` (shared web types are in `apps/web/src/lib/api.ts`; the policy schema is served by `GET /v1/policies/schema`), no `policies/` bundles (the active policy is a versioned document in the database), no Redis. Additional real directories: `apps/upstreams/` (fixture MCP servers), `packages/verifier/` (standalone `ab-verify`), `tools/` (live verification, harness agent), `apps/web/src/features/<area>/` (per-owner code and styles).

```
agent-boundary/
├── apps/
│   ├── api/                 # FastAPI service (Python)
│   │   ├── src/agent_boundary/
│   │   │   ├── api/         # routers, request/response schemas (trust boundary)
│   │   │   ├── domain/      # pure domain models, state machines, no I/O
│   │   │   ├── services/    # use cases, transactions
│   │   │   ├── policy/      # decision engine adapter, policy bundles
│   │   │   ├── gateway/     # MCP gateway, upstream connectors
│   │   │   ├── evidence/    # hashing, signing, verification
│   │   │   ├── events/      # event schema, Redis Streams
│   │   │   ├── persistence/ # SQLAlchemy models, repositories
│   │   │   └── observability/
│   │   ├── migrations/      # Alembic versions
│   │   └── tests/           # unit/, integration/, property/, security/
│   └── web/                 # Next.js app (TypeScript)
│       ├── src/app/         # routes
│       ├── src/components/  # ui/ (primitives), scene/ (WebGL), features/
│       ├── src/lib/         # api client, event client, utils
│       ├── src/shaders/     # GLSL
│       └── tests/           # unit (Vitest), e2e (Playwright)
├── packages/
│   └── contracts/           # API/event schemas shared by api and web (generated from source of truth)
├── policies/                # Rego/policy bundles and their tests
├── infra/                   # docker-compose, Dockerfiles, OTel/Prometheus config
├── docs/
│   ├── architecture/
│   ├── adr/
│   └── security/
├── .kiro/
│   ├── steering/            # persistent project rules (this directory)
│   └── specs/<slug>/        # requirements.md, design.md, tasks.md per module
└── .github/workflows/
```

## Layering rules

- `domain/` imports nothing from `api/`, `persistence/`, or frameworks. It holds state machines and invariants.
- `api/` validates and translates; it contains no business rules.
- All policy and authorization decisions go through one decision interface. No inline `if user.is_admin` shortcuts.
- The gateway is the only code path that holds upstream tool credentials.
- Frontend never talks to upstream tools or the database. It uses only the API and the event stream.
- Shared contracts have one source of truth. Generate the other side; do not hand-copy types.

## Naming

- Python: `snake_case` modules, `PascalCase` classes. TypeScript: `kebab-case` files, `PascalCase` components.
- Spec slugs are the ones listed in `product.md`.
- Migrations: one logical change each, descriptive message, reversible where feasible.
- ADRs: `docs/adr/NNNN-short-title.md`, never renumbered.
