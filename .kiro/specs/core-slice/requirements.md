# Core Vertical Slice: Requirements

Status: **draft for review.** Nothing implemented. Acceptance criteria are defined in [`docs/product/acceptance-criteria.md`](../../../docs/product/acceptance-criteria.md) and are referenced here by ID.

## Purpose

Deliver one working path from an agent to independently verified evidence, against real PostgreSQL and a real controlled filesystem, before any secondary module is built.

```
agent -> MCP gateway -> task authority -> policy decision -> (allow | deny | hold)
      -> real upstream -> persisted events -> signed evidence -> command center
      -> exported bundle -> independent verifier
```

## User stories

- As a platform engineer, I register two upstream MCP servers and pin their tools, so that agents can only see reviewed tools.
- As a task owner, I issue an agent a narrow, expiring grant, so that a mistake or injection cannot exceed the task.
- As an agent (any MCP client), I list and call the tools my grant permits.
- As an approver, I decide on a held action with the exact arguments in front of me.
- As an operator, I watch actual events as they happen.
- As an auditor, I verify an exported evidence bundle offline.

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| CS-01 | The system shall expose exactly two upstream MCP servers in the slice: a filesystem server rooted at a fixtures directory and a PostgreSQL server over a fixtures database. | E2E-01, GW-12 |
| CS-02 | The system shall expose only these tools in the slice: `filesystem__read_file`, `filesystem__list_directory`, `filesystem__write_file`, `postgres__select_rows`, `postgres__insert_row`. | GW-02 |
| CS-03 | When an agent makes any call, the system shall decide allow, deny or require-approval deterministically and record the decision before any upstream contact. | GR-03, GR-08, E2E-02 |
| CS-04 | When a decision is deny, the system shall not contact the upstream. | E2E-02 |
| CS-05 | When a decision is require-approval, the system shall hold the action until an authorized approver acts and the agent retries. | HA-01..HA-08, E2E-03 |
| CS-06 | The system shall persist an event for every state change in the same transaction as that change. | EV-09, GW-11 |
| CS-07 | The system shall append every event to the signed hash chain and shall export verifiable bundles. | EV-01..EV-04, E2E-04 |
| CS-08 | The system shall stream persisted events to the command center without gaps or duplicates after reconnect. | CC-01, E2E-05 |
| CS-09 | The agent's network position shall not reach PostgreSQL or the upstream processes directly. | E2E-06 |
| CS-10 | All fixture data and files shall be labeled `SYNTHETIC TEST DATA`, and the UI shall show that label wherever fixture content appears. | G-08 |
| CS-11 | While the database, evidence signer or policy evaluator is unavailable, the system shall deny all calls. | GR-11 |
| CS-12 | The slice shall provide a documented, runnable compose stack and a test harness agent client. | V-01 |

## Non-goals (slice)

Raw SQL tool, command execution, lineage, isolation, replay, verification laboratory, AI analyst, multi-tenancy, OIDC, notification channels, horizontal scaling, TLS termination.

## Cross-cutting dependencies

Modules 01 gateway, 02 authorization, 03 policy studio (API and JSON editor), 04 guardrails, 06 human authorization, 08 command center (minimum), 11 evidence vault (minimum). See each spec.

## Definition of done

All criteria referenced in the table above pass in CI against real PostgreSQL 16 and the real MCP SDK. Live procedures V-01, V-02, V-03, V-04, V-06, V-10, V-13 are executed and recorded in a verification report. Limits are published in `docs/security/`. No criterion is checked off without a recorded passing run.
