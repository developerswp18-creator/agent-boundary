# Execution Replay and Policy Time Machine (Module 10): Design

Status: draft for review. Not yet reviewed by the user. Do not implement until approved.

Requirements: [requirements.md](requirements.md). Builds on the decision storage and re-evaluation of [guardrails design](../guardrails/design.md) section 7, the ledger and verifier of [evidence-vault design](../evidence-vault/design.md), and, for RP-05 only, the approval binding of [human-authorization design](../human-authorization/design.md). Pure core: `replay/timeline.py` and `replay/compare.py` import no FastAPI, SQLAlchemy, MCP SDK or network module.

## 1. Scope

Analytical replay (RP-01..RP-04, RP-06) is a set of read-only GET routes that load stored rows in one read-only transaction, then compute with pure functions: timeline reconstruction, re-evaluation through the gateway's evaluator, a per-call diff, and an evidence check through the standalone verifier. Nothing is persisted and no event is appended, so every result can be recomputed from the same rows, IR and evaluator version.

Live re-execution (RP-05) is specified in section 7 and sequenced last. It is blocked on decisions D-3 and D-4.

## 2. Architecture

```mermaid
flowchart LR
    UI["Web: /app/replay pages"] -->|"GET /v1/replay/... (session, authz)"| R["routers/evidence_read.py"]
    R -->|"one READ ONLY transaction"| DB[("PostgreSQL: tasks, events, tool_calls, decisions, policy_versions, evidence_checkpoints, signing_keys")]
    R --> T["replay/timeline.py (pure)"]
    R --> C["replay/compare.py (pure)"]
    R --> E["replay/evidence.py"]
    C --> EV["policy/evaluator.py evaluate_safe (pure)"]
    E --> BF["evidence/service.py bundle builder (pure part)"]
    E --> VF["ab_verifier verify_files (pure)"]
    subgraph never ["Never referenced by replay code (structural test, RP-04)"]
        P["app.state.pool / UpstreamPool"] --> U["Upstream MCP servers"]
        G["gateway/pipeline.py"]
    end
```

Package layout (all owned by Gulshair per `docs/engineering/file-ownership.json`): `apps/api/src/agent_boundary/replay/__init__.py`, `timeline.py`, `compare.py`, and a new `evidence.py`. Routes live in `api/routers/evidence_read.py`. Web code lives in `apps/web/src/app/app/replay/**` and `apps/web/src/features/evidence/replay/` (`ReplayTimeline.tsx`, `buildTimeline.ts`), with `ev-replay-` CSS classes in `evidence.css`.

## 3. Data model

Analytical replay adds no table and no column. It reads:

| Table | Columns used | Why |
|-------|--------------|-----|
| `tasks`, `agents` | `id`, `state`, `created_at`, `ended_at`, agent `name` | Task header, active or ended |
| `events` | `seq`, `id`, `type`, `call_id`, `envelope`, `prev_hash`, `event_hash`, `created_at` | Timeline (index `events_task`) and evidence bundle |
| `tool_calls` | `id`, `seq`, `tool`, `state`, `args_hash`, `error_code`, `result_hash`, `result_bytes`, `duration_us` | Calls of the task |
| `decisions` | `tool_call_id`, `phase`, `outcome`, `reasons`, `input`, `policy_version_id`, `ir_hash`, `evaluator_version` | Recorded decisions and stored inputs |
| `policy_versions` | `id`, `policy_key`, `version`, `status`, `ir`, `ir_hash` | Recorded and selected IR. `ir` is written at publish, so drafts have none |
| `evidence_checkpoints`, `signing_keys` | all | Evidence bundle |

Schema requests to Hamza, only if D-2 or D-3 choose persistence. Develop's migration head is `0005` (`apps/api/migrations/versions/0005_security_analyst.py`). Any replay migration takes the next free migration number, assigned by Hamza (develop's `parallel-development.md` lists `0006` as next at `fdb5e45`).

