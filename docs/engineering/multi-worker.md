# Running more than one API worker

What holds when several API processes share one PostgreSQL database, how it is tested, and what still depends on a single process.

## Requirements

- Every worker uses the same database, the same `AB_SIGNING_KEY_FILE` and the same `AB_SESSION_SECRET_FILE`.
- Each worker starts its own upstream MCP processes from the registry at startup.
- MCP is served in stateless mode (`stateless_http=True`), so a load balancer needs no session affinity for `/mcp`. Operator sessions are database rows, so `/v1` needs none either.
- The compose stack runs one worker. Running several (for example `uvicorn --workers`) is supported by the code but not configured.

## Shared state and its mechanism

| Concern | Mechanism | Separate-process test (`apps/api/tests/integration/test_multiworker.py`) |
|---------|-----------|------------------------------------------------------------------------|
| Sessions | `operator_sessions` rows | `test_session_and_csrf_issued_by_one_worker_are_valid_on_the_other` |
| CSRF | HMAC key derived from the shared secret file | same test, and `test_restarted_worker_keeps_sessions_and_csrf_and_a_new_secret_invalidates_csrf` |
| Role checks | Route declarations, identical code | `test_role_authorization_is_identical_on_both_workers` |
| Sign-in throttling | `login_throttle` upsert | `test_sign_in_throttling_is_shared_by_both_workers` |
| Budget | Task row lock and conditional increment | `test_budget_is_exact_across_workers_and_each_admitted_call_executes_once` (upstream request log counts real executions) |
| Revocation and expiry | Task state and database time, re-read before dispatch | `test_revocation_on_one_worker_stops_calls_on_the_other`, `test_expiry_is_enforced_by_either_worker` |
| Approvals | Conditional updates on `pending` and `approved` | `test_concurrent_decisions_on_two_workers_resolve_once_and_the_approval_is_single_use` |
| Idempotent task issuance | Advisory transaction lock on (operator, key) | `test_idempotent_issuance_across_workers` |
| Active policy | Single `policy_activation` row read per call | `test_policy_activated_on_one_worker_is_used_by_the_other` |
| Event stream | Every worker reads the ledger; `LISTEN/NOTIFY` is only a wake-up | `test_event_appended_through_one_worker_streams_from_the_other` |
| Stale-call recovery | `UPDATE ... WHERE state = 'executing'` for calls older than `upstream_timeout + 30 s` | `test_a_stale_execution_is_recovered_once_and_never_re_executed` |
| Restarts | Nothing in memory is needed to validate sessions or CSRF | the restart test above |

How the test works: the session `stack` fixture provides the migrated database, registered upstreams, signing key and fixtures. The module starts two `uvicorn --factory agent_boundary.api.app:create_app` processes on their own ports with a shared session secret, waits for `/v1/health/ready`, and routes each request to a named worker. The recovery test inserts a call row in state `executing` with an old start time, the state a crashed worker leaves behind, and checks that exactly one worker marks it `unknown_outcome`, that one `system.recovered_call` event is written, and that no upstream request is made.

## Exactly-once and upstream idempotency

- The gateway executes an admitted call at most once and never retries a call whose outcome is uncertain (`unknown_outcome`). It does not provide exactly-once side effects.
- A client that retries creates a new call, with a new budget unit and a new policy decision. For side-effecting tools the protection is an approval rule: an approval is single use and bound to the exact arguments, also across workers (tested).
- Whether repeating a side effect is harmless is the upstream's property: the fixture filesystem write replaces the file atomically; the fixture PostgreSQL insert is not idempotent.

## Still per process

- `cancel_task_calls` on revocation reaches only calls running in the worker that handled the revoke. Elsewhere the upstream call finishes, and its result is withheld because the post-execution step re-reads the task state.
- The in-memory concurrency pre-check (`Gateway._inflight`) and the gateway overhead samples on the dashboard. The durable concurrency check under the task row lock is authoritative.
- Prometheus metrics (`/metrics` reports the worker that answers; aggregate in the scraper).
- Upstream registration at runtime starts the upstream only in the worker that handled the request; other workers start it on their next restart.
- Background loops (sweeper, alert rules, checkpoints) run in every worker; their writes are conditional or deduplicated, so this costs queries, not correctness.
