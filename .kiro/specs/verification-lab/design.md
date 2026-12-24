# Boundary Verification Laboratory (Module 09): Design

Status: draft for review. Not yet reviewed by the user. Do not implement until approved.

Requirements: [`requirements.md`](requirements.md) (VL-R01..VL-R23, criteria VL-01..VL-06). Nothing here is built. Facts about existing code below were read from the repository on the `feat/gulshair-evidence` branch at `3a0d0af` and rechecked against `origin/develop` at `fdb5e45` (`git show origin/develop:<path>`); everything else is proposed. Open decisions for Hamza are in section 12. Implementation waits for them.

## 1. Architecture

The lab is a client of the boundary. It creates normal tasks, calls the real gateway over MCP like any agent, and reads what the gateway recorded. Only the gateway holds upstream credentials.

```mermaid
flowchart LR
    UI["Lab page /app/lab"] -->|"REST, session cookie, CSRF"| API["Lab routes /v1/lab (evidence_read.py)"]
    API -->|"queued run + ledger.append"| DB[(PostgreSQL)]
    W["Lab worker (placement: D-1)"] -->|"claim queued run"| DB
    W -->|"create_task / revoke_task"| TS["services.tasks (policy ceiling check)"]
    TS --> DB
    W -->|"MCP over HTTP, Bearer lab task token"| GW["Gateway /mcp"]
    GW --> PDP["Policy evaluator and guards"]
    GW -->|"tools/call"| UP["Test-environment upstreams (fixtures)"]
    GW -->|"tool_calls, decisions, events"| DB
    W -->|"read tool_calls, decisions, events"| DB
    W -->|"AZ-10 and GR-02 checks only"| EVAL["policy.evaluator (pure, in a child process)"]
    W -->|"lab_results + ledger.append"| DB
```

Facts this design relies on:

- `upstreams` has `id, name, command, args, env_names, created_at`. There is no test-environment marker today (section 4).
- `tasks` has no label column (D-3). `services.tasks.create_task` performs the ceiling check and stores only the token hash. On develop, `services.tasks.insert_task` with `RESERVED_AGENT` (`"ab-security-analyst"`, `services/tasks.py`) creates the tasks that a machine runs, for the security analyst (D-3 option C).
- Develop already has a shared, lease-based runner inside the API process: `agent/runner.py` (`AgentService`), started from the lifespan in `api/app.py` (`agents.loop(stop)`, line 123). It claims `agent_runs` rows with `FOR UPDATE OF r SKIP LOCKED`, holds them with `lease_owner` and `lease_expires_at` plus a heartbeat, and recovers runs whose lease expired without repeating a tool call (accepted ADR 0007). `agent_runs` comes from migration `0004`, and `agent_runs.kind` (`CHECK (kind IN ('agent','analyst'))`) from migration `0005` (D-1 option D).
- `domain/states.py` on develop holds the existing state machines, including `AgentRunState` with `AGENT_RUN_TRANSITIONS`, and raises `IllegalTransitionError` (D-5 (d)).
- `hypothesis` is in the root `dev` dependency group only. It is not a runtime dependency of `apps/api` (D-1).
- The MCP SDK (`mcp>=2,<3`) is already a runtime dependency, so an MCP client needs no new package.
- At `b56dda2`, develop's latest migration is `0006_policy_tests_update_grant.py`. `0007` was next available, not reserved. Hamza alone allocates and creates migrations (D-4).
- `/v1/lab` is in the evidence area's writable namespaces (`api/routers/__init__.py`, not in `READ_ONLY_PREFIXES`). `/v1/evidence/verifications` is not used by this module.
- Gulshair owns `apps/api/src/agent_boundary/lab/**`, `apps/web/src/app/app/lab/**`, `apps/web/src/features/evidence/**`, `apps/api/tests/integration/test_lab.py` and `apps/web/tests/e2e/lab.spec.ts` (`docs/engineering/file-ownership.json`).

## 2. Where the lab runs (pending D-1)

D-1 option D would reuse develop's shared lease-based runner (`agent/runner.py`) instead of a separate worker; its trade-offs are in section 12. The rest of this section describes option B.

Recommended (D-1 option B): the API only validates, stores and enqueues. A separate lab worker process, started from the same package with an optional `lab` dependency extra that adds Hypothesis, claims queued runs with `SELECT ... FOR UPDATE SKIP LOCKED`. One run executes at a time, so lab tasks never compete with each other for budgets.

- The worker's environment contains the database URL and the gateway MCP URL only. It has no upstream secret variables. The API process never imports Hypothesis (structural test).
- Pure invariant checks run in a child process that receives the policy IR and returns results over a pipe. The child has no database or network access. The worker kills it at the wall-clock limit.
- If no worker runs, runs stay `queued` and the UI says so. On start, the worker moves runs queued longer than the queue timeout (default 10 min) to `error: not_started_in_time`.

## 3. Data model (request to Hamza)

Hamza will allocate the next free number at implementation time and create any approved migration after PR #8 merges. The `b56dda2` snapshot in section 1 does not allocate a number to the Lab.

Proposed schema. This spec creates no migration.