```sql
-- Request for D-2 (persisted replay records). Not needed for analytical replay as proposed.
CREATE TABLE replay_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id uuid NOT NULL REFERENCES tasks(id),
    mode text NOT NULL CHECK (mode IN ('analytical','live')),
    policy_version_id uuid REFERENCES policy_versions(id),  -- null: recorded versions (RP-02)
    evaluator_version text NOT NULL,
    requested_by uuid NOT NULL REFERENCES operators(id),
    result_summary jsonb NOT NULL,       -- counts only, no decision inputs
    result_hash text NOT NULL,           -- SHA-256 of the canonical full result
    evidence_status text NOT NULL CHECK (evidence_status IN ('verified','partial','failed','malformed')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX replay_runs_task ON replay_runs (task_id, created_at);

-- Request for D-3 option A (live re-execution approvals reuse the approvals table).
ALTER TABLE approvals ADD COLUMN kind text NOT NULL DEFAULT 'call'
    CHECK (kind IN ('call','replay_live'));
ALTER TABLE approvals ADD COLUMN requested_by uuid REFERENCES operators(id);  -- live requester
```

## 4. Algorithms

### 4.1 Consistent read

Each route opens one transaction with `request.app.state.db.begin()`, runs `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY` as its first statement and `SET LOCAL statement_timeout` (proposed 10 s), and uses parameterized `sqlalchemy.text` only. The snapshot keeps the timeline, decisions and evidence consistent while the task is still running. `READ ONLY` makes PostgreSQL reject any write from replay code. That a first-statement `SET TRANSACTION` works through the asyncpg driver is checked in T-RP-07. Counts are read first, and over the bounds the route refuses with `task_too_large` before loading rows. All computation runs after the transaction closes.

Options for Hamza that develop already provides (both verified with `git show origin/develop:<path>` at `fdb5e45`): (a) run the replay reads as develop's read-only `ab_evidence` database role (`NOLOGIN`, `SELECT` on the evidence tables only, migration `0005`), so a write from replay code fails on privileges as well as on `READ ONLY`; (b) bound the reads by a `through_seq` snapshot, the pattern the security analyst uses (`investigations.through_seq`, `analyst/citations.py`), so a replay covers a fixed, recorded event range instead of whatever the repeatable-read snapshot happened to see.

### 4.2 Timeline (RP-01)

`build_timeline(task, events, calls, decisions) -> Timeline` is pure. Events with a `call_id` are grouped under their call in `seq` order. Task-level events (no `call_id`, for example `task.created`, `task.revoked`) stay in the task lane. Terminal call events: `toolcall.denied`, `toolcall.held`, `toolcall.completed`, `toolcall.failed`. T-RP-03 checks this set against the types `gateway/pipeline.py` emits. Gap kinds:

| Gap | Rule |
|-----|------|
| `missing_received_event` | a `tool_calls` row has no `toolcall.received` event |
| `missing_terminal_event` | the task has ended and a call has no terminal event (an active task shows `in_progress` instead) |
| `missing_decision_event` | a `decisions` row has no chained `policy.decided` (pre) or `guardrail.post_decided` (post) event for its call |
| `decision_event_without_row` | a chained decision event has no `decisions` row |

Envelopes are returned as stored, as `GET /v1/events` already returns them to the same roles.

### 4.3 Reproducibility check (RP-02)

For each decision row, ordered by call `seq`, then `pre` before `post`:

1. If `"guard" in input`: `recomputed = null`, `reproduced = null`, `note = "rejected by an argument guard"`. This is the same condition and text as the existing endpoint.
2. Else, if `policy_version_id` is null or the version has no IR: `null`, `note = "no policy version recorded"`.
3. Else, if the IR integrity check fails (section 4.5): `null`, `note = "policy version failed integrity check"`, and the task is flagged.
4. Else, `again = evaluate_safe(ir, input)`: `recomputed = again.outcome`, `reproduced = (again.outcome == recorded)`, with recomputed rule IDs. If `evaluator_version` differs from `policy/compiler.py` `EVALUATOR_VERSION`, the row gets the flag `evaluator_version_differs`.

The stored input is passed unchanged. Summary: counts of `reproduced`, `diverged` (`false`) and `not_applicable` (`null`). The classification function is shared with the alternative-policy diff (`compare.classify(recorded, recomputed | None)`), and a property test fixes its semantics (section 13).

