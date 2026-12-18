# Agent Boundary

An execution control plane for autonomous AI agents: MCP-native governance, task-scoped authorization, deterministic runtime policy enforcement, cross-tool data lineage, and independently verifiable security evidence.

## Status

**Phase 001: engineering foundation. No product capability is implemented or operational yet.**

This repository currently contains project rules, specifications scaffolding and documentation only. There is no application code, no API, no UI and no tests to run. Anything described below as a capability is a plan.

## Problem

Autonomous agents call tools with real side effects. Prompt-level instructions do not reliably restrict them, and a compromised or confused agent can read, move or destroy data across tools. Agent Boundary aims to enforce limits outside the model, in deterministic code, and to leave evidence that a third party can check.

## Planned capabilities

| # | Module | State |
|---|--------|-------|
| 1 | Universal AI Agent and MCP Gateway | planned |
| 2 | Task-Bound Authorization Engine | planned |
| 3 | Visual Policy Studio | planned |
| 4 | Runtime Guardrail Engine | planned |
| 5 | Cross-Tool Data Lineage | planned |
| 6 | Human Authorization Center | planned |
| 7 | Isolated Execution Environment | planned |
| 8 | Real-Time Command Center | planned |
| 9 | Boundary Verification Laboratory | planned |
| 10 | Execution Replay and Policy Time Machine | planned |
| 11 | Cryptographic Evidence Vault | planned |
| 12 | Restricted AI Security Analyst | planned |

Delivery order: one working end-to-end path first (agent, gateway, task grant, policy decision, upstream tool, event stream, evidence record, command center), then the remaining modules. See [`.kiro/steering/product.md`](.kiro/steering/product.md).

## Principles

- Deny by default, fail closed.
- Policy decisions are deterministic; an LLM never makes the allow/deny decision.
- No simulated results presented as real. Fixtures are labeled, and decisions in them are computed by the real code.
- Claims are limited to what is tested. Lineage covers only data observable at the gateway.

## Proposed stack (not installed)

Python, FastAPI, PostgreSQL, the official MCP SDK, Redis Streams, and OPA/Rego on the backend. Next.js, TypeScript, Three.js with custom shaders, React Flow and Monaco on the frontend. Details and open decisions are in [`.kiro/steering/tech.md`](.kiro/steering/tech.md) and [`docs/adr/`](docs/adr/).

## Repository map

| Path | Content |
|------|---------|
| `.kiro/steering/` | Persistent engineering rules for AI-assisted and human contributors |
| `.kiro/specs/` | Per-module requirements, design and tasks (to be written and reviewed first) |
| `docs/architecture/` | Architecture and environment baseline |
| `docs/adr/` | Architecture decision records |
| `docs/security/` | Trust model, threat modeling approach, limitations |
| `docs/ai-assisted-development.md` | How AI is used in this project |

## Getting started

There is nothing to build or run yet. Prerequisites and verified tool versions are listed in [`docs/architecture/environment-baseline.md`](docs/architecture/environment-baseline.md).

## Contributing and security

See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`SECURITY.md`](SECURITY.md).

## AI-assisted development

This project is built with an AI coding agent (Kiro). Commits carry an `Assisted-by` trailer. See [`docs/ai-assisted-development.md`](docs/ai-assisted-development.md).

## License

No license has been selected. Until one is added, all rights are reserved by the repository owner.
