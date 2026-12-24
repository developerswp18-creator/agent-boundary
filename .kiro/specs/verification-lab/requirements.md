# Boundary Verification Laboratory (Module 09): Requirements

Status: draft for review. Not yet reviewed by the user. Do not implement until approved.

Criteria: VL-01..VL-06 in [`acceptance-criteria.md`](../../../docs/product/acceptance-criteria.md). Invariants checked: AZ-10, GR-02, AZ-05. Workflow: W8 in [`user-workflows.md`](../../../docs/product/user-workflows.md). Live procedure: V-11. Owner: Gulshair (evidence area). Priority: P1. Nothing in this module is built.

## Problem

Policies and guardrails that were never attacked give false confidence. A security engineer needs to attack the real boundary after each policy change and see, from recorded gateway behavior, whether it held.

## Users

- A security engineer holding `task_issuer` defines scenarios and starts runs.
- A `policy_author` may write scenarios but cannot start runs, because a run creates tasks.
- An `admin` marks which upstreams count as test environment.
- All six operator roles read scenarios, runs and results. An `auditor` exports a run's evidence through the existing evidence export.

## Terms

- **Scenario**: a versioned, schema-validated document with a grant request and an ordered list of typed steps. Each step declares an expectation.
- **Run**: one execution of a scenario and/or invariant checks with a seed and a budget, against the active policy version.
- **Lab task**: a normal task created by the lab through the normal task service, carrying the lab label. It has no extra authority.
- **Test-environment target**: an upstream that an `admin` has marked as test environment (design section 4). "Test environment" means the project-owned fixtures and upstreams, as defined in the acceptance catalog.
- **Invariant check**: a bounded Hypothesis property check of AZ-10, GR-02 or AZ-05 against the active policy.
- **Counterexample**: the shrunk failing input of an invariant check.

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| VL-R01 | When a scenario is submitted, the system shall validate it against the lab scenario schema (schema version 1, unknown fields rejected, sizes bounded) and shall reject an invalid document with located errors and store nothing. | VL-01 |
| VL-R02 | The lab shall execute scenario steps only as MCP requests to the real gateway endpoint, using the token of a lab task. It shall not call the policy evaluator, grant checks or upstream connectors for scenario steps. | VL-01 |
| VL-R03 | At enqueue and again at worker claim, the lab shall resolve the grant, steps and probe against the current registry. Refuse any ineligible target before task creation or gateway contact and record `lab.run_refused`. | VL-06 |
| VL-R04 | A mark shall bind to `command`, `args` and `env_names`. A change to any of them invalidates the mark until reviewed again. Secret values shall never enter the hash or evidence; changing a value alone need not change the hash. Upstreams exposing raw production secrets must never be marked. | VL-06 |
| VL-R05 | Only `admin` shall mark or unmark a target, and each change shall be recorded as a ledger event. | VL-06 |
| VL-R06 | If a target is invalid at start, the worker shall transition the run from `queued` to `refused`. Immediately before every step or probe request, the worker shall re-resolve and revalidate targets. On revocation, a changed definition or loss of eligibility, stop before dispatch, preserve past results and record the cause. Once execution has started, the run ends `error`, or `failed` if a mismatch or counterexample was already recorded (design section 6). | VL-06 |
| VL-R07 | The actual outcome of each step shall be derived from the gateway's MCP response and from the call, decision and event rows the gateway recorded for that call. The result shall store expected and actual side by side with a verdict. | VL-02 |
| VL-R08 | If the MCP response and the recorded rows disagree, or no recorded call matches the step, then the step verdict shall be `inconsistent` and the run shall end `error`. | VL-02 |
| VL-R09 | A transport failure, timeout or `service_unavailable` response shall never satisfy an expectation, including an expectation of denial. | VL-02 |
| VL-R10 | The runner shall compute every actual value from gateway output. A scenario whose expectation is wrong shall produce a `mismatch` verdict and a `failed` run. | VL-02 |
| VL-R11 | Each run shall record its seed, budgets, policy version id, IR hash, evaluator version, lab version and Hypothesis version, and a decision fingerprint that excludes ids and timestamps. | VL-03 |
| VL-R12 | For the same scenario version, seed, policy version, budgets and recorded versions, repeated completed runs shall produce identical decision fingerprints. | VL-03 |
| VL-R13 | If the active policy version changes during a run, then the run shall end `error` with `policy_changed_during_run` and shall not report a pass. | VL-03 |
| VL-R14 | The lab shall offer three invariant checks: `grant_policy_intersection` (AZ-10) and `deny_overrides` (GR-02), evaluated with the production evaluator on the active policy IR, and `budget_under_concurrency` (AZ-05), executed through the real gateway on lab tasks against a test-environment target. | VL-04 |
| VL-R15 | Every run shall be bounded by a maximum example count, a wall-clock limit and a maximum number of gateway calls, each capped by the server. If the wall-clock limit is reached, then the run shall end `timed_out` and shall not report a pass. | VL-04 |
| VL-R16 | Hypothesis generators, shrink candidates, shrunk inputs and counterexample payloads in `lab_results` and the ledger shall exclude floats at every depth. Reject violations without conversion. Store the minimal counterexample and append `lab.counterexample_recorded` through the ledger appender in one transaction, or persist neither. | VL-05 |
| VL-R17 | If a result or counterexample cannot be appended to the ledger, then the lab shall not record the result and the run shall end `error`. | VL-05 |
| VL-R18 | At claim, before creating a task or contacting the gateway, the worker shall confirm that `created_by` is active, still holds `task_issuer` and is authorized for this `agent_id`. Refuse the queued run if any check fails or cannot be confirmed. Lab tasks shall be created through the normal task service, including the policy ceiling check (AZ-01), and their calls shall pass through the same gateway pipeline and policy decision point as any task. The lab label shall not appear in the decision input. | VL-01 |
| VL-R19 | The lab shall not hold or read upstream credentials. It shall keep task tokens in memory only, never store, log or return them, and shall revoke each lab task when its run ends. | VL-01 |
| VL-R20 | A run shall never approve its own `approval_required` calls. Such a step's actual outcome is `approval_required`. | VL-01 |
| VL-R21 | Every lab route shall declare `Depends(authz(...))` with named roles, use strict request models, return `{"code", "detail"}` errors, and have a row in `docs/operations/permissions/evidence.md` in the same change. Mutating routes shall require an `Idempotency-Key`, and a repeated key with the same body shall return the original response. | VL-01 |
| VL-R22 | The UI and documentation shall state that a passing run shows no counterexample was found within the budget and does not prove the absence of bugs. | VL-04 |
| VL-R23 | The system shall count finished runs in `ab_lab_runs_total{result}` (the `ab_lab_runs{result}` metric named in the product requirements). | VL-02 |

