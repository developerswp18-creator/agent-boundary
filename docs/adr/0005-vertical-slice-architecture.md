# 0005. Vertical slice architecture and deferrals

- Status: accepted
- Date: 2026-12-18
- Related specs: `core-slice`, `gateway`, `authorization`, `human-authorization`, `command-center`

## Context

ADR 0002 proposed many infrastructure components. The first deliverable is one working path from agent to verified evidence. Each extra component adds a failure domain and verification cost. This ADR fixes the slice architecture and lists what is deferred and why.

## Decisions

1. **Modular monolith.** One FastAPI application containing gateway, authorization, policy, guardrails, approvals, events and evidence modules with the layering from `structure.md`. Separate processes only where a trust boundary demands it: the upstream MCP servers and the standalone verifier.
2. **Two MCP faces.** Agent-facing: MCP Streamable HTTP server built on the official SDK's low-level server, so `tools/list` and `tools/call` are ours to intercept. Upstream-facing: MCP client over stdio to project-owned upstream servers (PostgreSQL, filesystem) built with the SDK. The gateway process alone holds upstream credentials.
3. **Project-owned upstream servers.** The reference filesystem server and a generic Postgres server are not used in the slice, so tool names, schemas and behavior are controlled and testable. Compatibility with third-party MCP servers is a P1 verification target.
4. **Structured tools, no raw SQL.** The slice exposes `postgres__select_rows` and `postgres__insert_row` with allow-listed tables and columns and parameterized statements, plus `filesystem__read_file`, `filesystem__list_directory`, `filesystem__write_file`. A raw SQL tool is out of scope until SQL parsing and a restricted role are specified.
5. **Opaque task tokens.** Random 256-bit bearer tokens stored as SHA-256 hashes. Chosen over JWT so revocation is immediate and no signing-key compromise lets an attacker mint tokens.
6. **Operator authentication.** Local operators with Argon2id password hashes, server-side sessions, CSRF protection and roles. OIDC (Keycloak) is deferred behind an authenticator interface.
7. **Events.** PostgreSQL is the event store. The event append and the state change commit in one transaction. Live delivery uses `LISTEN/NOTIFY` as a wake-up signal plus cursor-based reads by `seq`, over Server-Sent Events. A WebSocket is added only if bidirectional messages are needed.
8. **Approval hold semantics.** A call needing approval returns an MCP error with `approval_id`. The agent retries the identical call after approval, and the gateway consumes the single-use approval and re-evaluates policy. No long-held requests.
9. **At-most-once side effects.** No automatic retry of a call that reached `executing`. After a crash, such calls become `failed` with `unknown_outcome`.

## Deferred, with reason

| Component | Reason | Revisit when |
|-----------|--------|--------------|
| Redis Streams | PostgreSQL covers one-instance fan-out | Multiple gateway replicas or measured LISTEN/NOTIFY limits |
| Celery | Only periodic expiry and checkpoints need background work, handled in-process | A job outlives request or process lifetime |
| OPA/Rego | See ADR 0003 | P1 differential testing |
| Keycloak/OIDC | Local operators suffice for the slice | Enterprise SSO requirement |
| S3-compatible storage | Evidence bundles are generated on demand from PostgreSQL | Large retained exports |
| Kubernetes or microservices | No scaling need shown | Never without evidence |

## Consequences

Single deployable unit, simpler CI, fewer moving parts to fail closed. Horizontal scaling of the gateway is not supported in the slice, because the ledger writer is serialized per ledger.
