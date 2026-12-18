# Gateway (Module 01): Requirements

Status: draft for review. Criteria: `docs/product/acceptance-criteria.md` (GW-*, E2E-*). Shared contracts: `core-slice/design.md`.

## Problem

Agents reach tools through unmanaged direct connections, so there is no common enforcement or recording point.

## Users

Platform engineer (registers upstreams), agent (MCP client), operator (observes).

## Functional requirements

| ID | EARS requirement | Criteria |
|----|------------------|----------|
| GW-R01 | When a request arrives at the MCP endpoint, the gateway shall authenticate the bearer task token before parsing the MCP payload beyond what authentication needs. | GW-01 |
| GW-R02 | The gateway shall act as an MCP server over Streamable HTTP for agents and as an MCP client over stdio for upstreams, using the official SDK. | GW-12, E2E-01 |
| GW-R03 | When an admin registers an upstream, the gateway shall connect, discover tools and record schema hashes, and shall expose no tool until it is pinned. | GW-12 |
| GW-R04 | When an agent lists tools, the gateway shall return only tools that are active and permitted, with operator-pinned names, descriptions and schemas. | GW-02 |
| GW-R05 | When an agent calls a tool, the gateway shall run the call pipeline in `core-slice/design.md` section 3. | GW-04, GR-*, AZ-* |
| GW-R06 | If the upstream's current schema for a pinned tool differs from the pinned hash, then the gateway shall quarantine the tool. | GW-05 |
| GW-R07 | The gateway shall apply timeouts, cancellation, concurrency and size limits. | GW-06, GW-08 |
| GW-R08 | If an upstream fails, then the gateway shall fail the call closed, record it, and reconnect with bounded backoff. | GW-07 |
| GW-R09 | The gateway shall treat upstream output as data, bounded and validated. | GW-09 |
| GW-R10 | The agent-facing request path shall have no access to upstream credentials. | GW-10 |
| GW-R11 | At startup, the gateway shall recover calls left `executing` as `unknown_outcome` and shall not re-execute them. | GW-11 |
| GW-R12 | The gateway shall return the same error for unknown and unpermitted tools. | GW-03 |
| GW-R13 | Pinning a schema shall require the reviewed hash; re-pinning a changed or quarantined tool shall require acknowledgement. | GW-13 |
| GW-R14 | Repeated identical registration shall be a no-op, and redefining an upstream shall need confirmation. | GW-14 |

## Non-functional

NF-01 overhead target, NF-05 no secrets in logs. Defaults: request body 256 KiB, upstream timeout 15 s, per-task concurrency 4, result cap 1 MiB.

## Frontend requirements

Upstream registry page: list, connection status, tools with status and schema hash, pin and re-pin action with diff view, quarantine banner. Agent connection instructions (URL, header format) shown on the task creation result. All data from `/v1/upstreams`.

## Out of scope

Raw SQL, command execution, MCP resources and prompts primitives, sampling, server-initiated requests to agents, OAuth for agents, SSE legacy transport, third-party upstream compatibility. These primitives are either not exposed (denied) or deferred. `resources/*`, `prompts/*`, `sampling/*` and any unknown method return `method_not_supported` and are recorded.

## Definition of done

GW-01..GW-12 and E2E-01, E2E-02, E2E-06 pass in CI with the real SDK client and servers. Live procedures V-01, V-02, V-06, V-07 executed. Limitations in `docs/security/` updated.
