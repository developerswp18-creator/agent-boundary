# Task-Bound Authorization (Module 02): Requirements

Status: draft for review. Criteria: AZ-01..AZ-10 in `docs/product/acceptance-criteria.md`. Shared contracts: `core-slice/design.md`.

## Problem

Standing agent authority is wider and longer-lived than any one task needs.

## Users

`task_issuer` creates and revokes tasks. Agents use task tokens. `admin` manages agents and operators.

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| AZ-R01 | When a `task_issuer` creates a task, the system shall create an immutable grant (tools, argument constraints, call budget, expiry) and a token, atomically with its `task.created` event. | AZ-02 |
| AZ-R02 | If the grant would permit anything the active policy does not permit, then the system shall reject the request with `grant_exceeds_policy`. | AZ-01 |
| AZ-R03 | The system shall bound task lifetime by a configured maximum (default 1 hour, hard cap 24 hours). | AZ-03 |
| AZ-R04 | When a task expires or is revoked, the system shall deny later calls and cancel pending approvals for it. | AZ-03, AZ-04 |
| AZ-R05 | The system shall reserve call budget atomically per attempt. | AZ-05 |
| AZ-R06 | The system shall enforce grant argument constraints on every call. | AZ-08 |
| AZ-R07 | The system shall repeat-safe task creation using an idempotency key. | AZ-09 |
| AZ-R08 | The system shall isolate tasks from one another across all operations. | AZ-07 |
| AZ-R09 | The effective permission shall equal grant intersect policy. | AZ-10 |
| AZ-R11 | The gateway shall re-check authority immediately before dispatch and enforce concurrency from durable state. | AZ-11 |
| AZ-R10 | Operator mutating actions shall require the stated role and shall record the operator identity in events. | AZ-01, PS-07 |

## Grant constraint vocabulary (slice)

| Tool | Constraints |
|------|-------------|
| `filesystem__read_file`, `filesystem__list_directory` | `path_prefixes` (list), `max_bytes` |
| `filesystem__write_file` | `path_prefixes`, `max_bytes`, `require_approval` default true |
| `postgres__select_rows` | `tables` (allow-list), `columns` per table, `max_rows` |
| `postgres__insert_row` | `tables`, `columns`, `require_approval` default true |

Unknown constraint keys fail validation.

## Frontend

Task creation form with constraint builders, live validation against the policy ceiling (server-side result), token displayed once with copy action and warning, task list with state, budget used, expiry countdown (server time based), revoke with confirmation showing consequences. Authority summary view in plain language derived from the stored grant.

## Out of scope

Delegation chains, per-end-user identity propagation, token refresh, OIDC for agents.

## Definition of done

AZ-01..AZ-10 pass in CI against PostgreSQL, including the budget race test. V-03 and V-04 (revocation) executed and recorded.
