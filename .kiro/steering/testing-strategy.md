---
inclusion: fileMatch
fileMatchPattern: ["**/tests/**", "**/*.test.ts", "**/*.test.tsx", "**/*.spec.ts", "**/test_*.py", "**/*_test.py", "**/conftest.py", "playwright.config.*", "vitest.config.*", "pytest.ini", ".github/workflows/**"]
---

# Testing Strategy

Tests prove behavior. A test that cannot fail is a defect. Never weaken, skip, or delete a test to get green; fix the cause or report the failure.

## Layers

| Layer | Tooling | Scope |
|-------|---------|-------|
| Unit | Pytest, Vitest | Domain logic, state machines, schema validation, pure functions |
| Property | Hypothesis | Policy evaluation determinism, canonical encoding round-trips, state-machine transition invariants, parser robustness |
| Integration | Pytest + real PostgreSQL/Redis (containers or CI services) | Repositories, migrations up/down, transactions, outbox, event streams, real MCP SDK client/server |
| Security | Pytest | Deny-by-default, bypass attempts, authz on every endpoint, injection, fail-closed on dependency failure, evidence tamper detection |
| Contract | Schema checks | API and event schemas match generated frontend types |
| Frontend unit | Vitest + Testing Library | Components, hooks, stores, API client behavior |
| End-to-end | Playwright | Real browser against the real API and database: golden paths, keyboard navigation, reduced motion |
| Accessibility | axe via Playwright | No serious violations on core screens |
| Performance | Playwright / measured budgets | Frame time and bundle budgets for WebGL scenes, measured and reported with the method |

## Rules

1. **Real implementations.** Integration and e2e tests use real services, not mocks of the code under test. Mock only external systems outside the project's control, and name them as such.
2. **Fixtures are labeled.** Put fixtures in `tests/fixtures/` with a header stating they are test inputs. Expected outcomes come from assertions on real output, not from fixture-embedded results.
3. **Every security invariant has a negative test** (the thing that must be denied is attempted and denied).
4. **Migrations** are tested: upgrade from empty, downgrade where supported, and model/migration drift check.
5. **Determinism**: tests control time, randomness and IDs through injected sources. Flaky tests are fixed or quarantined with an issue, not retried silently.
6. **Failure modes**: test timeouts, upstream errors, cancellation, duplicate requests (idempotency), and partial failures.
7. **Reduced motion and keyboard paths** are tested for every interactive 3D or animated surface.
8. **Report honestly.** State exact commands run, counts, and any test not run with the reason. In this sandbox, tests needing package installs, containers, PostgreSQL or Redis cannot currently run.

## Coverage

Coverage is a signal, not a goal. Require meaningful coverage of decision paths in the policy, authorization, gateway and evidence modules; review uncovered branches by hand. Do not add assertion-free tests to raise numbers.

## CI

GitHub Actions runs lint, type check, unit, property, integration (service containers), security tests, frontend build, and Playwright. Merge to `develop` requires green CI.
