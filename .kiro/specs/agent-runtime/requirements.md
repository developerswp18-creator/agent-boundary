# Agent Runtime (Phase 005.3): Requirements

Status: implemented on branch `feat/phase-005-3-agent-runtime`, disabled by default. Criteria: AG-01..AG-12. Live-model verification (AG-12) is pending the owner's provider key.

## Problem

The only MCP client so far is a test harness. The product needs a real tool-calling agent whose every action passes through the existing governed gateway, so the grant, active policy, guardrails, approvals, task budget and evidence apply to actions a model chooses.

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| AG-R01 | The runner shall reach upstreams only through `/mcp` with a per-claim task token and shall never give the model credentials. | AG-01 |
| AG-R02 | When the model requests a tool call, the system shall validate it, execute it through the gateway and return the bounded, redacted result. | AG-02, AG-03, AG-08 |
| AG-R03 | When the gateway requires approval, the run shall suspend and resume only after a human decision; approved calls shall execute once. | AG-04 |
| AG-R04 | Runs shall be owned by the task's issuer, idempotent, single per task, cancellable and visible by role. | AG-05 |
| AG-R05 | The run shall stop at its limits and at the task's budget, revocation and expiry. | AG-06 |
| AG-R06 | Run steps shall be recorded as evidence events and spans without sensitive text. | AG-07 |
| AG-R07 | If a worker is lost, the system shall never repeat an in-flight tool call. | AG-09 |
| AG-R08 | The provider adapter shall support GroqCloud and other OpenAI-compatible endpoints with bounded retries and safe errors. | AG-10 |
| AG-R09 | The runtime shall be off until the owner configures it, and shall say so in the API and UI. | AG-11 |
| AG-R10 | A manual, budgeted real-model verification shall exist and shall not run in normal CI. | AG-12 |

## Out of scope

The AI Security Analyst (AN-*), parallel tool calls, streaming model output, provider-hosted tools, cost accounting, multiple live runs per task.
