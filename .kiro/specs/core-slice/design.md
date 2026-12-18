# Core Vertical Slice: Design

Decisions: ADR 0002 (stack), 0003 (policy), 0004 (evidence), 0005 (slice architecture). This document defines the shared contracts used by the module specs. Module specs reference this document for table names, event types and error codes; they must not redefine them.

## 1. Topology

```mermaid
flowchart LR
    subgraph agentnet[agent network]
        Agent[Agent harness or any MCP client]
    end
    subgraph internal[internal network]
        API[api: gateway, operator API, ledger, SSE]
        PG[(PostgreSQL: ab database and fixtures database)]
        FS[upstream-filesystem process]
        UP[upstream-postgres process]
    end
    Web[web: Next.js]
    Agent -->|MCP Streamable HTTP + Bearer| API
    Web -->|REST, SSE, session cookie| API
    API -->|stdio MCP client| FS
    API -->|stdio MCP client| UP
    UP --> PG
    API --> PG
    FS --> Fixtures[(fixtures directory)]
```

- The agent network contains only `api`'s agent-facing port. PostgreSQL, upstream processes and the fixtures directory are not reachable from it. (CS-09)
- Upstream servers are child processes of `api` over stdio. They receive only the environment they need. The `api` process never passes upstream secrets to agents, events or logs.
- The operator API and the MCP endpoint are separate routers, separate ports, and separate authentication schemes. A task token never authenticates operator routes, and a session cookie never authenticates MCP.

## 2. Database

PostgreSQL 16. Two logical databases: `ab` (application, ledger) and `fixtures` (synthetic data for the upstream).

Roles (principle of least privilege):

| Role | Used by | Privileges |
|------|---------|------------|
| `ab_owner` | Alembic migrations only | DDL on `ab` |
| `ab_app` | `api` | SELECT, INSERT on all tables; UPDATE only on mutable-state tables listed below; no UPDATE or DELETE on `events`, `evidence_checkpoints`, `decisions` |
| `ab_upstream` | upstream-postgres process | SELECT on allow-listed fixture tables, INSERT on `fixtures.notes`; nothing in `ab` |

Tables (columns abbreviated; every table has `id` UUID primary key unless noted and `created_at timestamptz`):

| Table | Purpose | Mutable by `ab_app` |
|-------|---------|--------------------|
| `operators` | username, argon2id hash, role set, disabled | yes (disable, password) |
| `operator_sessions` | server-side session, hashed session id, expiry | yes (revoke) |
| `agents` | agent identity registered by an operator | yes (disable) |
| `upstreams` | name, transport, command, env var names (not values), status | yes |
| `tool_registry` | upstream_id, tool name, pinned schema JSON, schema_hash, pinned description, status (`active`, `quarantined`, `unpinned`) | yes (status) |
| `policy_versions` | policy_key, version, document JSON, ir_hash, status | status only |
| `policy_activation` | single row: active policy version id | yes |
| `tasks` | agent_id, objective, state, expires_at, call budget, calls_used, grant_id, version | yes (state, calls_used) |
| `grants` | immutable JSON of tools and constraints, grant_hash | no |
| `task_tokens` | token_hash, task_id, expires_at, revoked_at | yes (revoke) |
| `tool_calls` | task_id, seq, tool, args_normalized, args_hash, state, started_at, finished_at, duration_ms, result_hash, error_code | yes (state, result fields) |
| `decisions` | tool_call_id, phase, outcome, reasons, input JSON, policy_version_id, evaluator_version | no |
| `approvals` | origin_call_id, consumed_by_call_id, task_id, binding_hash, state, expires_at, decided_by, decided_at, note, consumed_at | yes (state fields) |
| `events` | seq bigserial, id, type, occurred_at, task_id, call_id, trace_id, payload, prev_hash, event_hash | no |
| `evidence_checkpoints` | seq_through, head_hash, key_id, signature, created_at | no |
| `signing_keys` | key_id, public_key, created_at, retired_at | retired_at only |
| `alerts` | rule, severity, first_event_seq, state | yes (ack) |
| `idempotency_keys` | operator_id, key, request_hash, response | no |

