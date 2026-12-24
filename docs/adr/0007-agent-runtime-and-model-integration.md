# 0007. Agent runtime and model integration

- Status: accepted
- Date: 2026-12-23
- Related specs: `.kiro/specs/agent-runtime/`

## Context

Until phase 005.3 the only MCP client was a test harness. The product needs a real tool-calling agent whose every action is governed by the existing gateway, so that the grant, the active policy, guardrails, human approvals, the task budget and the evidence ledger apply to model-chosen actions exactly as to any other agent. Constraints: no external model calls unless the owner enables them; no credentials or raw sensitive data sent to the model; no second authorization path; the model never approves anything; CI must not need a key.

## Options considered

| Option | Correctness | Simplicity | Reversibility | Consistency with codebase | Notes |
|--------|-------------|------------|---------------|---------------------------|-------|
| A. Runner calls `Gateway.call_tool` in process | Bypasses `/mcp` authentication and transport limits; a shadow path | Simple | Easy | Breaks "one path to upstreams" | Rejected |
| B. Runner is an MCP client of the API's own `/mcp` with a task token minted per claim | Same pipeline as any agent; token revocation and expiry apply | Moderate | Easy | Uses the MCP SDK already in use | Chosen |
| C. Separate agent service | Same as B | More moving parts (new image, network, credentials) | Easy | New deployment unit | Later, if isolation requires it |
| Provider: vendor SDK (groq, openai) | Fine | New dependency per vendor | | | Rejected |
| Provider: one OpenAI-compatible adapter on httpx | Fine for GroqCloud, OpenAI, local servers | One code path | | httpx already in the lock | Chosen |
| Progress: new SSE endpoint | | More code | | | Rejected; the existing event stream filtered by task carries `agent.*` events with `run_id` |

## Decision

* Runs are rows in `agent_runs` with steps in `agent_run_steps` (migration 0004), subordinate to an existing task. Only the task's issuer can start one; one live run per task (partial unique index); idempotent start.
* Workers run inside each API process, claim runs with a lease (`FOR UPDATE SKIP LOCKED`, heartbeat), mint a task token for the claim and revoke it when the claim ends.
* Tool steps are committed `in_flight` before the MCP call. A lost worker or an interrupted call gives `outcome_unknown`; nothing is replayed. Runs lost while waiting for the model are requeued at most twice.
* `approval_required` suspends the run; after approval the identical call is repeated and the gateway consumes the approval through its binding check.
* The provider adapter targets `POST /chat/completions` with function tools. For GroqCloud it sends `include_reasoning=false`; reasoning is never stored. Only model requests are retried; errors are fixed codes and provider bodies are never echoed. `httpx` becomes a runtime dependency of `apps/api`.
* Disabled by default. Integration tests use a labelled scripted model through an injected provider factory. Live verification is a separate manual workflow and a local command.

## Consequences

* Every model-chosen action has the same evidence as other gateway calls, plus `agent.*` events linking them to the run. Objective and answer text are stored only in `agent_runs`/`agent_run_steps`, not in the ledger (hashes and lengths there).
* A model can still be misled by tool output; the gateway limits what that can achieve.
* Live-model behaviour remains unverified until the owner runs the live verification with a key.
* Must stay true, by test: the runner has no upstream path other than `/mcp` (`test_allowed_read_completes_with_a_grounded_answer`), the model never sees tokens or keys, approved writes execute once (`test_write_waits_for_a_human_and_runs_exactly_once`), interrupted tool calls are never repeated (`test_recovery_never_repeats_a_tool_call`).
