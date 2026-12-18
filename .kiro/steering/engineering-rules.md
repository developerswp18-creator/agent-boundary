---
inclusion: always
---

# Engineering Rules

## Zero fake functionality

Forbidden: fake production APIs, hardcoded operational metrics, fabricated logs, simulated authorization decisions presented as real, buttons that do nothing, placeholder integrations presented as complete, fake persistence, tests made to pass artificially, scripted outcomes presented as live computation.

Allowed: clearly labeled test fixtures and controlled test environments. Inside them, every decision and result must still be computed by the real implementation. A fixture may supply input; it may not supply the expected output of the code under test.

If something is not built, the UI shows an honest empty or "not available" state, and docs say "planned".

## Behavior

- **Deny by default, fail closed.** Missing grant, unparseable input, policy error, timeout, unavailable dependency: deny and record why.
- **Deterministic decisions.** Same inputs and policy version produce the same decision. Store inputs and policy version with each decision.
- **LLMs never enforce.** A model may propose, summarize or explain. Allow/deny is computed by deterministic code.
- **Validate at trust boundaries.** Every request, MCP message, upstream response, event payload, file and environment value is untrusted until parsed by a strict schema (reject unknown fields where it matters, bound sizes and depths).
- **Explicit state machines** for tasks, tool calls, approvals, and executions. Illegal transitions raise errors and are tested. Terminal states are final.
- **Transactions and idempotency.** State change and its event/evidence record commit atomically (outbox pattern or equivalent). Mutating endpoints accept idempotency keys. Retries must not duplicate side effects.
- **Bounded everything.** Timeouts on every outbound call; bounded retries with backoff and jitter; cancellation propagated; limits on payload size, concurrency, queue depth, and memory.
- **Structured events and tracing.** Each decision and state change emits a typed event with correlation IDs (task, call, trace). Logs are structured and redact secrets.
- **No direct upstream access.** Agents never receive upstream credentials or network paths to protected tools.
- **No unauthorized side-effect replay.** Replay uses recorded results unless an authorized human explicitly permits live re-execution, and that permission is itself recorded.
- **No unsupported claims.** Do not assert a security property, lineage completeness or performance figure without a passing test or measurement behind it.

## Code quality

- Follow existing conventions; where none exist, use the idiomatic standard of the language and framework.
- Python: type-annotated, `ruff` and `mypy --strict` (or `pyright`) clean once adopted. TypeScript: `strict` mode, no `any` without a justified comment.
- Small functions, explicit errors, no silent `except`/empty `catch`.
- No unrequested features or refactors (YAGNI). Propose alternatives instead of silently switching approach.
- No dead code, commented-out code, or TODOs without an issue or task reference.
- Never commit secrets. Configuration comes from environment variables validated at startup.

## Spec-driven workflow

For each capability: write `requirements.md` (testable acceptance criteria), `design.md` (architecture, data model, dependencies, security, failure modes), `tasks.md` (ordered tasks with verification). The user reviews specs before implementation. A task is checked off only when its implementation exists and its verification has run and passed. If scope changes, update the spec in the same change.

## Decisions

Non-trivial technical choices get an ADR in `docs/adr/` comparing alternatives on correctness, simplicity, reversibility and consistency. Accepted ADRs are not edited retroactively; supersede them.