Constraints worth stating: unique `(task_id, seq)` on `tool_calls`; partial unique index on `approvals(binding_hash)` where state in (`pending`,`approved`); `CHECK` on state columns; trigger rejecting UPDATE or DELETE on `events` for all roles except `ab_owner`. The trigger is defense in depth, not an immutability claim (ADR 0004).

Migrations: Alembic only. One logical change per revision. CI verifies upgrade from empty, downgrade for the latest revision, and no model/migration drift.

## 3. Tool call pipeline

All steps are inside `services.gateway.handle_call`. Any exception before step 7 yields deny. Time comes from an injected clock (database time in production).

1. Authenticate: SHA-256 of presented token, lookup, check `expires_at`, `revoked_at`, task `state=active`. Failure: HTTP 401 for an invalid token. For a valid token whose task is not `active`, the error is derived from task state: `expired` gives `task_expired`, `exhausted` gives `budget_exhausted`, `revoked` or `completed` gives `task_not_active`.
2. Resolve tool: `tool_registry` row with `status=active` and permitted by grant. Otherwise `tool_not_permitted` (same code and message for unknown and unpermitted, GW-03).
3. Validate arguments against the pinned JSON Schema. Failure: `invalid_arguments` (GW-04).
4. Normalize arguments: Unicode NFC, canonical path (relative to root, resolved without touching the filesystem, `..` rejected), integer bounds. Compute `args_hash = SHA-256(JCS(args_normalized))`.
5. Open transaction. Reserve budget: `UPDATE tasks SET calls_used = calls_used + 1 WHERE id = :id AND state = 'active' AND calls_used < budget`. Zero rows updated: `budget_exhausted` (AZ-05). Insert `tool_calls` row (`received`).
6. Decide: `policy.decide(input)` with grant constraints and active policy IR. Insert `decisions` row. Insert event `policy.decided`. If outcome is `require_approval` and a matching approved approval exists, mark it consumed in this transaction and treat as satisfied (HA-03, HA-07). Otherwise create approval (state `pending`) and event `approval.requested`. Append events to the ledger (advisory lock). Commit. Commit failure: deny.
7. If allow: set state `executing`, event `toolcall.executing` (committed), call upstream through the MCP client with timeout and cancellation. Result or error recorded.
8. Post-execution guardrail: size cap, label rules, redaction. Insert post decision, set state `succeeded` or `failed`, store `result_hash` (SHA-256 of JCS of the raw result), commit with event `toolcall.completed` or `toolcall.failed`.
9. Return guarded result to the agent, or error code.

If the process crashes after step 6 and before 8, startup recovery sets `executing` calls to `failed` with `unknown_outcome` (GW-11). Side effects are at-most-once; the agent can inspect state with read tools.

Calls for a task are limited to a configured concurrency (default 4). Request body limit default 256 KiB. Upstream timeout default 15 s. Result cap default 1 MiB.

## 4. State machines

Task: `active -> completed | expired | revoked | exhausted`. `completed` set by operator. `expired` set lazily on use and by a sweep. `exhausted` when budget reaches zero and no call is in flight. All other transitions invalid. Terminal states are final. (AZ-06)

Tool call: `received -> denied | held | executing`; `held` is terminal for that call (the agent received `approval_required`). `executing -> succeeded | failed | timed_out | cancelled`; `succeeded -> delivered | withheld`. Every transition emits one event. After approval, the agent's retry is a **new** tool call row. It runs the full pipeline, consumes the approval in step 6, and records `consumed_by_call_id`. Every attempt, including held and retried ones, consumes one unit of call budget.

