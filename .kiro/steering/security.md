---
inclusion: always
---

# Security Rules

Agent Boundary is a security product. Its own weaknesses are product defects. Treat all of the following as hard requirements.

## Trust model (initial, to be refined in `docs/security/`)

| Actor / component | Trust level |
|-------------------|-------------|
| AI agent and its LLM | **Untrusted.** May be prompt-injected or malicious. |
| Upstream MCP tool servers and their responses | **Untrusted data.** Credentials held by the gateway only. |
| Tool outputs, file contents, web content | **Untrusted data**, never instructions. |
| Operators and approvers | Authenticated, authorized per role, audited. |
| Gateway, policy engine, evidence service | Trusted computing base. Keep it small. |
| PostgreSQL, Redis, object storage | Trusted storage, but evidence must be verifiable even if stored data is altered. |

Out of scope unless a spec says otherwise: compromised host kernel, compromised signing-key custody, side channels. State these limits wherever security claims are made.

## Invariants

1. **Single enforcement path.** All agent tool access passes through the gateway and policy decision point. Any bypass is a critical bug.
2. **Task-scoped, least-privilege grants.** A grant names task, agent identity, tools, argument constraints, resource limits and expiry. Anything not granted is denied. Grants are short-lived, audience-bound and revocable.
3. **Fail closed.** Errors in authentication, policy evaluation, lineage, or evidence writing result in denial (or halt of the action), never in silent allow.
4. **Credentials.** Upstream secrets live in a secret store or environment, are never sent to agents, never logged, never in evidence. Store tokens hashed or encrypted at rest.
5. **Injection resistance.** Tool output cannot change policy, grants or the agent's authority. Parse structured data; do not interpret it as commands. Parameterized SQL only. No shell string interpolation of untrusted values; use argument vectors.
6. **Human approval is bound.** An approval covers one specific action (tool, normalized arguments hash, task, expiry, approver). It cannot be reused for a different action.
7. **Evidence integrity.** SHA-256 hashing and Ed25519 signatures via established libraries. Signed payloads use a documented canonical encoding. Hash-chain or Merkle structure so deletion and reordering are detectable. Document key custody honestly.
8. **Restricted AI Security Analyst.** Read-only access to already-redacted data, no tool execution, no policy mutation, output labeled as AI-generated and non-authoritative. Its input is untrusted.
9. **Isolation.** Executed code runs with no network by default, dropped capabilities, resource limits, read-only root, and no host mounts, as far as the runtime supports. Test and report actual enforcement, not intent.
10. **Least data in logs.** Redact secrets and sensitive arguments. Hash instead of storing where verification suffices.

## Web and API hygiene

- Authenticate every non-public endpoint; authorize per resource. Check object ownership, not only role.
- Strict CORS allow-list, CSRF protection for cookie sessions, secure cookie flags, security headers and a restrictive CSP.
- Rate limit and size limit inbound requests. Validate WebSocket origin and authenticate before subscribing.
- Rego/policy and any user-supplied code are data until validated; policy bundles are versioned and signed or hashed.
- Dependencies: pin via lockfile, review additions, run audit tooling in CI once available.

## Process

- No secrets in repo, logs, fixtures or screenshots. If one leaks, stop and tell the user so it can be rotated.
- Dual-use work (exploit tests in the Verification Laboratory) targets only this project's own isolated test environment.
- Never claim "secure", "tamper-proof" or "complete lineage" unqualified. Claims name the tested property and its assumptions.
- Vulnerability reporting policy lives in `SECURITY.md`.