### 4.4 Alternative-policy evaluation (RP-03)

Input: `task_id`, `policy_version_id` (selected). The selected version must exist (404), must have a compiled IR (422 `policy_version_not_compiled`) and must pass the integrity check (409). Per call:

| Recorded | Selected pre outcome | Pre row | Post row |
|----------|----------------------|---------|----------|
| guard rejection | not evaluated | `changed = null`, note guard | none |
| pre evaluated, call executed (post recorded) | `allow` | `changed` tri-state | evaluate stored post input under the selected IR, `changed` tri-state |
| pre evaluated, call executed | `deny` or `require_approval` | `changed = true` | `not_reached` (`null`) |
| pre evaluated, call not executed (no post) | `allow` | `changed = true` | `not_observable` (`null`): no result was ever recorded |
| pre evaluated, call not executed | not `allow` | `changed` tri-state | none |

Row flags: `same_version_as_recorded` (recorded `policy_version_id` equals the selected one), `approval_bound_to_recorded_version` (stored `approval.present` is true; the evaluator compares binding hashes that both come from the stored input, so it would count the approval as satisfied, although HA-07 says it would not apply under another version), and `evaluator_version_differs` (about the recorded side).

Summary: `compared`, `changed`, `unchanged`, `not_applicable`, and an outcome transition count such as `{"allow->deny": 2}`. The response carries `kind: "alternative_policy_evaluation"` and the label "Stored decision inputs evaluated under policy version `<key>` v`<n>` (IR `<hash>`), read from the version history. No policy was activated or changed." The reproducibility check carries `kind: "reproducibility_check"` and the label "Each stored input re-evaluated under the policy version recorded with it. This checks reproducibility; it does not test another policy."

### 4.5 Evidence check (RP-06)

1. **Span.** `lo` and `hi` are the lowest and highest `seq` of the task's events. `hi` extends to the first checkpoint `seq_through >= hi`, if one exists. If `hi - lo + 1` is at most the span bound (proposed 100,000 events), the bundle holds the contiguous range `[lo, hi]` and the checkpoints with `seq_through` inside it. Otherwise the bundle holds the task's events only, as a non-contiguous scope, with the warning "continuity not checked: span exceeds the bound".
2. **Build.** The pure part of `evidence/service.py` `export_bundle` is extracted into a builder that turns rows into the four bundle files with the same manifest format. Export keeps its behaviour, including creating a checkpoint and appending `evidence.exported`. Replay calls only the builder, so it creates no checkpoint and appends no event.
3. **Verify.** `ab_verifier.verify.verify_files(files, trusted_key_hex=None)` is the new in-memory entry point; `verify_bundle(path)` reads the files and delegates to it, and the CLI is unchanged. Mapping: report `ok` with no unsigned tail gives `verified`; `ok` with `chained_unsigned > 0` gives `partial` (EV-10, not a failure); not `ok` gives `failed` with `first_failure` seq and reason; `BundleFormatError` gives `malformed`. How the verifier reports a range whose first `prev_hash` is not genesis is taken from its report as a warning and is shown, not hidden.
4. **Cross-check.** For each decision row, the chained decision event of the same call and phase must carry the same `outcome`. For pre decisions, its `ir_hash` must equal the row's `ir_hash` and its `args_hash` must equal `tool_calls.args_hash`. For each policy version evaluated, `sha256(canonical_bytes(ir))` (the compiler's hash, `policy/compiler.py`) must equal `policy_versions.ir_hash` and the `ir_hash` in that version's chained `policy.published` event. A mismatch gives `failed` with `source: "crosscheck"` and the decision or version id.

The evidence block is part of every replay response, and the UI shows it before the results (RP-R15).

## 5. API contracts

Routes in `api/routers/evidence_read.py`, all GET in the read-only `/v1/replay` namespace:

