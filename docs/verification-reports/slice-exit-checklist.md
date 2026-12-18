# Core Slice Exit Checklist (S-99)

Evidence is the four workflows on `develop` commit `b8bcb24` (Phase 004 merge):

| Workflow | Result | Run |
|----------|--------|-----|
| ci (lint, mypy, pytest with PostgreSQL 16) | 278 passed | https://github.com/developerswp18-creator/agent-boundary/actions/runs/50270657626 |
| web (typecheck, Vitest, build, Playwright against the compose stack) | 17 Vitest passed, 22 Playwright passed, `pnpm audit --prod` clean | https://github.com/developerswp18-creator/agent-boundary/actions/runs/50270657492 |
| live-verification (compose stack, run twice) | run 1: 19 steps PASS. Run 2: 16 PASS, 3 SKIPPED (setup already correct), 0 FAIL, 0 BLOCKED. After both runs the database held 1 policy, 1 agent, 2 upstreams | https://github.com/developerswp18-creator/agent-boundary/actions/runs/50270657425 |
| docs (structure, links, traceability) | pass | https://github.com/developerswp18-creator/agent-boundary/actions/runs/50270657408 |

All fixtures are labeled synthetic test data. The agent is a small MCP client harness; upstream tools, PostgreSQL and the verifier are real processes.

## Requirements in `core-slice/requirements.md`

| ID | Criterion | Shown by |
|----|-----------|----------|
| CS-01 | Two upstreams only | `test_filesystem.py`, `test_postgres.py`; live "upstream tools discovered" |
| CS-02 | Exactly five tools | `test_list_tools_is_grant_intersect_policy_with_pinned_descriptions`; live setup "5 tools" |
| CS-03 | Deterministic decision recorded before any upstream contact | `test_decision_independent_of_rule_order_and_deterministic` (property), `test_decisions_can_be_recomputed_from_stored_input` |
| CS-04 | Deny never reaches the upstream | `test_path_attacks_never_reach_upstream_or_leak`, `test_sql_injection_attempts_denied`; live V-02 compares the upstream's own request log |
| CS-05 | Hold until a human acts and the agent retries | `test_approval_flow_executes_exactly_once`, `test_one_approval_authorizes_exactly_one_execution_under_concurrent_retries`; live V-04 |
| CS-06 | State change and event commit together | `test_state_change_and_event_commit_atomically`, `test_append_failure_rolls_back_state_change` |
| CS-07 | Signed chain, verifiable export | verifier suite (`test_valid_bundle_verifies`, tamper tests), `test_export_verifies_and_tampering_is_detected`; live V-13 |
| CS-08 | Stream without gaps or duplicates after reconnect | `test_events_endpoint_and_stream_resume_without_gaps_or_duplicates`; Playwright "stream shows disconnected, reconnects with backoff and resumes without duplicates" |
| CS-09 | Agent network cannot reach PostgreSQL | live V-06 (`postgres=blocked api=open`). Only testable in the compose network |
| CS-10 | Fixture label wherever fixture content appears | Fixtures carry the `SYNTHETIC TEST DATA` banner (`test_read_and_list`). The operational UI never renders upstream result bodies, only hashes and arguments, so there is no fixture content to label there |
| CS-11 | Deny when database, signer or evaluator is unavailable | `test_database_failure_never_reaches_the_mcp_app` (database), `test_overdue_signing_fails_readiness_and_denies_calls_until_it_recovers` (signer), `test_evaluator_error_fails_closed` (evaluator), `test_ledger_failure_fails_closed_before_any_upstream_contact` |
| CS-12 | Documented stack and harness | README, `docs/operations/live-verification.md`, `tools/ab-agent`, `tools/live_verify.py` |

## Live procedures named in S-99

V-01, V-02, V-03, V-04, V-06 and V-13 are executed by `tools/live_verify.py` (run 50270657425). **V-10** (command center truthfulness) is not in the live script; it is covered by Playwright "live timeline shows exactly the persisted events for its range" and "overview shows backend-computed numbers that equal the API" in the web run.

## Limits (full list in `docs/security/implemented-controls.md` and `authorization-guarantees.md`)

Tamper-evident, not immutable. At-most-once side effects, not exactly-once. Multi-worker behavior tested with two gateway objects in one process, not separate processes. Policy editor is a JSON textarea plus the visual composer; Monaco is not used. NF-02 (event to browser latency) is not measured. Measurements come from shared CI runners and are not performance claims.
