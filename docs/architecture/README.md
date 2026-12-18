# Architecture

Status: **proposed, not implemented.** This page is the starting frame. Each module's `design.md` refines it, and ADRs record the decisions.

## Intended control flow

```mermaid
flowchart LR
    Agent[AI agent<br/>untrusted] -->|MCP request| GW[Gateway]
    GW --> AuthN[Authenticate agent identity]
    AuthN --> Grant[Resolve task grant]
    Grant --> PDP[Policy decision point<br/>deterministic]
    PDP -->|allow| Exec[Execute upstream call<br/>or isolated runtime]
    PDP -->|deny / error| Deny[Deny, fail closed]
    PDP -->|needs approval| Human[Human authorization]
    Human --> PDP
    Exec --> Lin[Lineage recorder]
    Exec --> Out[Output guardrails]
    Out --> Agent
    GW --> Events[(Event stream)]
    PDP --> Events
    Exec --> Events
    Events --> Evidence[(Evidence vault<br/>hash chain + signatures)]
    Events --> UI[Command center]
```

Every arrow into "Execute" is gated by the policy decision point. Denials, errors and approvals are events and evidence too.

## Planned components

| Component | Responsibility | Module |
|-----------|----------------|--------|
| Gateway | MCP-facing entry; sole holder of upstream credentials | 1 |
| Authorization engine | Task-scoped grants, expiry, revocation | 2 |
| Policy decision point | Deterministic allow/deny/approve with recorded inputs and policy version | 2, 3, 4 |
| Guardrail engine | Input/output checks on tool calls | 4 |
| Lineage recorder | Data flow edges for data seen at the gateway | 5 |
| Approval service | Bound, single-action human approvals | 6 |
| Execution sandbox | Isolated code/tool execution | 7 |
| Event pipeline | Typed events, streaming to UI and evidence | 8 |
| Evidence vault | Hash-chained, Ed25519-signed records, offline verifier | 11 |

## Cross-cutting decisions pending

- Policy engine: OPA/Rego versus an in-process evaluator (ADR 0003, to be written).
- Evidence format and canonicalization (ADR, to be written with module 11 spec).
- Event outbox and delivery semantics.
- Operator authentication approach.

See [`environment-baseline.md`](environment-baseline.md) for what could and could not be verified in the current sandbox.