| Route | Proposed roles | Returns | Criteria |
|-------|----------------|---------|----------|
| `GET /v1/replay/tasks/{task_id}/timeline` | all six roles | task, events, calls, gaps, evidence | RP-01, RP-04, RP-06 |
| `GET /v1/replay/tasks/{task_id}/reproduce` | all six roles | reproducibility rows and summary, evidence | RP-02, RP-04, RP-06 |
| `GET /v1/replay/tasks/{task_id}/compare?policy_version_id=<uuid>` | all six roles | per-call diff and summary, evidence | RP-03, RP-04, RP-06 |
| `GET /v1/replay/policy-versions` | all six roles | versions with a compiled IR (`id`, `policy_key`, `version`, `status`, `ir_hash`) | RP-03 |

The proposed roles match the existing reads of the same data (`GET /v1/events`, `GET /v1/calls/{call_id}`, `POST /v1/calls/{call_id}/re-evaluate`, `GET /v1/policies/{pid}` are all six roles), so replay exposes nothing new (open question 2). The fourth route is added only if `GET /v1/policies` does not already list status and IR hash per version (checked in T-RP-09). Each route gets its row in `docs/operations/permissions/evidence.md` in the same change.

Validation: `task_id` and `policy_version_id` are parsed as UUIDs in the handler. Query parameters are validated by a Pydantic model with `model_config = ConfigDict(extra="forbid")` built from `request.query_params`, so unknown parameters are rejected. The app has no handler that maps FastAPI's own validation errors to `{"code", "detail"}`, so handlers raise `HTTPException` themselves.

Response sketch (`reproduce`; `timeline` and `compare` share the `task`, `mode`, `evidence` and `limitations` fields):

```json
{
  "task": {"id": "uuid", "state": "completed", "agent": "name"},
  "mode": "analytical",
  "kind": "reproducibility_check",
  "label": "Each stored input re-evaluated under the policy version recorded with it. ...",
  "evaluator_version_now": "1.0.0",
  "rows": [
    {"call_id": "uuid", "call_seq": 1, "tool": "filesystem__read_file", "phase": "pre",
     "recorded": "allow", "recomputed": "allow", "reproduced": true, "note": null,
     "rule_ids_recomputed": ["allow-public"], "policy_version_id": "uuid", "ir_hash": "hex",
     "evaluator_version_recorded": "1.0.0", "evaluator_version_now": "1.0.0", "flags": []}
  ],
  "summary": {"reproduced": 4, "diverged": 0, "not_applicable": 1},
  "evidence": {"status": "verified", "source": null, "scope": "span",
               "checked": {"from_seq": 120, "to_seq": 400, "events": 281, "checkpoints": 3},
               "first_failure": null, "chained_unsigned": 0, "key_trust": "bundle_supplied",
               "warnings": [], "independent": false},
  "limitations": ["Replay re-computes policy decisions. It does not re-observe the world. ..."]
}
```

Compare rows have `recorded {outcome, rule_ids, policy_version_id}`, `selected {outcome, rule_ids} | null`, `changed`, `note` (`not_reached`, `not_observable`, guard, or null) and `flags`.

Errors, all as `{"code": "...", "detail": "..."}`:

| HTTP | Code | When |
|------|------|------|
| 401 | `unauthenticated` | no session (from `authz`) |
| 403 | `forbidden` | role not allowed (from `authz`) |
| 404 | `task_not_found`, `policy_version_not_found` | unknown id |
| 409 | `policy_version_integrity_failed` | the selected IR does not match its `ir_hash` or its `policy.published` event |
| 422 | `invalid_id`, `unknown_parameter`, `invalid_parameter` | malformed input |
| 422 | `policy_version_not_compiled` | selected version has no IR (draft) |
| 422 | `task_too_large` | over the bounds; `detail` names the limit |
| 503 | `replay_unavailable` | database error or statement timeout; no partial result |

## 6. Event contracts

Analytical replay appends no ledger event: it changes no state and its transaction is read-only. Proposed new event types, only if the decisions choose them (lower-case dotted, listed in the pull request, no reuse of existing names):

| Event | When | Payload |
|-------|------|---------|
| `replay.recorded` | D-2 chooses persisted runs | `replay_run_id`, `task_id`, `mode`, `policy_version_id`, `result_hash`, `evidence_status`, operator id |
| `replay.live_requested` | RP-05 request | `approval_id`, `original_call_id`, `args_hash`, requester id |
| `replay.live_executed` | RP-05 execution submitted | `approval_id`, `original_call_id`, `new_call_id` |