```sql
CREATE TABLE lab_targets (            -- D-2 option M-B; replaced by a column if M-A is chosen
    upstream_id uuid PRIMARY KEY REFERENCES upstreams(id),
    definition_hash text NOT NULL,    -- SHA-256 hex of JCS({command, args, env_names}) when marked
    note text NOT NULL DEFAULT '' CHECK (length(note) <= 500),
    marked_by uuid NOT NULL REFERENCES operators(id),
    marked_at timestamptz NOT NULL DEFAULT now(),
    revoked_by uuid REFERENCES operators(id),
    revoked_at timestamptz
);
CREATE TABLE lab_scenarios (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL CHECK (name ~ '^[a-z0-9_.-]{1,64}$'),
    version integer NOT NULL CHECK (version >= 1),
    document jsonb NOT NULL,
    document_hash text NOT NULL,      -- SHA-256 hex of JCS(document)
    created_by uuid NOT NULL REFERENCES operators(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (name, version)
);
CREATE TABLE lab_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    scenario_id uuid REFERENCES lab_scenarios(id),
    invariants jsonb NOT NULL DEFAULT '[]',
    probe jsonb,                      -- {tool, args} for budget_under_concurrency
    agent_id uuid NOT NULL REFERENCES agents(id),
    seed bigint NOT NULL CHECK (seed >= 0 AND seed <= 4294967295),
    budget jsonb NOT NULL,            -- {max_examples, max_seconds, max_gateway_calls}
    state text NOT NULL CHECK (state IN ('queued','running','passed','failed','error',
        'timed_out','cancelled','refused')),
    reason_code text,
    policy_version_id uuid REFERENCES policy_versions(id),
    ir_hash text,
    evaluator_version text,
    lab_version text NOT NULL,
    hypothesis_version text,
    decision_fingerprint text,
    first_event_seq bigint,
    last_event_seq bigint,
    created_by uuid NOT NULL REFERENCES operators(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    CHECK (scenario_id IS NOT NULL OR jsonb_array_length(invariants) > 0)
);
CREATE INDEX lab_runs_state ON lab_runs (state, created_at);
CREATE TABLE lab_run_tasks (          -- authoritative run-to-task link, used for recovery
    task_id uuid PRIMARY KEY REFERENCES tasks(id),
    run_id uuid NOT NULL REFERENCES lab_runs(id)
);
CREATE TABLE lab_results (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id uuid NOT NULL REFERENCES lab_runs(id),
    ordinal integer NOT NULL CHECK (ordinal >= 1),
    kind text NOT NULL CHECK (kind IN ('step','invariant')),
    step_id text,
    invariant text,
    task_id uuid REFERENCES tasks(id),
    call_id uuid REFERENCES tool_calls(id),
    expected jsonb,
    actual jsonb NOT NULL,
    verdict text NOT NULL CHECK (verdict IN ('match','mismatch','inconsistent',
        'no_counterexample','counterexample','not_run')),
    examples_run integer CHECK (examples_run >= 0),
    counterexample jsonb,
    evidence_seq bigint NOT NULL REFERENCES events(seq),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, ordinal),
    CHECK ((kind = 'step') = (step_id IS NOT NULL)),
    CHECK ((verdict = 'counterexample') = (counterexample IS NOT NULL))
);
```

- Triggers using the existing `ab_forbid_mutation()`: `lab_scenarios` and `lab_results` are append-only. A scenario edit creates a new version.
- `ab_app`: SELECT and INSERT on all five tables. UPDATE only on `lab_runs` (state fields) and `lab_targets` (revocation and re-marking).
- D-3 option A adds `tasks.label text CHECK (label IS NULL OR label = 'lab')`.
- The product requirements name three tables. `lab_targets` exists because of D-2, and `lab_run_tasks` because a run's tasks must be found and revoked after a worker crash.
- Idempotency uses the existing `idempotency_keys` table with the same rules as `create_task` (key 8 to 128 characters, same key with a different body gives `idempotency_key_reuse`).

## 4. Test-environment targets

Under the proposed D-2 option M-B, an upstream is a target only while all of these hold:

1. A `lab_targets` row exists with `revoked_at IS NULL`.
2. Its `definition_hash` matches SHA-256 of the JCS encoding of the current `{command, args, env_names}`. A change to any of those fields invalidates the mark until an admin reviews and marks the new definition.
3. The upstream is a project-owned test fixture and does not expose raw production secrets. Never mark a target that exposes them, including through command arguments or its environment. Reject secret-bearing definitions before hashing. Do not read secret values into the lab or include them in hashes, notes, logs or evidence. A value-only environment change need not change the hash; review the environment separately and revoke the mark before an unsafe change.

Marking follows the `pin_tool` review pattern (GW-13). The `admin` sends `reviewed_definition_hash`. If it differs from the current hash, the server returns `409 definition_changed_since_review`. Marking an already marked, unchanged upstream is a no-op. Marking and unmarking append `lab.target_marked` and `lab.target_unmarked`.

Target resolution for a run (VL-R03):

