# Implementation Roadmap

Ordering principle: build the pure, testable core first, then persistence, then the protocol layer, then the UI, so that each step can be verified in CI before the next depends on it. Local verification is limited (no registry access, no containers in the authoring sandbox), so **GitHub Actions is the verification environment of record** and every milestone ends with a green CI run on its commit.

## Dependency graph

```mermaid
flowchart TD
    M2[M2 Scaffold, CI, compose, baseline migration]
    M3a[M3a Canonical JSON, hash chain, signing, verifier CLI]
    M3b[M3b Policy IR, compiler, evaluator, state machines]
    M4[M4 Persistence: events, ledger appender, outbox]
    M5[M5 Operators, roles, tasks, grants, tokens]
    M6[M6 Gateway, upstream servers, registry, call pipeline]
    M7[M7 Approvals]
    M8[M8 Evidence export and verification end to end]
    M9[M9 Event stream and command center]
    M10[M10 Policy studio: API, JSON editor, then visual composer]
    M11[M11 Narrative site]
    P1a[P1 Lineage]
    P1b[P1 Isolation]
    P1c[P1 Full evidence vault]
    P1d[P1 Verification lab]
    P1e[P1 Replay]
    P2[P2 Restricted AI analyst]

    M2 --> M3a
    M2 --> M3b
    M3a --> M4
    M3b --> M4
    M4 --> M5
    M3b --> M5
    M5 --> M6
    M6 --> M7
    M6 --> M8
    M3a --> M8
    M7 --> M8
    M6 --> M9
    M4 --> M9
    M3b --> M10
    M5 --> M10
    M2 --> M11
    M8 --> P1c
    M6 --> P1a
    M6 --> P1b
    M8 --> P1d
    M10 --> P1d
    M8 --> P1e
    M10 --> P1e
    P1c --> P2
    M6 --> P2
```

M3a and M3b can proceed in parallel. M11 depends only on the scaffold and design system, so it is a parallel track and must not delay the slice.

## Milestones, exit criteria and verification

| Milestone | Scope | Exit criteria (all checked in CI) | Criteria covered |
|-----------|-------|-----------------------------------|------------------|
| **M2** Scaffold | uv and pnpm workspaces, lockfiles, ruff, mypy, pytest, Vitest, `infra/compose.yaml` (PostgreSQL), Alembic baseline, CI workflow, `pnpm audit` triage | CI green on lint, type check, empty test suites, compose health check | none (enabler) |
| **M3a** Evidence core | JCS wrapper, event envelope, hash chain, checkpoint signing, standalone `verifier` package, export bundle format | Unit and property tests, RFC 8785 vectors, tamper corpus against the verifier | EV-01, EV-02, EV-04 (offline part), EV-08, EV-10 |
| **M3b** Policy core | Policy models, validator, compiler, evaluator, resource guards, state machines | Property tests for determinism, deny-overrides, default deny, compile determinism, transition tables | GR-01..GR-06, GR-10, PS-01, PS-02, AZ-06 |
| **M4** Persistence | Migrations for events, ledger, checkpoints, triggers, outbox. Ledger appender with advisory lock | Integration tests on PostgreSQL 16: concurrency, UPDATE/DELETE denied, atomicity | EV-05, EV-06, EV-09 |
| **M5** Authorization | Operators, sessions, roles, tasks, grants, tokens, budgets, idempotency | Integration and security tests | AZ-01..AZ-05, AZ-07..AZ-10, CC-05 (API part) |
| **M6** Gateway | MCP agent-facing server, upstream client, project-owned filesystem and PostgreSQL upstreams, registry, drift quarantine, call pipeline, post-checks, crash recovery | Integration tests with the real SDK client and servers; first run of E2E-01, E2E-02, E2E-06 | GW-01..GW-12, GR-07, GR-08, GR-11, E2E-01, E2E-02, E2E-06 |
| **M7** Approvals | Approval model, binding, consumption, expiry, roles | Integration and race tests | HA-01..HA-08, HA-10, E2E-03 |
| **M8** Evidence e2e | Export endpoint, CLI wiring, tamper e2e | E2E-04 in CI; live procedure V-01, V-13 executed and reported | EV-03, EV-11, E2E-04 |
| **M9** Command center | SSE stream, summary endpoints, health, alerts, UI shell, timeline, call detail, tasks, approvals, evidence views | Playwright e2e, axe, UI vs API set equality | CC-01..CC-10, E2E-05, HA-09 |
| **M10** Policy studio | Version and activation API, conflict analyzer, test runner, Monaco editor, then React Flow composer | API integration tests, round-trip test | PS-03..PS-08 |
| **M11** Narrative | Next.js route, shared WebGL scene, shaders, scroll choreography, reduced-motion and fallback paths | Playwright, frame-time measurement report | NR-01..NR-06 |
| **P1** | Lineage, isolation, key rotation and richer exports, verification lab, replay | As in their criteria | LN, IS, EV-07, VL, RP |
| **P2** | Restricted AI analyst (needs approval for model credentials) | As in AN criteria | AN |

Each milestone is delivered on its own feature branch with atomic commits, merged to `develop` non-squash after a green CI run. Branch names: `feat/scaffold`, `feat/evidence-core`, `feat/policy-core`, and so on.

## Risks and mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| MCP SDK v2 interception hook differs from assumption | Gateway design changes | T-GW-01 spike first, with fallback to mcp 1.x by ADR |
| Ledger serialization limits throughput | Slow under load | Measure in M4 (NF-04). Batch checkpoints. Document limit |
| No local installs or containers in authoring sandbox | Slower feedback | CI as verification of record. Keep pure cores testable with only the language runtime |
| WebGL performance varies by device | Poor experience on low-end hardware | Adaptive quality, static fallback, measured budgets (NR-05) |
| `pnpm audit` reported 2 findings in the probe | Possible vulnerable frontend dependency | Triage in M2 before app code lands |
| Scope creep into P1 before the slice works | Unverified breadth | Roadmap order enforced. P1 starts only after E2E-01..E2E-06 pass |

## Environment blockers

| Blocker | State | Plan |
|---------|-------|------|
| Registries unreachable from authoring sandbox (network mode `INTEGRATIONS_ONLY`) | Persistent | Use CI. Not bypassed |
| Container runtime unusable in authoring sandbox | Persistent | CI service containers and compose in CI |
| LLM provider for module 12 | Needs credentials and possibly cost | Request approval at P2 |
| License | Not selected | Owner decision |
