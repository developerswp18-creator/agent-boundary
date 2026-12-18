# Specification Review

Review of the Phase 002 specifications for contradictions, unrealistic guarantees, missing authorization checks and unverifiable acceptance criteria. Performed by the authoring agent (Kiro), so it is a self-review and should be followed by an owner review. A mechanical part is automated in `scripts/check_spec_traceability.py` and `scripts/validate_docs.py` and runs in CI.

## Automated checks (run in CI and locally)

| Check | Result at review time |
|-------|-----------------------|
| All referenced criterion IDs exist in the catalog | pass (119 catalog IDs, 27 spec files) |
| Every slice, P0 and NF criterion is referenced by a spec | pass |
| Every referenced live procedure exists | pass |
| Every task has a `Verify:` clause | pass after fix 5 |
| No task is checked off | pass |
| Links, front matter, whitespace | pass |

Automated checks prove consistency of references, not correctness of content.

## Findings fixed during review

| # | Finding | Type | Fix |
|---|---------|------|-----|
| 1 | ADR 0003 required an `allow` match even after a satisfied `require_approval`, so approved calls would be denied | Contradiction | Clarified in ADR 0003 and guardrails design: a satisfied approval rule counts as the allow |
| 2 | An `exhausted` task would return `task_not_active` before the budget check, contradicting AZ-05's `budget_exhausted` | Contradiction | Error derived from task state in core-slice 3.1 |
| 3 | Call state machine modeled approval retry as a transition of the held call, but approvals reference a new call | Contradiction | `held` is terminal. Retry is a new call. Budget counts every attempt |
| 4 | HA-07 (re-evaluate on policy change) was unreachable because the binding includes the policy version | Contradiction | HA-07 reworded: a changed version means the approval does not apply. Same version re-evaluates current state |
| 5 | Slice exit task S-99 had no verification step | Unverifiable task | Added |
| 6 | 1-second policy cache staleness would let a deactivated permissive policy keep applying (fail-open window) | Unrealistic guarantee, security | Active version id read inside each call's transaction. Only the immutable IR is cached |
| 7 | E2E-02 relies on proving the upstream saw no request, but no task created upstream request logs | Missing prerequisite | Added to T-GW-03 and T-GW-04 |

## Open items (not resolved, need action before or during implementation)

| # | Item | Why it matters | Where tracked |
|---|------|----------------|---------------|
| O1 | The v2 MCP SDK hook for `tools/call` interception, per-request auth context and stateless-mode denials are not verified | The gateway design depends on them | T-GW-01, ADR 0002 |
| O2 | Per-route authorization table is not written. Roles for alert acknowledgment, evidence export, upstream pinning and topology reads are only partly stated | A missing check is a vulnerability. The enumeration test must fail on routes without a declaration | T-AZ-10, S-40, `docs/security/` |
| O3 | `/metrics` is protected only by network placement (internal network), which is an unverified deployment assumption | Metrics can leak operational detail | Add a compose network test in S-04 and S-52 |
| O4 | Failed-auth rate limiting is in-process, so it is per-instance and lost on restart | Acceptable for the single-instance slice, not for scaling | Documented limit in authorization design |
| O5 | `pnpm audit` reported 2 findings in the probe and they are not triaged | Possible vulnerable frontend dependency | S-03 |
| O6 | Task-scoped evidence exports are non-contiguous, so chain continuity is not verifiable for them | Auditors might assume more than is proven | Stated in evidence design 5 and must be shown in the UI |
| O7 | Idempotent replay of task creation cannot return the token (not stored) | Lost response requires revoke and recreate | Documented in authorization design 2 |
| O8 | Consuming an approval even when the final decision is deny is deliberate but may surprise approvers | Behavior must be visible | Documented in HA design 2 and UI text task T-HA-10 |
| O9 | Competitive positioning has not been checked against named products | Claims could be wrong | Checklist in `competitive-positioning.md` |
| O10 | Performance targets (NF-01..NF-04, GR-09) are targets, not measurements | No performance claim is allowed until measured | Benchmark tasks |

## Review of unrealistic guarantees

Checked each module's limitations section and the criteria wording.

- No criterion promises immutability, completeness of lineage, protection from kernel escape, or protection from a compromised signing key. ADR 0004 and module limitations state these.
- "Effective on the next call" for revocation and policy activation is achievable by reading state inside each call's transaction. No time bound is promised for in-flight calls.
- The restricted analyst never decides. AN criteria test containment, not accuracy.
- Replay (RP) is analytical. The criterion explicitly allows divergence reporting instead of promising reproduction for decisions that used external state.
- Positioning rows are labeled "Proposed".

## Review of missing authorization checks

Walked each endpoint and tool in the specs against a role and an object-level check.

- MCP tools: token, task state, grant, policy, budget, approval. Covered.
- Operator routes with roles stated: tasks (`task_issuer`), approvals (`approver`, separation of duties), policies (`policy_author`, `policy_publisher`), upstream pinning (`admin`). Covered.
- Gaps recorded as O2 and O3. Object-level checks on operator routes (an operator reading another operator's session data) are not applicable in the single-tenant slice. Multi-tenancy is out of scope and would need a new design.

## Review of verifiability

Each criterion has a verification type. Criteria depending on measurement (B) state that results are reported and are not pass/fail promises. Criteria depending on documentation text (EV-11, IS-06, LN-04) are verified by UI or document assertions, which is weak evidence of the underlying property and is acknowledged.

## Recommendation

Owner review of: ADR 0003 and 0005 (policy engine and slice scope), the per-module out-of-scope lists, and open items O1 to O3 before implementation of M2 begins.