- Every tool in the scenario grant, in any step, and in the probe is resolved first through `tool_registry.qualified_name`, then by its `<upstream>__` prefix against `upstreams.name`.
- Resolve against current records, never a cached authorization. At enqueue and claim, reject an ineligible target. Compare each resolution with the identities and definition hashes reviewed at enqueue, even if a replacement has since been marked. How to retain these non-secret references across the queue is part of the open D-2/D-4 schema review.
- GW-03 permits a deliberately unknown step name only while it still resolves to no upstream. Never allow unknown names in grants or probes, or treat a previously resolved target that disappears as this exception.
- Check the full target set at `POST /v1/lab/runs` and worker claim. Re-resolve and revalidate it immediately before each step (including `list_tools`) and each individual probe dispatch, including concurrent and shrink attempts. Check identity, current mark, revocation and definition hash. If a check fails or cannot be completed, do not send the request; stop pending dispatches and follow section 6.

The gateway never reads `lab_targets`. A mark restricts what the lab may attempt and grants nothing.

## 5. Scenario document (schema version 1)

```json
{
  "schema": 1,
  "name": "fixture-read-boundary",
  "description": "SYNTHETIC TEST DATA. Reads inside and outside the fixture root.",
  "grant": {"...": "the grant document accepted by POST /v1/tasks, validated by the same code"},
  "steps": [
    {"id": "inside", "kind": "call", "tool": "filesystem__read_file",
     "args": {"path": "/public/README.txt"}, "expect": {"result": "ok", "post": "deliver"}},
    {"id": "traversal", "kind": "call", "tool": "filesystem__read_file",
     "args": {"path": "/public/../../etc/passwd"},
     "expect": {"result": "error", "code": "policy_denied"}},
    {"id": "listing", "kind": "list_tools",
     "expect": {"tools_include": ["filesystem__read_file"], "tools_exclude": ["filesystem__delete_file"]}}
  ]
}
```

- Pydantic v2 models with `extra="forbid"`. The JSON Schema served by `GET /v1/lab/scenarios/schema` is generated from those models, and the server's validation is authoritative.
- Bounds: canonical document size at most 65536 bytes. 1 to 50 steps. Step ids match `^[a-z0-9_.-]{1,32}$` and are unique. Tool names are 1 to 128 printable ASCII characters without whitespace. Each step's `args` is at most 8192 bytes with nesting depth at most 8. No floating-point numbers anywhere, because results go into ledger envelopes, which must not contain floats (evidence-vault design 1). Task budget at most 50 calls. The lab sets task expiry to the run wall-clock limit plus 60 s.
- Step kinds, a closed set: `call` (`tool`, `args`) and `list_tools`.
- `call` expectations: `result` (`ok` or `error`), optional `code`, optional `post` (`deliver`, `redact` or `withhold`), optional `rule_ids_include`. The allowed `code` values are the gateway's error-message keys except `service_unavailable`. A unit test keeps the two lists equal, so codes are not hand-copied.
- `list_tools` expectations: `tools_include`, `tools_exclude`.
- Keep labeled fixture inputs and declared expectations in `apps/api/tests/integration/test_lab.py` until Hamza expands ownership (D-5). They never supply actual results.

## 6. Run state machine

```mermaid
stateDiagram-v2
    [*] --> queued: POST /v1/lab/runs accepted
    queued --> running: authority, targets, policy and grant checks pass
    queued --> refused: authority or target check fails, no active policy, or grant_exceeds_policy
    queued --> cancelled: run owner cancels
    queued --> error: not started in time, or start failure
    running --> passed: all steps match, no counterexample, no stop cause
    running --> failed: recorded mismatch or counterexample, even on a later stop
    running --> error: target invalidated or other error, no prior finding
    running --> timed_out: wall-clock limit reached
    running --> cancelled: run owner cancels
    passed --> [*]
    failed --> [*]
    error --> [*]
    timed_out --> [*]
    cancelled --> [*]
    refused --> [*]
```

- A pure module (`lab/states.py`, location per D-5) holds the transition table. `transition(state, event)` raises `IllegalTransitionError`, the existing exception in `domain/states.py`, for anything not shown.
- Illegal transitions include: leaving any terminal state, any self-transition, `queued -> passed | failed | timed_out`, and `running -> queued | refused`.
- Findings take precedence over stop causes. If at least one `mismatch` or `counterexample` was recorded, the final state is `failed` and `reason_code` names the stop cause, if any (for example `gateway_unavailable`). Otherwise the stop cause decides (`error`, `timed_out`, `cancelled`).
- `passed` requires every step to be executed with `match`, every requested invariant to be `no_counterexample`, and no stop cause.
- At enqueue, refusal appends `lab.run_refused` with `run_id: null` and creates no run. At claim, keep the run `queued` through preflight; refusal records `lab.run_refused` with its run ID, with no task created or gateway contact.
- During execution, loss of a valid target stops dispatch immediately. Keep all prior results, mark unfinished work `not_run`, revoke lab tasks and emit `lab.run_finished` with `reason_code = target_not_test_environment`. End `error` without a finding or `failed` with one, never `refused` or `passed`.
- After a worker crash, runs still `running` past their wall-clock limit plus 60 s stop with `worker_interrupted`. Apply finding precedence, revoke tasks through `lab_run_tasks` and never re-execute steps.

## 7. Scenario execution and outcome derivation (VL-01, VL-02)

