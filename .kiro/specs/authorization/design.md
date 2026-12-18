# Task-Bound Authorization (Module 02): Design

Shared: tables `agents`, `tasks`, `grants`, `task_tokens`, `idempotency_keys`, state machine and error mapping in `core-slice/design.md`.

## 1. Grant model

```json
{
  "schema": 1,
  "tools": {
    "filesystem__read_file": {"path_prefixes": ["/fixtures/public/"], "max_bytes": 65536},
    "postgres__select_rows": {"tables": {"customers": ["id", "display_name", "plan"]}, "max_rows": 50},
    "filesystem__write_file": {"path_prefixes": ["/fixtures/scratch/"], "max_bytes": 4096, "require_approval": true}
  },
  "budget": {"max_calls": 20},
  "expires_at": "2026-12-18T11:00:00Z"
}
```

`grant_hash = SHA-256(JCS(grant))` is stored and bound into decisions and approvals. Grants are never edited. Changing authority means a new task.

## 2. Issuance

1. Authenticate operator session, check role `task_issuer`, check CSRF and `Idempotency-Key`.
2. Validate body with a strict Pydantic model.
3. `ceiling_check(grant, active_policy_ir)`: for each tool and constraint, evaluate that the policy's allow rules could permit every value the grant would permit. Implemented as a conservative static check: path prefixes must be within some allow rule's prefix, tables and columns subset, numeric limits not above policy maxima. If it cannot prove containment it rejects (fail closed). Dynamic enforcement at call time still applies (AZ-10).
4. In one transaction: insert `grants`, `tasks`, `task_tokens`, event `task.created`, ledger append. Token = 32 random bytes from `secrets`, encoded base64url with prefix `abt_`. Store `sha256(token)`. Return token once.
5. Idempotency: `(operator_id, key)` unique. Same key with same body hash returns the stored response without the token (the token is not stored), with `token_already_issued: true`. Same key with a different body: HTTP 422 `idempotency_key_reuse`.

Note on idempotent replay: because the token is never stored, a lost response means the operator revokes and creates a new task. This is documented in the UI.

## 3. Runtime enforcement

- Effective decision input includes grant constraints, so the evaluator checks them (guardrails spec). Authorization code never decides on its own; it supplies facts and the evaluator decides.
- Budget: single-statement conditional update (core-slice step 5). The count includes denied and held attempts. This is deliberately conservative and is documented.
- Concurrency limit per task enforced with a database-backed counter or in-process semaphore per task. With a single api instance in the slice, a semaphore suffices. Documented limit.

## 4. Expiry and revocation

- Expiry is checked on every call against database time and by a sweep every 10 s that transitions tasks to `expired` and cancels their pending approvals, emitting events.
- Revocation: `POST /v1/tasks/{id}/revoke` sets state `revoked`, `revoked_at`, token revoked, cancels pending approvals, signals in-flight calls via a cancellation registry (best effort), emits `task.revoked`. The next call fails at authentication. Calls already past step 6 may complete; the result is recorded, and delivery follows the call's state at delivery time (withheld if the task is revoked, `result_withheld`).

## 5. Isolation between tasks

Every query for task-scoped data includes `task_id` derived from the authenticated token, never from request parameters. Operator routes take ids from paths and verify role. A test enumerates routes and cross-task token usage (AZ-07).

## 6. Security analysis

| Threat | Control |
|--------|---------|
| Privilege creep through grant | Policy ceiling and intersection |
| Token leak in logs or events | Tokens never logged. Redaction filter on `Authorization` header and `abt_` pattern, canary test |
| Brute force | 256-bit tokens. Rate limit on failed auth per source with bounded memory |
| Budget race | Atomic conditional update, concurrency test |
| Replay of idempotent creation | Key bound to operator and body hash |
| Insider issuing broad grants | Role plus ceiling plus events. Not a defense against a malicious admin who also edits policy |

## 7. Failure modes

Database unavailable: creation fails, calls denied. Ledger append failure: creation rolls back. Sweep failure: lazy check still enforces expiry. Clock: database `now()` is authoritative, the sweep and calls use the same source.

## 8. Observability

`ab_tasks{state}`, `ab_task_budget_used_ratio` histogram, `ab_auth_failures_total{reason}`, events `task.*`.

## 9. Test plan

AZ-01 integration with policies of varying ceilings. AZ-02 DB inspection for hash only and canary. AZ-03 injected clock and a live short TTL. AZ-04 revocation with in-flight call using a slow fixture. AZ-05 100 concurrent calls against budget 10. AZ-06 property test over random transition sequences. AZ-07 two tasks, cross-use of tokens and ids. AZ-08 constraint corpus. AZ-09 repeat creation. AZ-10 property test: for random grants and policies, any allowed call is allowed by both.