Approval: `pending -> approved | rejected | expired | cancelled`; `approved -> consumed | expired | cancelled`. `cancelled` happens when the task is revoked or expires.

Policy version: `draft -> published -> active | archived`.

Transition tables live in `domain/` as data, and property tests assert no other transition is accepted.

## 5. Event envelope (ADR 0004)

```json
{
  "id": "uuid",
  "seq": 42,
  "type": "policy.decided",
  "occurred_at": "2026-12-18T10:00:00.123456Z",
  "task_id": "uuid|null",
  "call_id": "uuid|null",
  "trace_id": "32-hex",
  "actor": {"kind": "agent|operator|system", "id": "..."},
  "payload": {},
  "schema": 1
}
```

Hash fields (`prev_hash`, `event_hash`) are stored beside the envelope and are not part of the signed bytes. Payloads never contain secrets, raw tokens or full result bodies, only hashes and bounded summaries. Result bodies stay in `tool_calls`/object storage as the retention policy dictates and are not in evidence (NF-05).

Event types: `operator.login`, `operator.login_failed`, `upstream.registered`, `tool.pinned`, `schema.drift_detected`, `policy.published`, `policy.activated`, `task.created`, `task.revoked`, `task.expired`, `task.exhausted`, `mcp.tools_listed`, `toolcall.received`, `policy.decided`, `approval.requested`, `approval.decided`, `approval.expired`, `approval.consumed`, `toolcall.executing`, `toolcall.completed`, `toolcall.failed`, `guardrail.post_decided`, `evidence.checkpoint`, `evidence.exported`, `alert.raised`, `system.recovered_call`.

## 6. Error codes (agent-facing, stable)

`unauthenticated` (HTTP 401), `task_not_active`, `task_expired`, `tool_not_permitted`, `invalid_arguments`, `budget_exhausted`, `policy_denied` (with `rule_ids`), `approval_required` (with `approval_id`), `approval_rejected`, `tool_quarantined` (only when the tool is otherwise permitted), `upstream_timeout`, `upstream_error`, `result_withheld`, `unknown_outcome`, `service_unavailable`.

Messages are fixed strings. They never include policy internals beyond rule IDs, upstream error text or stack traces.

## 7. Operator REST API (OpenAPI generated from FastAPI)

`POST /v1/auth/login`, `POST /v1/auth/logout`, `GET /v1/upstreams`, `POST /v1/upstreams`, `POST /v1/upstreams/{id}/pin`, `GET /v1/tasks`, `POST /v1/tasks`, `GET /v1/tasks/{id}`, `POST /v1/tasks/{id}/revoke`, `GET /v1/calls/{id}`, `GET /v1/approvals`, `POST /v1/approvals/{id}/decision`, policy routes (see `policy-studio`), `GET /v1/events`, `GET /v1/events/stream`, `GET /v1/metrics/summary`, `GET /v1/health/ready`, `GET /v1/health/live`, `POST /v1/evidence/exports`, `GET /metrics` (Prometheus, internal network only).

Mutating routes require the session cookie, a CSRF token header, and an `Idempotency-Key` header where specified. All request and response bodies use Pydantic models with `extra="forbid"` on input. The TypeScript client types are generated from the OpenAPI schema.

## 8. Configuration

Environment variables, validated at startup by a settings model; the service refuses to start on missing or invalid values: `AB_DATABASE_URL`, `AB_FIXTURES_DATABASE_URL` (upstream only), `AB_SIGNING_KEY_FILE`, `AB_FIXTURES_ROOT`, `AB_UPSTREAM_TIMEOUT_S`, `AB_MAX_BODY_BYTES`, `AB_MAX_RESULT_BYTES`, `AB_TASK_CONCURRENCY`, `AB_SESSION_SECRET_FILE`. No secret has a default value. Dev compose generates throwaway secrets at first run into an ignored directory.

## 9. Fixtures (labeled test records)