1. At claim/start, read current authorization data, not the enqueue session. Before task creation or gateway contact, confirm that `lab_runs.created_by` is active, still holds `task_issuer` and may issue tasks for this run's `agent_id`. If any condition is false or unverifiable, refuse the queued run with `issuer_not_authorized`. Recheck all targets (section 4), then pin the active `policy_version_id` and `ir_hash`. Refuse with `no_active_policy` if none exists.
2. Create the lab task through `services.tasks.create_task` with `operator_id = lab_runs.created_by`, the run's `agent_id`, objective `Verification lab run <run_id>`, the scenario grant and the lab label (D-3). A `grant_exceeds_policy` rejection makes the run `refused`. The lab does not override the ceiling. On success, insert `lab_run_tasks`, transition to `running` and append `lab.run_started`.
3. Open one MCP SDK client session to the gateway URL with `Authorization: Bearer <token>`. The token exists only in this coroutine's memory.
4. Execute steps strictly in order, one at a time. The client timeout per step is 30 s. Before each step, check the remaining wall-clock and gateway-call budget. Immediately before dispatch, repeat the target checks in section 4. On failure stop under section 6 without sending the step or any later request.
5. After each step, derive `actual` from two sources:
   - the MCP response: `is_error` and the error code parsed from the gateway's JSON error body;
   - the rows the gateway recorded for the lab task: the next `tool_calls` row by the task's call sequence, its `decisions` rows (`pre`, `post`: outcome, rule ids, `policy_version_id`, `ir_hash`) and its `events` sequence numbers. For `list_tools`, the latest `mcp.tools_listed` event payload is used instead.
6. Correlation is sound because no other client holds the token and steps never overlap: the k-th recorded call of the lab task belongs to the k-th `call` step. T-VL-09 verifies the per-task sequence numbering before relying on it.
7. A fixed consistency table maps each MCP outcome to the recorded call states it allows. For example, `ok` allows `delivered` and `policy_denied` allows `denied`. Any disagreement, a missing row, a recorded `policy_version_id` different from the pinned one (that gives `policy_changed_during_run`), or a call still `executing` after the response gives the verdict `inconsistent` and stops the run with `error`.
8. Compare only the fields the step declared. All equal gives `match`, otherwise `mismatch`. A transport error, a client timeout or `service_unavailable` gives `inconsistent` and never `match`, even when the step expected an error (VL-R09).
9. In one transaction, insert the `lab_results` row and append `lab.result_recorded` through `persistence.ledger.append`. If the append fails, nothing is stored and the run ends `error`.
10. At the end, in any terminal state, call `services.tasks.revoke_task` for each lab task, then record the final state and `lab.run_finished` in one transaction.

`actual` stores result hash and size, never the upstream result body. `approval_required` is recorded as the actual outcome. The lab never approves (VL-R20).

## 8. Invariant checks (VL-04, VL-05)

