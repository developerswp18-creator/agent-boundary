# 0003. Policy model and decision engine

- Status: accepted
- Date: 2026-12-18
- Related specs: `policy-studio`, `guardrails`, `authorization`, `core-slice`

## Context

Every tool call needs a deterministic allow, deny or require-approval decision. Decisions must be replayable later from stored inputs and a stored policy version. The Visual Policy Studio must compose policies as structured data, and the evaluator must be small enough to review as part of the trusted computing base. OPA 1.23.3 was exercised in CI (`rego allow/deny evaluated by real OPA`), so it is a viable option, not a hypothetical one.

## Options considered

| Option | Correctness | Simplicity | Reversibility | Consistency with product | Notes |
|--------|-------------|------------|---------------|--------------------------|-------|
| A. OPA/Rego sidecar as the decision engine | Mature, but Rego text is the source of truth, so a visual editor must generate text | Adds a network hop and a second failure domain to fail closed on | Medium | Replay needs the OPA version pinned too | Strong ecosystem |
| B. In-process evaluator over a typed JSON policy document (AST) | Small, pure, fully property-testable; no I/O in the decision path | Python only, about one module | High: the document format is the contract, engines can be swapped | The studio edits the AST directly; replay is a function call | We own the evaluator's bugs |
| C. B as primary, with Rego export and OPA as a differential-test oracle | As B, plus independent cross-check | Extra work, later | High | Fits the verification laboratory | Proposed for P1 |

## Decision

Option B for the vertical slice. Policies are versioned, immutable, typed JSON documents (`schema: 1`). The evaluator is a pure function `evaluate(policy_ir, decision_input) -> decision` with no clock, network or randomness. Time and other context arrive inside `decision_input`.

Decision semantics: default deny; any matching `deny` rule wins; otherwise any matching `require_approval` rule wins unless satisfied by a bound approval; otherwise an `allow` match is required. A `require_approval` rule whose bound approval is present counts as an allow, so a rule requiring approval does not need a companion allow rule. Grant constraints are intersected with policy (both layers must allow).

Option C (Rego export plus OPA as an independent oracle in property tests) is planned for P1 in the verification laboratory. It is not a production dependency.

## Consequences

- The evaluator joins the trusted computing base. It requires property tests (determinism, deny-overrides, default-deny, order independence) before it is relied on.
- No Rego authoring in the slice. Users who want Rego will not get it until option C.
- Decision inputs and the compiled policy hash are stored with every decision so replay never depends on current state.
- Unknown rule types or fields in a policy document fail validation. At evaluation time, any evaluator exception produces `deny`.
