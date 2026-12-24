# Execution Replay and Policy Time Machine (Module 10): Requirements

Status: draft for review. Not yet reviewed by the user. Do not implement until approved.

Criteria: RP-01..RP-06 (all P1) in [acceptance-criteria.md](../../../docs/product/acceptance-criteria.md). Preserves GR-08. Workflow: W9 steps 1 and 2 in [user-workflows.md](../../../docs/product/user-workflows.md). Live procedure: V-12. Product section: module 10 in [product-requirements.md](../../../docs/product/product-requirements.md). Owner: Gulshair ([parallel-development.md](../../../docs/engineering/parallel-development.md)). Depends on `guardrails` (evaluator, stored decisions), `evidence-vault` (ledger, verifier), `policy-studio` (versioned IR) and, for RP-05 only, `human-authorization`.

## Problem

After an incident or a policy change, an analyst needs to see what a task did and to ask "what would the decisions have been under policy version X", without re-triggering side effects and without assuming that the stored records are intact.

## Users

Operators read replay results. An operator investigating an incident has no RBAC role of its own; it maps onto the six existing roles (`admin`, `policy_author`, `policy_publisher`, `task_issuer`, `approver`, `auditor`). The proposed roles per route are in design section 5 (open question 2). Live re-execution (RP-05) involves two different operators: one who requests it and one who approves it.

## Terms

