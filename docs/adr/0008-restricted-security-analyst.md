# 0008. Restricted security analyst

- Status: accepted
- Date: 2026-12-23
- Related specs: `.kiro/specs/security-analyst/`

## Context

Module 12 asks for an AI analyst that answers questions about recorded executions with citations, without being able to change anything (AN-01..AN-06). Its input includes untrusted text from stored evidence, so containment cannot depend on the prompt. The phase 005.3 runtime already provides a provider adapter, a leased runner, limits, recovery and a governed MCP path.

## Options considered

| Option | Correctness | Simplicity | Reversibility | Consistency with codebase | Notes |
|--------|-------------|------------|---------------|---------------------------|-------|
| A. Analyst reads evidence in process through service functions | Bypasses the gateway; scope enforced only by the caller | Simple | Easy | Breaks "every tool call through the gateway" (AN-01) | Rejected |
| B. Evidence MCP upstream behind the gateway, analyst under its own task grant scoped by task id and snapshot sequence | Grant, policy, budget and evidence apply to every read; scope checked in the gateway and again in the upstream | Moderate: new guards, grant constraints and an upstream | Easy | Same pattern as filesystem and postgres upstreams | Chosen |
| C. Separate analyst service with its own database credentials | Same as B | New deployment unit | Easy | New image and network | Later if isolation requires it |
| Runner: new analyst runner | | Duplicates leasing, recovery, limits | | | Rejected |
| Runner: shared runner with a run kind and a small profile | | One code path | | | Chosen |
| Upstream database access: application role | Could write | | | | Rejected |
| Upstream database access: new `ab_evidence` role, SELECT on evidence tables, read-only transactions, password generated once in the data volume | Database refuses writes and other tables | Moderate | Easy | Mirrors `ab_upstream` | Chosen |

## Decision

* Evidence tools (`evidence__*`) are known to the guards. Their grants must name `task_ids` and `through_seq`; the evaluator denies calls outside them. Only the analyst service may issue such grants; ordinary task issuance refuses them and the reserved analyst agent.
* An investigation creates, in one transaction, an analyst task (grant: evidence tools for the target's task up to the current highest sequence), an analyst run (`agent_runs.kind = 'analyst'`), an `investigations` row and a ledger event. Migration 0005.
* The shared runner sets `through_seq` itself and hides it from the model, records which identifiers each tool result contained, and on the final reply parses findings and validates every reference against the ledger within scope.
* The evidence upstream returns sanitized records: no operator identities, notes or argument values; free text redacted, bounded and marked untrusted.
* Disabled by default; requires the agent runtime's provider configuration, the evidence upstream and a policy rule allowing the tools.

## Consequences

* Each analyst read is an ordinary gateway call with decisions and evidence on the analyst task. Injected instructions cannot widen access (`test_the_analyst_cannot_act_outside_its_grant`).
* Citation validation shows existence, scope, retrieval, signing coverage and some agreement. It cannot show that an interpretation is correct; the UI says so.
* Cross-task investigation is not supported; one target task per investigation.
* Live-model quality is unverified until the owner runs the live procedure.
