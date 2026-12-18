---
inclusion: always
---

# Repository Structure

Monorepo. Directories below are the **target** layout. Create a directory only when it gets real content in the same change; do not commit empty scaffolding.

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
