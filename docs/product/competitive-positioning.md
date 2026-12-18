# Competitive Positioning

Status: **proposed differentiation, not validated.** No market survey of specific vendors or open-source projects has been done, and the sandbox cannot browse most sites. This document compares product *categories* on how they work. Before external use, a dated review of named products must be added, and every row below must be re-checked.

Agent Boundary makes no claim to be the first or only solution. Open-source and commercial MCP gateways and agent governance products exist and have not been assessed here.

## Categories compared

| Category | What it does well | Gap relative to the agent-control problem | Agent Boundary approach (proposed) |
|----------|-------------------|-------------------------------------------|-------------------------------------|
| Conventional API gateways (for example Kong, Envoy based) | Authentication, rate limiting, routing, TLS | Do not understand MCP semantics such as tool discovery or per-task grants. Authorization is per client or route, not per task | MCP-aware interception: pinned tool schemas, per-task grants, argument constraints |
| Static RBAC / IAM | Mature, auditable, standard | Roles are standing and coarse. Authority does not shrink to the task and does not expire with it | Task-bound grants intersected with a versioned policy ceiling |
| Standalone AI guardrails (prompt and output filters) | Detect unsafe content and some injections | Probabilistic classifiers, evaluated on text. Not an authorization boundary | Deterministic enforcement on structured calls. Filters, if added, would only add denials and never grant authority |
| Observability platforms (for example OpenTelemetry-based tracing, LLM tracing tools) | Rich traces, metrics, debugging | Record what happened. Do not prevent it, and logs are not independently verifiable | Enforcement before execution, plus hash-chained, signed evidence with an offline verifier |
| Existing agent governance products | Not assessed | Not assessed | Not claimed |

## Proposed differentiators

| ID | Differentiator | Why it might matter | Validation status | How it will be validated |
|----|----------------|---------------------|-------------------|--------------------------|
| D1 | Authority is scoped to one task and expires with it | Limits the blast radius of a confused or injected agent | Proposed | AZ-01..AZ-05, AZ-10 tests; E2E-02 |
| D2 | Approvals bind to exact normalized arguments and are single-use | Prevents "approve one thing, execute another" | Proposed | HA-03, HA-04, E2E-03 |
| D3 | Tool schema pinning with drift quarantine, and operator-written descriptions | Reduces tool-poisoning and "rug pull" risk from upstream changes | Proposed | GW-02, GW-05 |
| D4 | Decisions are replayable from stored input and policy version | Enables "what if the policy were X" without side effects | Proposed | GR-08, RP-02..RP-04 |
| D5 | Evidence is verifiable offline by a third party, with stated limits | Auditors need not trust the operator's database | Proposed | EV-01..EV-04, E2E-04 |
| D6 | Verification laboratory runs adversarial and property tests against the live boundary | Evidence that the boundary is tested, not asserted | Proposed | VL-01..VL-06 |
| D7 | Restricted analyst can investigate but cannot act | Uses AI for speed without adding authority | Proposed | AN-01..AN-04 |

No differentiator is "validated" until its criteria pass. Even then, a validated property says only that this implementation behaves that way under the documented assumptions, not that it is better than another product.

## Honest limits that shape positioning

- Enforcement applies only to traffic through the gateway.
- Tamper-evident evidence is not immutable (ADR 0004).
- Lineage sees only observable data movement.
- Container isolation shares the host kernel.
- LLM-based analysis is non-authoritative.

## Review checklist before external claims

- [ ] Dated review of named MCP gateways and agent governance products, with sources
- [ ] Each differentiator row re-checked against that review
- [ ] Each "validated" status linked to a passing test run
