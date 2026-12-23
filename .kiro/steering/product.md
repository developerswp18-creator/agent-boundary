---
inclusion: always
---

# Product: Agent Boundary

Agent Boundary is an execution control plane for autonomous AI agents. It sits between agents and the tools they call (MCP-native) and decides, deterministically and per task, what each agent may do. It records what happened as independently verifiable evidence.

This is a working hackathon prototype. It is not a mockup and not a scripted demo.

## Status

The core vertical slice and the modules with completed spec tasks are implemented and verified in CI; modules 05, 07, 09, 10 and 12, a real autonomous agent and natural-language task submission are not built. Current per-module state: `docs/product/capability-status.json`; per-task state: `.kiro/specs/*/tasks.md` (counted by `scripts/task_status.py`). Never describe a capability as working, secure, or complete in code, docs, UI copy, commits, or chat until it is implemented and its tests pass. Parallel development rules: `docs/engineering/parallel-development.md`.

## Core promises (each must be proven by tests before it is claimed)

1. Agents reach protected upstream tools only through the gateway.
2. Every tool call is authorized against a task-scoped grant, deny-by-default.
3. Policy decisions are deterministic and reproducible from stored inputs.
4. Data movement across tools is tracked, within the observable execution boundary only.
5. Evidence of decisions and executions can be verified without trusting the live system.

## Capability modules

| # | Module | Slug |
|---|--------|------|
| 1 | Universal AI Agent and MCP Gateway | `gateway` |
| 2 | Task-Bound Authorization Engine | `authorization` |
| 3 | Visual Policy Studio | `policy-studio` |
| 4 | Runtime Guardrail Engine | `guardrails` |
| 5 | Cross-Tool Data Lineage | `lineage` |
| 6 | Human Authorization Center | `human-authorization` |
| 7 | Isolated Execution Environment | `isolation` |
| 8 | Real-Time Command Center | `command-center` |
| 9 | Boundary Verification Laboratory | `verification-lab` |
| 10 | Execution Replay and Policy Time Machine | `replay` |
| 11 | Cryptographic Evidence Vault | `evidence-vault` |
| 12 | Restricted AI Security Analyst | `security-analyst` |

Each module needs frontend, backend, persistence, authorization, validation, error handling, observability, documentation and automated tests before it is "done" (see `definition-of-done.md`).

## Build order

Deliver one thin, fully working vertical path first, then widen:

`agent -> gateway -> task grant -> policy decision -> upstream tool -> event stream -> evidence record -> command center view`

Modules 1, 2, 4, 11 and a minimal 8 form that path. Modules 3, 5, 6, 7, 9, 10, 12 expand it afterwards. Do not start a secondary module while the core path is incomplete unless the user directs it.

## Product honesty rules

- Operational screens show real backend state and real events. An empty state is correct when there is no data.
- Decorative visuals (landing page, ambient scenes) must be visibly separate from operational data and must not imitate security activity or metrics.
- Lineage claims are limited to data observed crossing the gateway. Say so in the UI and docs.
- Replay never re-runs external side effects without explicit, recorded authorization.
- Test fixtures are labeled as fixtures. All decisions inside them are still computed by the real code.

## Users

Security and platform engineers who govern agent tool access; approvers who grant or deny elevated actions; auditors who verify evidence. Do not invent named personas, team roles, customers or metrics.

## Spec-driven delivery

Each module has `.kiro/specs/<slug>/{requirements,design,tasks}.md`. Specs are reviewed by the user before implementation starts (see `engineering-rules.md`).