| Term | Meaning |
|------|---------|
| Analytical replay | Reading stored events, calls, decisions and policy versions, and recomputing decisions with the deterministic evaluator. No upstream contact and no state change. |
| Timeline | The task's ledger events in `seq` order, grouped by call (RP-01). |
| Reproducibility check | Re-evaluating each stored decision input under the policy version recorded with that decision (RP-02). It checks that recorded decisions reproduce. It does not test another policy. |
| Alternative-policy evaluation | Evaluating the same stored inputs under the stored IR of another policy version (RP-03). It reads the version history only and activates nothing. |
| Divergence | A recomputation ran and its outcome differs from the recorded outcome. |
| Not applicable | No recomputation ran, for example because an argument guard rejected the call before evaluation. Reported as `null`, never as `false`. |
| Live re-execution | Executing a recorded call again against the real upstream (RP-05). It is not part of analytical replay. |

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| RP-R01 | When an operator requests the timeline of a task, the system shall reconstruct it from that task's stored `events` rows in `seq` order, grouped by call and joined with its `tool_calls` and `decisions` rows, reading only the database. | RP-01 |
| RP-R02 | The timeline shall list the gaps it can detect (a call row without its `toolcall.received` event, a call without a terminal event after its task ended, a decision row without its chained decision event, a chained decision event without its row) and shall not fill them. While the task is active, a call without a terminal event shall be labeled in progress, not as a gap. | RP-01 |
| RP-R03 | When an operator requests a reproducibility check for a task, the system shall evaluate each stored decision input with the stored IR of the policy version recorded on that decision, using the gateway's evaluator function, and shall report per decision `recorded`, `recomputed`, `reproduced`, `note`, `ir_hash`, `evaluator_version_recorded` and `evaluator_version_now`. | RP-02, GR-08 |
| RP-R04 | `reproduced` (RP-02) and `changed` (RP-03) shall each be `null` when no recomputation applies. Otherwise `reproduced` is true for equal outcomes and false for different outcomes; `changed` is true for different outcomes and false for equal outcomes. Count each `reproduced = false` as divergence. | RP-02, RP-03 |
| RP-R05 | If the recorded evaluator version differs from the current one, then the system shall still report the comparison and shall label the row "different evaluator version", so that a divergence there is shown with its likely cause rather than as proof that the recorded decision was wrong. | RP-02 |
| RP-R06 | When an operator selects another stored policy version with a compiled IR (status `published`, `active` or `archived`), the system shall evaluate each stored decision input of the task under that version's IR and shall return a per-call diff of the recorded and selected outcomes and rule IDs. | RP-03 |
| RP-R07 | Alternative-policy evaluation shall read the versioned IR only. It shall not activate, publish, compile, edit or create a policy version, and each result shall name the selected version and state that no policy was activated. | RP-03 |
| RP-R08 | The system shall never present a reproducibility check as alternative-policy testing. In an alternative-policy evaluation, a row whose recorded version equals the selected version shall be labeled "same version as recorded". | RP-02, RP-03 |
| RP-R09 | For post-phase rows under a selected version, the system shall report `not_reached` when the selected pre-phase outcome is not `allow`, and `not_observable` when the recorded call was never executed but the selected version would allow it. Replay shall never invent a tool result. | RP-03 |
| RP-R10 | When a stored input carries a satisfied approval, the selected-version row shall carry the flag `approval_bound_to_recorded_version`, because an approval bound to one policy version does not apply under another (HA-07). | RP-03 |
| RP-R11 | Analytical replay shall make zero upstream calls. Replay code shall not construct or reference an upstream client, the upstream pool or the gateway pipeline, and replay shall work while all upstreams are stopped. | RP-01, RP-04 |
| RP-R12 | Analytical replay shall not change state. Its routes shall be GET routes in the read-only `/v1/replay` namespace, and its database reads shall run in a `READ ONLY` transaction. | RP-04 |
| RP-R13 | When replay data for a task is assembled, the system shall verify the task's evidence with the standalone verifier (`packages/verifier`) over a bundle built in memory from stored rows, without creating a checkpoint or appending an event, and shall flag the task when the verifier reports a failure or a malformed bundle. | RP-06 |
| RP-R14 | The system shall cross-check each decision row against its chained event (outcome, `ir_hash`, `args_hash`) and the IR of each policy version it evaluates against that version's `ir_hash` and its chained `policy.published` event, and shall flag any mismatch. | RP-06 |
| RP-R15 | While a task is flagged, every replay response and view for that task shall show the flag before the results and shall mark the results as computed from records that failed verification. | RP-06 |
| RP-R16 | When an operator requests live re-execution of a recorded call, the system shall require an approval bound to the original call, decided by an operator with a separate role who is not the requester, consumable once, and shall record the request, the decision and the execution as evidence events. The call shall run through the normal gateway pipeline under the active policy. The future namespace is `/v1/replay-executions` and the approval kind is `replay_live`. **Blocked** pending approval storage and authorization decisions (D-3 and D-4, design section 12). | RP-05 |
| RP-R17 | If a task exceeds the replay bounds (default 5,000 decisions or 20,000 events), then the system shall refuse with `task_too_large` and shall not return a truncated result. | RP-01, RP-02, RP-03 |
| RP-R18 | Every replay route shall declare `Depends(authz(...))` with named roles, validate path and query parameters strictly (unknown query parameters rejected), answer errors as `{"code", "detail"}`, and add its row to `docs/operations/permissions/evidence.md` in the same change. | RP-01..RP-06 |
| RP-R19 | The system shall count replay requests in `ab_replays_total{mode,result}`. | RP-01..RP-06 |

## Existing behaviour preserved

`POST /v1/calls/{call_id}/re-evaluate` (core route in `apps/api/src/agent_boundary/api/routes.py`, owner Hamza, all six roles) re-runs the stored decision inputs of one call (GR-08). Per phase it returns `phase`, `recorded`, `recomputed` and `reproduced`, plus either `note` (guard rejections, where `recomputed` and `reproduced` are `null`) or `ir_hash`, `evaluator_version_recorded` and `evaluator_version_now`. The call detail page (`apps/web/src/app/app/calls/[id]/page.tsx`, owner Atiya) shows `null` as the note or "not applicable" and `false` as diverged.

This spec changes neither the endpoint nor the page. Replay applies the same tri-state per decision, and a test asserts that for every call of a task replay's `recorded`, `recomputed` and `reproduced` equal the endpoint's (T-RP-08).

## Frontend