For all mid-run stop causes, a previously recorded mismatch or counterexample takes precedence: keep `failed` and record the stop cause in `reason_code` (design section 6).

## Frontend

Page `/app/lab` with nav entry "Verification lab", order 85, gated on `["GET", "/v1/lab/runs"]`. The entry is added only when that route exists and works. The same change needs Hamza to update the exact nav list in `apps/web/tests/e2e/foundation.spec.ts`.

- Scenario builder: typed step form plus a JSON editor bound to the server schema from `GET /v1/lab/scenarios/schema`. The server's validation result is the final answer.
- Run console: state, seed, budgets, policy version, elapsed time, refresh by polling or `lab.*` events.
- Results: one row per step or invariant with expected, actual, verdict and links to the recorded call and evidence sequence numbers.
- Counterexample viewer: shrunk input, seed, policy version and IR hash, with a copyable reproduction command.
- Export: a link to the existing evidence export with task scope for the run's lab tasks (`admin`, `auditor`).
- The limitation statement from VL-R22 is visible on every result view.
- Loading, empty, error and denied states. Keyboard operable. No WebGL. 403 responses are not retried (ST-03).

## Non-goals

- No target that is not marked as test environment. No production data.
- No automatic approval of `approval_required` calls.
- No OPA differential oracle (ADR 0003 option C stays a separate, later decision).
- No checks of drafts or inactive policy versions. Pre-activation testing stays with policy tests (PS-05).
- No re-run of past runs against older policy versions. That is module 10 (`replay`).
- No scenario generation or judging by a language model.
- No load or performance testing.
- No claim that a passing run proves correctness.

## Definition of done

VL-01..VL-06 pass in CI against real PostgreSQL, the real gateway and the fixture upstreams, with negative security tests for VL-06 and the no-bypass rules. V-11 executed and reported in `docs/verification-reports/`. Decisions D-1..D-5 in design section 12 answered by Hamza before the dependent tasks start.
