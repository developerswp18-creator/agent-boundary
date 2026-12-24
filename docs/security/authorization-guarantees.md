# Authorization and Transaction Guarantees

What the implementation guarantees, which test shows it, and what the guarantee depends on. Describes `develop` after Phase 004.

## Guarantees backed by tests

| Guarantee | Mechanism | Test |
|-----------|-----------|------|
| A call is authorized against the task's state when it is decided, and again immediately before dispatch | Task row lock in phase A, then `_authority_lost` read before the upstream call. If the read fails, authority is treated as lost | `test_authority_is_rechecked_immediately_before_dispatch`, `test_authority_check_fails_closed_when_state_is_unreadable` |
| Budget is never exceeded, including across worker processes | Reservation under the task row lock (`calls_used < budget`) | `test_budget_is_enforced_under_concurrency`, `test_budget_holds_across_two_gateway_instances` |
| Running out of budget stops new calls only; calls admitted earlier still dispatch and deliver | `exhausted` blocks admission; the pre-dispatch and post-execution checks accept `active` or `exhausted`, and still stop revoked, expired or completed tasks (fixes the intermittent ok=2 failure, phase 005.2) | `test_admitted_call_still_dispatches_after_a_later_call_exhausts_the_budget`, `test_admitted_call_result_is_delivered_when_the_budget_runs_out_during_execution`, `test_revocation_still_stops_an_admitted_call_before_dispatch`, `test_concurrent_burst_admits_exactly_the_budget_and_executes_each_once` |
| One Idempotency-Key issues one task, even for concurrent requests on several workers | Transaction-scoped advisory lock on (operator, key) before the stored-response check | `test_concurrent_task_issuance_with_one_idempotency_key_creates_one_task`, `test_idempotent_issuance_across_workers` |
| Sign-in attempts are bounded across workers | Atomic counter upsert in `login_throttle`, committed before the password check | `test_concurrent_attempts_verify_exactly_the_limit_and_audit_is_bounded`, `test_sign_in_throttling_is_shared_by_both_workers` |
| Per-task concurrency holds across worker processes | Counted from `tool_calls` rows in state `executing` under the same lock. A refused call consumes no budget | `test_concurrency_limit_is_enforced_from_durable_state` |
| One approval authorizes exactly one execution, even for simultaneous retries | `UPDATE ... WHERE state = 'approved'` inside the decision transaction | `test_one_approval_authorizes_exactly_one_execution_under_concurrent_retries` |
| Two approvers deciding at once produce one decision | Conditional update on `state = 'pending'` | `test_concurrent_decisions_resolve_to_exactly_one` |
| Evidence and state change commit together or not at all | Ledger append inside the caller's transaction | `test_state_change_and_event_commit_atomically`, `test_ledger_failure_fails_closed_before_any_upstream_contact` |
| A finished call cannot overwrite a recovered one | `UPDATE ... AND state = 'executing'` | covered by recovery tests |
| Recovery never touches a call another worker may still be running | Only calls executing longer than `upstream_timeout + 30 s` are marked `unknown_outcome` | `test_recovery_only_touches_stale_calls` |
| Authorization that cannot be established denies | `McpAuth` returns 401 or 503 and never calls the MCP app | `test_database_failure_never_reaches_the_mcp_app` |
| Overdue signing denies new work | Staleness query, cached 1 s | `test_overdue_signing_fails_readiness_and_denies_calls_until_it_recovers` |
| Revocation and expiry deny the next call and cancel pending approvals | State machine plus approval cancellation | `test_task_expiry_and_revocation_deny_with_recorded_codes`, `test_revocation_cancels_pending_approvals` |

## What the guarantees depend on

- **Side effects are at-most-once per call, not exactly-once.** A call that reached `executing` is never retried by the gateway. If the process dies mid-call, the outcome is recorded as `unknown_outcome` and the agent must check state itself.
- **A client that retries a timed-out call creates a new call.** For tools with side effects the protection is policy: require approval, which is single use and bound to the exact arguments (tested). Without an approval rule, a retried `postgres__insert_row` inserts twice. The upstream decides idempotency: the filesystem write is an atomic replace (repeating it yields the same file); the PostgreSQL insert is not idempotent.
- **In-flight cancellation on revoke is per process.** `cancel_task_calls` only reaches calls running in the same worker. In another worker the upstream call finishes, but the result is withheld because the post-execution step re-checks task state, and no new call is dispatched.
- **Sign-in throttling is shared** through PostgreSQL. Alert rules deduplicate through the database. The in-process concurrency pre-check and the gateway overhead samples are per process (the durable checks are authoritative).
- **Multi-worker use is supported for authorization, budget, concurrency, approvals, idempotency, sessions and CSRF, and ledger ordering** because they rely on PostgreSQL row locks, conditional updates and the shared session secret file. `apps/api/tests/integration/test_multiworker.py` runs two separate API processes on one database and routes each request to a named worker (see [`docs/engineering/multi-worker.md`](../engineering/multi-worker.md)). The ledger writer is serialized on one row, so throughput does not scale with workers.
- **Clock**: expiry uses database time. Application clocks are not trusted for authorization.
- **Deployment**: the application must run as the `ab_app` role (the compose stack does). With the owner role, the append-only trigger still blocks edits, but privilege separation is lost.

## Not guaranteed

- Cancellation of an upstream's side effect after dispatch.
- Protection from a compromised database superuser.
- Exactly-once execution.