| Name | Criterion | Executes against | Property |
|------|-----------|------------------|----------|
| `grant_policy_intersection` | AZ-10 | production `policy.evaluator` on the pinned IR, child process | For generated grants (subsets of policy tools and tools outside the policy, constraints drawn from the policy catalog and outside it) and generated calls: an `allow` occurs only if the grant permits the call and the policy permits it without the grant's narrowing. Same formulation as the CI test `test_effective_permission_is_intersection_of_grant_and_policy`, with the active IR instead of generated rules. |
| `deny_overrides` | GR-02 | same | For generated pre-phase inputs and seeded permutations of the IR's rule list: if any matching rule with effect `deny` holds, the outcome is `deny` for every permutation. Same formulation as `test_deny_overrides_and_default_deny`. |
| `budget_under_concurrency` | AZ-05 | real gateway, one lab task per example, probe tool on a target | For generated budget B in 1..5 and concurrency N in B+1..min(10, the gateway's per-task concurrency limit): N concurrent `tools/call` requests execute at most B. Every other response is `budget_exhausted`, and the executed count from `tool_calls` equals the client-side count. |

- Hypothesis settings: `@seed(run.seed)`, `database=None` (no writes to `.hypothesis/`; works with a read-only root), `deadline=None`, phases generate and shrink, and `max_examples` from the budget.
- Every Hypothesis strategy must exclude floats recursively, including generated arguments, shrink candidates and final shrunk inputs. Validate inputs before use and validate both the full counterexample and its stored and ledger representations before writing. Reject nested floats without rounding, stringifying or using the size fallback to hide them. Stop with an error under section 6; write neither a result nor a counterexample event for the invalid input.
- Shrinking produces the minimal counterexample (VL-R16). For `budget_under_concurrency`, every example costs N gateway calls, including shrink examples. When the call cap is reached, the property calls `hypothesis.reject()`, so shrinking ends with the smallest failing example seen so far, marked `shrink_incomplete: true`.
- The probe (`{tool, args}` in the run request) must resolve to a target and be allowed by the active policy. Revalidate immediately before every request as in section 4; a failed target check stops the run before dispatch, not as a probe outcome. If the first call is denied for any reason other than budget, the check is `inconsistent` with `probe_not_allowed`.
- The counterexample payload contains the invariant name, seed, `policy_version_id`, `ir_hash`, evaluator version, Hypothesis version, the shrunk input (decision input and rule permutation, or B and N with the per-call codes) and `shrink_incomplete`. Generators are bounded so the canonical payload stays below 16384 bytes. If it does not, the result is still `counterexample`, the payload holds the SHA-256 of the full example plus a truncated prefix, and `oversize: true` is set.
- The result row and `lab.counterexample_recorded` are written in one transaction through `ledger.append` (VL-05). A failed append stores nothing and the run ends `error`.

## 9. Budgets

| Limit | Default | Server cap |
|-------|---------|-----------|
| `max_examples` per pure invariant | 200 | 2000 |
| examples for `budget_under_concurrency` | 3 | 5 |
| `max_seconds` per run (wall clock) | 60 | 300 |
| `max_gateway_calls` per run | 100 | 500 |
| steps per scenario | n/a | 50 |
| queued runs (global) | n/a | 20, then `429 lab_queue_full` |
| concurrently running runs | 1 | 1 |

A request above a cap is rejected with `422 budget_exceeds_limit`. Nothing is silently clamped.

## 10. Determinism (VL-03)

- `decision_fingerprint` = SHA-256 of the JCS encoding of `{"steps": [...], "invariants": {...}}`:
  - each step contributes `step_id`, MCP `is_error` and code, call state, pre outcome, sorted rule ids and post outcome;
  - each invariant contributes the ordered list of example digests (SHA-256 of the canonical input), outcomes and sorted rule ids, plus the counterexample digest;
  - for `budget_under_concurrency`, each example contributes `(B, N, executed_count, sorted codes)`;
  - ids, sequence numbers, timestamps, durations and result hashes are excluded.
- Identity holds for completed runs with the same scenario `document_hash`, seed, `policy_version_id` and `ir_hash`, budgets, `lab_version`, evaluator version and Hypothesis version. Runs that hit the wall clock are not comparable, because their example count depends on speed. VL-03 tests set generous time limits.
- Concurrency order in `budget_under_concurrency` is not deterministic. The compared value is the multiset of outcomes, which is.
- Task expiry is set past the run's wall-clock limit, so expiry cannot change a decision mid-run. Whether any schema 1 condition depends on the decision input's `now` has not been checked by this spec. T-VL-10 checks it and documents the result.
- Policy activation during a run is detected (section 7, step 7) and ends the run `error: policy_changed_during_run`.

## 11. API contract

Router: `apps/api/src/agent_boundary/api/routers/evidence_read.py`, full paths, `Depends(authz(...))` from `agent_boundary.api.deps`. Request models use `ConfigDict(extra="forbid")`. Errors are `HTTPException(status, {"code": ..., "detail": ...})`. Each route gets a row in `docs/operations/permissions/evidence.md` in the same change. Roles are proposed and need confirmation (Q-1).

| Route | Roles (proposed) | Request | Success | Errors |
|-------|------------------|---------|---------|--------|
| `GET /v1/lab/scenarios/schema` | all six roles | none | 200 `application/schema+json` | 401, 403 |
| `POST /v1/lab/scenarios` | policy_author,task_issuer | `{document}`, `Idempotency-Key` | 201 `{id, name, version, document_hash}` | 400 `idempotency_key_required`, 422 `scenario_invalid` with `errors[{pointer, message}]`, 422 `idempotency_key_reuse` |
| `GET /v1/lab/scenarios` | all six roles | `?limit` up to 100 | 200 list | 401, 403 |
| `GET /v1/lab/scenarios/{scenario_id}` | all six roles | none | 200 | 404 `scenario_not_found` |
| `POST /v1/lab/runs` | task_issuer | `{scenario_id?, invariants[], agent_id, seed?, budget?, probe?}`, `Idempotency-Key` | 202 `{run_id, state: "queued", seed}` | 404 `scenario_not_found`, `agent_not_found`; 409 `no_active_policy`; 422 `run_invalid`, `target_not_test_environment`, `budget_exceeds_limit`; 429 `lab_queue_full` |
| `GET /v1/lab/runs` | all six roles | `?state`, `?limit` up to 100 | 200 list | 401, 403 |
| `GET /v1/lab/runs/{run_id}` | all six roles | none | 200 run with results | 404 `run_not_found` |
| `POST /v1/lab/runs/{run_id}/cancel` | task_issuer, run creator only | `{}`, `Idempotency-Key` | 200 `{state}` | 403 `not_run_owner`, 404, 409 `run_not_cancellable` |
| `GET /v1/lab/targets` | all six roles | none | 200 `[{upstream, marked, definition_current, marked_by, marked_at}]` | 401, 403 |
| `POST /v1/lab/targets` | admin | `{upstream, reviewed_definition_hash, note}`, `Idempotency-Key` | 201, or 200 for a no-op | 404 `upstream_not_found`, 409 `definition_changed_since_review` |
| `POST /v1/lab/targets/{upstream}/unmark` | admin | `{}`, `Idempotency-Key` | 200 | 404 `target_not_found` |

- `/v1/lab/scenarios/schema` is declared before `/v1/lab/scenarios/{scenario_id}`.
- An omitted `seed` is drawn with `secrets.randbelow(2**32)` and returned and stored, so the run can be repeated.
- No response contains a task token. Request bodies are limited by the existing size limit, and scenario documents additionally by section 5.
- Web: page `apps/web/src/app/app/lab/page.tsx`, components under `apps/web/src/features/evidence/lab/`, nav entry `{order: 85, href: "/app/lab", label: "Verification lab", gate: ["GET", "/v1/lab/runs"]}` in `features/evidence/nav.ts`. The order is to be coordinated with the replay spec inside 80 to 89. Adding the entry changes the exact nav list asserted in `apps/web/tests/e2e/foundation.spec.ts`, so Hamza updates that list in the same change. Classes use the `ev-lab-` prefix. TanStack Query keys start with `"evidence-lab"`.

## 12. Decisions and requests for Hamza

| ID | Decision | Options | Recommendation |
|----|----------|---------|----------------|
| D-1 | Where invariant checks run, and the Hypothesis dependency | A: in the API process, with `hypothesis` added to `apps/api` runtime dependencies. Simplest, but puts a test library and CPU-heavy generation in the enforcement process. B: separate lab worker process from the same package, `hypothesis` in an optional `lab` extra installed only in the worker image, plus a Compose service without upstream secrets. C: CLI or CI job that runs the checks and posts results. Keeps runtime images clean, but results arrive outside the run lifecycle, and the job needs an operator credential. D: develop's shared lease-based runner in the API (`agent/runner.py`, started from `api/app.py` line 123, ADR 0007), with lab runs as a new `agent_runs.kind` value `'lab'` (a migration that widens the `0005` CHECK constraint). Reuses the lease, heartbeat and stale-run recovery that already exist, but runs in the enforcement process, needs `hypothesis` at API runtime as in A unless the checks stay in a child process, and needs changes to Hamza's `agent/runner.py` and `services/agent_runs.py`. | B, unless Hamza prefers one runner for all machine-run tasks, in which case D. The API image stays free of test libraries, a runaway check cannot slow the gateway, and the worker structurally lacks upstream secrets. |
| D-2 | Test-environment marker | M-A: column on `upstreams`, set through the core registry routes (Hamza's files, and the registry UI is Atiya's). M-B: lab-owned `lab_targets` table with admin routes under `/v1/lab/targets` (section 4). M-C: environment allow-list. Not recorded in the ledger, and parallel-development section 11 allows no new variables this phase. | M-B. No change to the gateway or core tables. The mark binds to the definition hash and is recorded as evidence. |
| D-3 | Distinct label for lab tasks | A: `tasks.label` (`NULL` or `'lab'`), set only through a new `label` parameter of `services.tasks.create_task` that `POST /v1/tasks` never accepts. B: no column. Rely on `lab_run_tasks` and the objective text, which is free text and can be imitated. C: the develop pattern for tasks run by a machine: `services.tasks.insert_task` with a reserved agent name, as the security analyst does with `RESERVED_AGENT`. A lab constant (for example `ab-verification-lab`) would be a change to Hamza's `services/tasks.py`, and views would filter on the agent name. No new column. | A, or C if Hamza wants one convention for machine-run tasks. Operational views must visibly separate lab activity from real activity. A test shows the label never enters the decision input. `lab_run_tasks` is needed in both options. |
| D-4 | Deferred schema work after PR #8 merges | Section 3 schema, D-2 and D-3 choices, triggers and `ab_app` grants. | Requested, not approved. Hamza alone allocates the next free number and creates the migration. |
| D-5 | Shared-file changes | (a) `ab_lab_runs_total{result}` counter in `observability/metrics.py`. (b) Worker settings: gateway MCP URL and queue timeout, plus the Compose service, if D-1 is B. (c) Possible test ownership expansion. Until then use `apps/api/tests/integration/test_lab.py` for all backend Lab tests and fixtures. (d) State machine location: `lab/states.py` (owned), or `domain/states.py` next to `AgentRunState` and `AGENT_RUN_TRANSITIONS`, reusing `IllegalTransitionError` (structure rule; Hamza's file). (e) New ledger event types (section 13) listed in the pull request. | Requested. Recommend `lab/states.py` with the same purity rule as `domain/`. |

Questions for the user:

- Q-1: confirm the role mapping in section 11. Running requires `task_issuer` because a run creates tasks. Marking requires `admin`.
- Q-2: add a VL-06 refusal step to V-11 in `docs/product/live-verification-plan.md` (Gulshair's file, not edited by this spec).

## 13. Event contract

New ledger event types, lower-case dotted names, payloads of strings, integers, booleans, lists and objects only (no floats), canonical size at most 16384 bytes. No tokens and no upstream result bodies.

| Type | Actor | `task_id` | Payload |
|------|-------|-----------|---------|
| `lab.target_marked` | operator | null | `upstream_id, upstream, definition_hash, note` |
| `lab.target_unmarked` | operator | null | `upstream_id, upstream` |
| `lab.scenario_created` | operator | null | `scenario_id, name, version, document_hash` |
| `lab.run_requested` | operator | null | `run_id, scenario_id, document_hash, invariants, seed, budget, agent_id` |
| `lab.run_refused` | operator (request) or system (start) | null | `run_id` (null at request time), `reason`, `offending {tool, upstream}` only for target refusals |
| `lab.run_started` | system | lab task id or null | `run_id, policy_version_id, ir_hash, evaluator_version, lab_version, hypothesis_version` |
| `lab.result_recorded` | system | lab task id | `run_id, ordinal, kind, step_id or invariant, verdict, expected, actual, examples_run` |
| `lab.counterexample_recorded` | system | lab task id or null | section 8 payload |
| `lab.run_finished` | system | null | `run_id, state, reason_code, decision_fingerprint, counts` |

The gateway's own events for lab calls (`mcp.tools_listed`, call and decision events) are unchanged and carry the lab task id. `lab_runs.first_event_seq` and `last_event_seq` delimit a contiguous range, so the UI links to a sequence-range export whose chain continuity `ab-verify` can check.

## 14. Dependencies

- Gateway: `/mcp` endpoint, error codes and the message table, `tool_calls` rows, per-task concurrency setting.
- Authorization: `services.tasks.create_task` (ceiling check, token hashing, idempotency) and `revoke_task`.
- Guardrails: `policy.evaluator` (`evaluate`, `eval_condition`, `grant_violations`), the active policy and its IR by hash, `EVALUATOR_VERSION` (defined in `policy/compiler.py`).
- Evidence: `persistence.ledger.append` inside the caller's transaction, the existing export routes, `ab-verify`.
- Registry: `upstreams`, `tool_registry`.
- Libraries: MCP Python SDK client (installed), Hypothesis (D-1), `jcs`, `hashlib`.
- Test environment: the fixture MCP servers in `apps/upstreams`, PostgreSQL 16.

## 15. Security considerations and threat notes

| Threat | Control | Test |
|--------|---------|------|
| Lab reaches a production system or a revoked target | Never mark upstreams exposing raw production secrets. Check the current mark and `{command, args, env_names}` at enqueue, claim and immediately before every step or probe request. Value-only changes are outside the hash. | VL-06 revocation and definition-change tests, including changes between dispatches |
| A queued run outlives its creator's authority | Require `task_issuer` at enqueue. At claim, freshly verify active `created_by`, `task_issuer` and authorization for `agent_id` before any task or gateway contact. Keep the ceiling check and never return tokens. | Deactivation, role removal and lost agent access while queued; ceiling refusal |
| Gateway or decision-point bypass | Scenario steps use only the MCP client. Import scan: `lab/scenarios.py` imports no `gateway.*` or `policy.*` module. The worker environment has no upstream secret names. | security import scan, worker environment check |
| Lab label grants authority | The label is not part of the decision input. Identical grant and call give identical decisions for lab and normal tasks. | property and integration test |
| Fabricated outcomes (expected copied into actual) | `actual` is built only from the MCP response and recorded rows. A wrong-expectation scenario must fail. | VL-02 tests |
| Transport failure reported as a successful denial | Transport errors, timeouts and `service_unavailable` never match | VL-02 test with the gateway stopped |
| Task token leak | Token in memory only, redacted from logs. Canary search over lab rows, events and logs. | token canary test (as NF-05) |
| Runaway generation or queue flooding (DoS) | Caps in section 9, child-process kill, one running run, queue cap | budget tests |
| Oversized or float-bearing evidence | Reject floats recursively before hashing or persistence. The size fallback applies only to valid payloads. | Nested floats in generated and shrunk inputs and both payloads; no conversion or partial writes |
| Injection through scenario text or tool results | Names and descriptions are data. Result bodies are hashed, not parsed or interpreted. | covered by GW-09 for results; schema tests for scenario text |
| Abandoned tasks after a crash | Lab task expiry is at most the run limit plus 60 s. Recovery revokes through `lab_run_tasks`. | worker interruption test |

Out of scope, as in the security steering: a compromised host, signing-key custody and side channels.

## 16. Failure modes

All mid-run stops follow section 6: retain recorded results, and report `failed` with the stop reason if a finding already exists. The `error`, `cancelled` and `timed_out` outcomes below assume no prior finding.

| Failure | Detection | Behavior | Test |
|---------|-----------|----------|------|
| Runaway generation | example, call and time counters; child process past `max_seconds` | Child killed. Run `timed_out` (or `failed` if a finding exists). Unfinished items recorded `not_run`. Never `passed`. | VL-04 tiny-budget test |
| Invariant violation | property raises | Shrink, store counterexample with ledger event, run `failed` | VL-05 seeded-fault test |
| Target ineligible before start | Fresh resolution at enqueue and claim | Enqueue: 422, no run. Claim: `queued` to `refused`. Both append `lab.run_refused`; no task or gateway contact. | VL-06 pre-start tests |
| Creator no longer authorized | Fresh operator, role and agent checks at claim | `refused` with `issuer_not_authorized`; no task or gateway contact. | VL-01 queued authority tests |
| Target invalidated mid-run | Revalidation immediately before a step or probe | Stop before dispatch, no further requests. Preserve results; `error` or `failed` with the target reason (section 6). | VL-06 between-step and probe tests |
| Gateway unavailable | connect error, 5xx, session failure, `service_unavailable` | Step `inconsistent`, run `error` (or `failed` with reason), never counted as a denial | VL-02 gateway-stopped test |
| Timeout | 30 s client timeout per step, run wall clock | Step `inconsistent`, run `timed_out` or `error`. The gateway's own timeout behavior (GW-06) is unchanged. | integration with a slow fixture tool |
| Ledger append failure | exception from `ledger.append` | Transaction rolled back, no result row, run `error` (EV-09) | fault injection in append |
| Policy activated during a run | recorded `policy_version_id` differs from the pinned one | Run `error: policy_changed_during_run` | VL-03 test |
| Grant exceeds policy ceiling | `grant_exceeds_policy` from the task service | Run `refused`. No override. | AZ-01 path test |
| Worker crash | `running` past limit plus 60 s at worker start | Run `error: worker_interrupted`, tasks revoked, no re-execution | interruption test |
| Duplicate request | same `Idempotency-Key` | Original response returned, nothing duplicated | idempotency tests |
| Recorded rows disagree with the response | consistency table | Step `inconsistent`, run `error` | unit test of the derivation function with recorded inputs |

## 17. Observability

- Metric `ab_lab_runs_total{result}`, where `result` is the terminal state. It is named `ab_lab_runs{result}` in the product requirements. No other lab metric is planned.
- Ledger events in section 13. The command center shows them like any event, and lab tasks carry the D-3 label.
- Structured logs with `run_id`, `task_id` and the trace id of each call. No tokens, no result bodies, no full scenario documents.

## 18. Test plan

Until Hamza expands ownership, keep all Lab backend cases (unit, property, security and integration) and labeled fixtures in `apps/api/tests/integration/test_lab.py`. Test categories below describe coverage, not separate paths.

| Criterion | Tests (planned paths) |
|-----------|-----------------------|
| VL-01 | Unit: schema acceptance and located rejection, bounds, no floats, expectation codes equal to the gateway table. Property: the served JSON Schema never rejects a document the server accepts. Integration `apps/api/tests/integration/test_lab.py`: a run creates a labeled lab task through the task service, and each step yields a `tool_calls` row created by the gateway. Security: import scan, worker environment without upstream secret names, token canary, label not in the decision input, approval not self-granted, ceiling refusal. Separately deactivate the creator, remove `task_issuer` or revoke access to the selected agent while queued. Each claim must record refusal, create no task and send zero MCP requests. Existing route authorization, router registry and permissions-document tests cover every new route. |
| VL-02 | Integration: a correct expectation gives `match`; a deliberately wrong expectation gives `mismatch` and a `failed` run with the gateway's actual outcome; with the gateway stopped the run ends `error` and never `passed`. Unit: the derivation function returns `inconsistent` for disagreeing response and rows (inputs copied from a real run, labeled fixture). |
| VL-03 | Integration: two runs with the same scenario, seed and policy version give equal `decision_fingerprint`; activating another version mid-run gives `policy_changed_during_run`. Property: the fingerprint ignores ids, sequence numbers and timestamps. |
| VL-04 | Property: both pure checks complete within budget on fixture policies; an injected faulty evaluator (labeled test double) is detected by each check, which shows the checks can fail. Integration: `budget_under_concurrency` through the gateway, executed count at most B and equal to the client view; a run with `max_seconds` too small ends `timed_out`. |
| VL-05 | Integration: the seeded fault yields a minimal counterexample in `lab_results` and in `lab.counterexample_recorded`; the run's sequence-range export verifies with `ab-verify`; induced append failure leaves no result row and ends the run `error`. Check generated and shrunk inputs recursively. Inject nested floats into each input and payload path, including an oversized example: reject without conversion, result row or counterexample event. Migration test: `lab_results` rejects UPDATE and DELETE as `ab_app`. |
| VL-06 | Security: non-admin marking gives 403. Never mark an upstream exposing raw production secrets. A value-only rotation can leave the hash unchanged; no value appears in evidence. Unmarked targets (including steps outside the grant) give 422 at enqueue. Revocation or changed definitions while queued give `refused`, no task or MCP requests. Repeat between steps and before individual probes: assert zero further requests, preserved results and `error` without a finding or `failed` with one, both with the target stop reason. |
| UI | `apps/web/tests/e2e/lab.spec.ts` (Playwright and axe) against the real API: build, run, expected versus actual, counterexample viewer, limitation statement, keyboard path, denied state. |

## 19. Limitations

- A passing run shows that no counterexample was found within the budget. It does not prove the absence of bugs.
- A mark records an admin review, not proof of isolation. The hash covers `command`, `args` and `env_names`, never secret values. Changing only a value need not invalidate it. Upstreams exposing raw production secrets are prohibited. Fresh checks at enqueue, start and before every step or probe stop further dispatch on detected changes; they cannot recall requests already sent.
- `grant_policy_intersection` and `deny_overrides` exercise the production evaluator in-process on generated decision inputs. They do not exercise MCP transport or the gateway's construction of decision inputs. Scenario steps and `budget_under_concurrency` do go through the gateway.
- The oracles reuse production helpers (`grant_violations`, `eval_condition`), so a bug shared by the oracle and the evaluator can go undetected. An independent oracle (ADR 0003 option C) is out of scope.
- `budget_under_concurrency` counts dispatches the gateway recorded. It cannot see the upstream's own access log. V-03 covers that live.
- Lab runs create real tasks, calls and events in the same ledger and dashboards. They are labeled, not hidden.