- `/app/replay`: choose a task (list from `GET /v1/tasks`).
- `/app/replay/[taskId]`: the evidence status first (RP-06), then a timeline scrubber over events grouped by call, operable with arrow keys, Home and End, and a reproducibility column (reproduced, diverged, or not applicable with its note). The page states "analytical replay: no upstream was contacted" and lists the limitations below.
- `/app/replay/compare?task=<id>&version=<id>`: a policy version picker (versions with a compiled IR only), recorded and selected outcomes side by side per call, changed rows highlighted, flags, and the label "evaluated under stored version N; nothing was activated".
- Loading, empty, error and permission states. No animation and no WebGL. Axe: no serious or critical violations (the CC-08 bar).
- The server-side evidence check is labeled as the service checking its own records, not as independent verification. Operators allowed to export (`admin`, `auditor`) get a link to export the task and verify it in the browser (`/app/evidence/verify`, T-EV-22) or offline with `ab-verify`.
- Navigation: one entry, order 82, gated on `["GET", "/v1/replay/tasks/{task_id}/timeline"]`, added only in the change that ships the page and the route. Within the area's 80 to 89 range, 80 is Evidence, 81 is free because the Verify evidence page has no nav entry, and the verification-lab draft proposes 85; the order is confirmed against `apps/web/src/features/evidence/nav.ts` when the entry is added. The same change needs Hamza to update the exact nav list in `apps/web/tests/e2e/foundation.spec.ts`.

## Non-functional

- Target: replay of a task with 1,000 calls (timeline, reproducibility check and one comparison) completes within 10 s locally. This is a target to be measured by a benchmark that reports method and hardware (T-RP-15). It is not claimed before that measurement exists.
- Each evaluation is bounded by the evaluator's step counter (GR-04). Each replay request is bounded by the size limits in RP-R17 and a database statement timeout.

## Limitations

Kept from product requirements module 10:

- Replay re-computes policy decisions. It does not re-observe the world; results of external effects come from recorded events. Decisions that depended on external state not captured in inputs cannot be reproduced.

Found while specifying:

- Stored decision inputs live in `decisions.input`, which is not part of the hash chain. The chained `policy.decided` event carries `outcome`, `rule_ids`, `reasons`, `policy_version_id`, `ir_hash` and `args_hash`, but no hash of the full input. Replay can bind only those fields to the evidence. The rest of the input (time, budget counters, labels, grant constraints) is shown as not evidence-bound until a full `input_hash` is recorded and checked. Hamza owns that deferred work after PR #8 merges (D-6).
- Under another policy version, call labels and argument guards are not recomputed. Labels in a stored input were derived from the catalog of the recorded version, and guard rejections are reported as not applicable.
- Replay runs the current evaluator code. Earlier evaluator versions are not kept, so rows recorded under another evaluator version are labeled (RP-R05).
- The server-side evidence check uses public keys stored by the same system (`key_trust: bundle_supplied`). It detects inconsistent stored records. It is not independent verification.
- The evidence limits of ADR 0004 apply: truncation after the last checkpoint and a rewrite by someone holding the signing key are not detected.

## Replay contract and deferred integration

Analytical replay uses GET under the read-only `/v1/replay` namespace (design section 5). Hamza owns the update to the shared module 10 product contract, which still describes `POST /v1/replays`. Live re-execution is separate and blocked (RP-R16). Any persisted replay records require a separate decision (D-2). Hamza owns deferred schema work, `ab_replays_total`, `input_hash` and shared integration after PR #8 merges.

## Out of scope

Re-running argument guards or recomputing labels under another version; replay across many tasks at once; recording replay results as evidence (pending D-2); simulating upstream responses; the AI analyst (W9 step 3, module 12).

## Open questions for the user

1. Should a flagged task (RP-06) still show its replay results with the flag first (proposed), or show no results?
2. Are all six roles right for the analytical routes (proposed, matching the existing read routes for events, calls and policies), or should replay be narrower?

## Definition of done

RP-01..RP-04 and RP-06 pass in CI against real PostgreSQL and the real fixture upstreams, and the RP-04 test fails on any upstream request. The 1,000-call benchmark is measured and reported. V-12 is executed and recorded in `docs/verification-reports/`. RP-05 is done only after the open parts of D-3 and D-4 are resolved and its tests pass; until then module 10 is reported with RP-05 not available.