Approval decisions for RP-05 reuse `approval.decided` and `approval.consumed` if D-3 option A is chosen. No payload carries tool arguments or results; hashes only.

## 7. State machines

Analytical replay has no state machine: it is stateless and each request recomputes its result.

Live re-execution (RP-05, blocked), proposed on the existing approval state machine with `kind = 'replay_live'`:

```mermaid
stateDiagram-v2
    [*] --> pending: replay.live_requested
    pending --> approved: approver, not the requester
    pending --> rejected
    pending --> expired
    pending --> cancelled
    approved --> consumed: re-execution submitted to the gateway pipeline
    approved --> expired
    consumed --> [*]
    rejected --> [*]
    expired --> [*]
    cancelled --> [*]
```

Binding: `SHA-256(JCS({kind: "replay_live", original_call_id, task_id, tool, args_hash, grant_hash, policy_version_id}))` with the active policy version at request time, so the approval covers exactly one re-execution of one recorded call (security invariant 6). The re-executed call is a new `tool_calls` row that goes through the whole pipeline, including a current deny prevailing (HA-07). It is never a replay-side upstream call. Terminal states are final, and illegal transitions raise.

## 8. Dependencies

| Dependency | Use | Owner |
|------------|-----|-------|
| `policy/evaluator.py` `evaluate_safe` | re-evaluation, same function as the gateway | Hamza (read-only use) |
| `policy/compiler.py` `EVALUATOR_VERSION`, IR hash | version label, IR integrity | Hamza (read-only use) |
| `evidence/service.py` | extract the pure bundle builder from `export_bundle` | Gulshair |
| `packages/verifier` | new `verify_files`; `ab-verifier` is already a dependency of `agent-boundary-api` | Gulshair |
| `api/deps.py` `authz`, `persistence/db.py` | authorization, transactions | Hamza (use only) |
| `observability/metrics.py` | `ab_replays_total` counter | Hamza (D-7) |
| Web: `@/lib/api`, `@/components/ui`, `@/lib/access`, TanStack Query keys with the area prefix required by `docs/engineering/parallel-development.md` line 58: `["evidence-replay-timeline", id]`, `["evidence-replay-reproduce", id]`, `["evidence-replay-compare", id, versionId]` | UI | Hamza (use only) |
| `human-authorization` approvals | RP-05 only | Hamza |

No new third-party dependency, no environment variable and no lockfile change.

## 9. Security considerations and threat notes

| Threat | Control | Test |
|--------|---------|------|
| Replay used to execute tools or reach upstreams | No upstream client in replay code; GET-only namespace; read-only transaction | Structural scan and tripwire test (RP-04); upstreams stopped (RP-01) |
| Replay used to change or activate policy | Reads stored IR only; no POST; read-only transaction | `policy_versions` and `policy_activation` byte-identical before and after (RP-03) |
| Tampered `decisions` rows (not chained) | Cross-check of outcome, `ir_hash` and `args_hash` against chained events; flag | Induced row change flags the task (RP-06) |
| Tampered stored IR | Recompute the IR hash and compare with the row and the chained `policy.published` event | Induced IR change gives 409 and a flag (RP-06) |
| Tampered or deleted events | Verifier over the contiguous span: hash recomputation, links, checkpoint signatures | Induced corruption flags the task with its first failing seq (RP-06) |
| Misleading presentation | Required labels: reproducibility check versus alternative-policy evaluation; "nothing was activated"; null is never shown as diverged | Playwright label assertions (RP-02, RP-03) |
| Resource exhaustion through large tasks | Counts before loading, `task_too_large`, statement timeout, evaluator step counter | Oversized task refused (RP-01) |
| Data exposure | Returns only data the same roles already read; no upstream result bodies exist to return | Permission rows and route authorization tests |
| Untrusted stored content shown in the UI | Rendered as text through React and the `Json` component, never interpreted | Playwright with a fixture argument containing markup |
| Live re-execution repeats a side effect or reuses an approval (RP-05) | Bound, single-use approval by a separate operator; normal pipeline; current policy applies | RP-05 negative tests (blocked) |