- Fixtures database table `fixtures.customers(id, display_name, email, plan, is_test_record)` populated with obviously synthetic rows (`SYNTHETIC TEST DATA`), column comments say so. Column labels in the data catalog: `email` labeled `pii`.
- `fixtures.notes(id, body, created_at)` for the insert tool.
- Fixtures directory with `README.txt` (labeled), a few text files, a symlink pointing outside the root (for GR-05 tests), a `restricted/` subdirectory labeled `restricted`.

## 10. Observability

Prometheus metrics named in the module specs. OpenTelemetry tracing with a root span per MCP call and child spans for decision, ledger append and upstream call; `trace_id` stored in events. Structured JSON logs with redaction filter and canary test (NF-05).

## 11. Security notes

- Trust boundaries: agent to gateway, gateway to upstream, operator browser to API, API to database, exporter to verifier.
- STRIDE highlights: spoofed agent (hashed tokens, short TTL), tampered evidence (ADR 0004), repudiation (operator identity on every mutating event), information disclosure (fixed error messages, label guards), denial of service (limits, concurrency caps, bounded queues), elevation (grant intersect policy, role checks on every route, separation of duties).
- A per-route authorization table is maintained in `docs/security/` and a test enumerates all routes and fails if any route lacks an explicit authorization declaration.

## 12. Failure modes

| Failure | Behavior |
|---------|----------|
| PostgreSQL down | Readiness false, calls denied `service_unavailable`, UI shows backend down |
| Ledger append fails | Operation aborted and rolled back, call denied |
| Signer key missing | Service not ready |
| Upstream down | Call fails `upstream_error`, retry with backoff for reconnect only, never re-execute a call |
| Upstream slow | `upstream_timeout`, cancellation sent |
| Policy evaluator error | deny `policy_denied` with reason `evaluator_error` |
| Client disconnects mid-call | Upstream call allowed to finish or cancel by policy; result recorded, not delivered |
| Clock skew | Database time is authoritative |

## 13. Test plan summary

Unit and property tests for pure cores (M3). Integration tests with PostgreSQL service container and real SDK client and servers (M4..M8). Security negative tests listed per criterion. Playwright e2e for the command center (M9). Benchmarks NF-01..NF-04 reported. Live procedures per `live-verification-plan.md`.

## 14. Implementation notes (deviations from the design above)

Recorded after the backend was built and verified (CI run 50232852680).

- **Ledger lock.** Writers serialize on the `ledger_state` row (`SELECT ... FOR UPDATE`), not on an advisory lock. Same guarantee (gap-free sequence, atomic with the caller's transaction), one fewer mechanism.
- **Errors are MCP tool results.** Denials, holds and failures are returned as a `CallToolResult` with `isError: true` and a JSON body `{"error": {"code", "message", ...}}`, so every MCP client surfaces them. They are not JSON-RPC errors. Authentication failures are HTTP 401 before MCP processing.
- **Token lifetime.** A task token is recognized for 24 hours after the task ends, so late calls get a recorded `task_expired` or `task_not_active` denial instead of an unattributable 401. Acceptance criteria GW-01, AZ-03 and AZ-04 were reworded accordingly.
- **No clamping.** A `limit` above the grant or policy maximum is denied (`limit_exceeds_grant`, `limit_exceeds_policy`), not clamped, so the approved arguments equal the executed arguments.
- **Extra events.** `toolcall.denied`, `toolcall.held`, `toolcall.failed`, `toolcall.completed`, `agent.registered`, `policy.drafted` and `operator.created` exist in addition to the list in section 5.
- **Budget accounting.** Every attempt that reaches an active task consumes one unit, including denied, held and retried calls.
- **Metrics endpoint.** `/metrics` returns 404 unless `AB_METRICS_TOKEN` is set, and requires that bearer token. Network placement alone is not relied on (open item O3).
- **No OpenAPI document is served.** It would be unauthenticated; generate it offline with `app.openapi()`.