Stated limits: the evidence check is the service checking its own records (`key_trust: bundle_supplied`), not independent verification. Decision inputs are only partly bound to evidence (requirements, Limitations). Out of scope, as for the whole system: a compromised host, database superuser plus signing key, and side channels.

## 10. Failure modes

| Failure | Detection | Behaviour | Test |
|---------|-----------|-----------|------|
| Missing events | Gap rules (section 4.2) | Listed under `gaps`; the affected rows are marked; nothing is filled in | RP-01: rows inserted directly in the test database without events, labeled as an induced fault |
| Evidence verification failure | Verifier report not `ok`, or a cross-check mismatch | Task flagged `failed` with first failing seq and source; results returned and marked | RP-06: induced corruption, as the T-EV-11 self-check test does |
| Malformed bundle | `BundleFormatError` | Flag `malformed` | RP-06 unit test on the builder and verifier |
| Evaluator version mismatch | Recorded version differs from `EVALUATOR_VERSION` | Row computed and labeled "different evaluator version"; a divergence is counted with that label | RP-02: decision row with an induced different version |
| Missing policy version | Null `policy_version_id` or no IR | `null` with note "no policy version recorded"; never `false` | RP-02 |
| Selected version missing or not compiled | Lookup | 404 or 422 | RP-03 |
| Policy IR integrity failure | Hash recomputation (section 4.5) | Reproducibility rows `null` and task flagged; compare refuses with 409 | RP-06 |
| Oversized task | Counts read first | 422 `task_too_large`; no partial result | RP-01 |
| Span too large for continuity | Span size | Task-scope bundle with a warning; not reported as verified | RP-06 unit test |
| Evaluator raises on a stored input | `evaluate_safe` | Recomputed `deny` or `withhold` with `evaluator_error` (GR-04); divergence if the recorded outcome differs | RP-02 unit test |
| Database down or statement timeout | Exception | 503 `replay_unavailable`; `ab_replays_total{result="error"}` | Integration with a short induced timeout |
| Task still running | Task state | `in_progress` labels; one consistent snapshot | RP-01 |
| Upstream request attempted | Upstream access log | Test fails | RP-04 |

## 11. Observability

- `ab_replays_total{mode,result}` counter, one increment per replay request. `mode`: `analytical` (and `live` after RP-05). `result`: `ok`, `diverged` (a reproducibility check with at least one `false`), `evidence_failed` (flagged task), `refused` (4xx) or `error` (5xx). A changed outcome in an alternative-policy evaluation is an expected result and counts as `ok`.
- One structured log line per request: route, task id, result, row counts, duration in ms. No decision input, argument or envelope content, so the stack's canary check applies (NF-05).
- No new alert rule. Chain failures are already alerted by the evidence self-check job.

## 12. Decisions needed from Hamza

| ID | Decision | Proposal |
|----|----------|----------|
| D-1 | Contract conflict: product requirements say `POST /v1/replays` (mode `analytical` or `live`), but `/v1/replay` is GET-only (`READ_ONLY_PREFIXES`, `test_router_registry.py`) | Analytical replay as the GET routes in section 5. Amend the product requirements module 10 contracts line accordingly (Hamza's file) |
| D-2 | Persisted `replay_runs` records (the product requirements list them under persistence) | None in P1: results are a pure function of stored rows, IR and evaluator version. If wanted: a migration with the next free migration number, assigned by Hamza (develop's `parallel-development.md` lists `0006` as next at `fdb5e45`; section 3), plus a POST route in a writable namespace outside `/v1/replay` |
| D-3 | Where live re-execution goes: route namespace (for example a new evidence-area namespace such as `/v1/replay-executions`, or a core route such as `POST /v1/calls/{call_id}/live-replay`) and approval storage | Option A: reuse `approvals` with a `kind` column (section 3), so one approval mechanism serves both. Needs a migration and router-table change by Hamza |
| D-4 | Authority for live re-execution: the original task has usually ended, so which task and grant authorize the new call, and which roles request and approve | A new short-lived task issued by `task_issuer` with a grant limited to the one tool, requested by `task_issuer`, approved by `approver`, never the same operator |
| D-5 | Test file ownership: `apps/api/tests/unit/` and `apps/api/tests/security/` are not in Gulshair's paths, and only `tests/integration/test_replay.py` is | Add `apps/api/tests/unit/test_replay_*.py` and `apps/api/tests/security/test_replay_*.py` to Gulshair's patterns in `file-ownership.json`. Fallback: keep database-free tests in `test_replay.py` |
| D-6 | Evidence binding of decision inputs: `policy.decided` and `guardrail.post_decided` carry no hash of `decisions.input` | Optional: add `input_hash` to both payloads in `gateway/pipeline.py`, so replay can prove its inputs are the recorded ones. Without it, the limit stays documented |
| D-7 | Where `ab_replays_total` is defined, and whether the replay bounds become `Settings` fields | Counter added to `observability/metrics.py` by Hamza; bounds as module constants (no new environment variable this phase) |

## 13. Test plan

Planned test names. None of these exist yet.

| Criterion | Test | File |
|-----------|------|------|
| RP-01 | `test_timeline_reconstructs_with_upstreams_stopped`: run a task with allowed, denied, guard-rejected, approval-held and redacted calls; stop the upstream pool; the timeline event set equals `GET /v1/events` for the task; gaps empty | `apps/api/tests/integration/test_replay.py` |
| RP-01 | Gap detection on induced rows; running task shows `in_progress`; oversized task 422 | same |
| RP-01 | Hypothesis: every input event appears exactly once, in `seq` order, for any input order | unit (D-5) |
| RP-02 | `test_reproduce_matches_re_evaluate_endpoint`: every row equals `POST /v1/calls/{call_id}/re-evaluate` | integration |
| RP-02 | Induced divergent decision row gives `false` and `diverged = 1`; guard rejection gives `null`, never `false`; induced evaluator version labeled | integration |
| RP-02, RP-03 | Hypothesis on `classify`: `null` exactly when no recomputation ran, `false` only when one ran and differed; diff independent of row order (as GR-03) | unit (D-5) |
| RP-03 | `test_compare_reports_per_call_diff_and_activates_nothing`: a stricter published version turns an allowed read into a deny; its post row is `not_reached`; a call denied under the recorded version but allowed under the selected one has a `not_observable` post row; approval flag present; `policy_versions` and `policy_activation` byte-identical before and after; draft 422, unknown 404 | integration |
| RP-04 | `test_analytical_replay_makes_no_upstream_request`: record the upstream access-log length, call every replay route, and fail on any new record | integration |
| RP-04 | Structural scan: `replay/` and the replay handlers import no `mcp`, `agent_boundary.gateway`, `httpx`, `socket`, `subprocess` or `asyncio.subprocess`, and never reference `state.pool` or `UpstreamPool` | security (D-5) |
| RP-05 | Blocked: request without approval refused; requester cannot approve; approval for another call or changed arguments refused (as HA-04); second use refused (as HA-03); events carry requester and approver (as HA-10); a current deny prevails (as HA-07) | integration, after D-3 and D-4 |
| RP-06 | Induced event corruption flags the task with the first failing seq; induced `decisions` row change and induced IR change flag it with source `crosscheck`; an untampered task is `verified`; an unsigned tail is `partial` (EV-10) | integration |
| RP-06 | `verify_files` and `verify_bundle` give identical reports on the shared vectors (EV-03, EV-04 corpus unchanged) | `packages/verifier/tests/test_verify.py` |
| RP-01, RP-02, RP-03, RP-06 | Playwright against the real stack: displayed events equal the API's; `null` shown as not applicable; required labels; flag shown first; keyboard scrubber; axe | `apps/web/tests/e2e/replay.spec.ts` |
| RP-01 | Vitest for `buildTimeline` grouping and label mapping | `apps/web/tests/unit/replay.test.ts` |
| Non-functional | Benchmark: 1,000-call task through the real stack, method and hardware reported | `test_replay.py` benchmark marker, report in `docs/verification-reports/` |
| V-12 | Live procedure with upstream containers stopped, then a comparison with a stricter version | `docs/verification-reports/` |
