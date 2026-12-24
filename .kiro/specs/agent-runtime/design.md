# Agent Runtime (Phase 005.3): Design

The full description is in [docs/engineering/agent-runtime.md](../../../docs/engineering/agent-runtime.md); the decision record is [ADR 0007](../../../docs/adr/0007-agent-runtime-and-model-integration.md). This file maps the design to code.

## 1. Data

Migration `0004_agent_runs`: `agent_runs` (state, limits, usage, lease, `token_id`, `approval_id`, final answer; `UNIQUE (created_by, idempotency_key)`; partial unique index `agent_runs_one_live_per_task`) and `agent_run_steps` (`run_id, seq`; kind objective, model, tool, approval, final, error; `payload` for operators, `message` for the model conversation).

## 2. Provider adapter

`apps/api/src/agent_boundary/agent/provider.py`: `status()`, `build_request()`, `parse_reply()`, `Provider.complete(messages, tools, final_only=)`. Fixed error codes (`ProviderError.code`). AG-10.

## 3. Runner

`apps/api/src/agent_boundary/agent/runner.py`: `AgentService.loop` (recover, claim, drive), `drive` (model step, tool step, approval resolution), lease heartbeat and release, per-claim token. `agent/tools.py` converts `tools/list` to function tools and validates model arguments (AG-08). State machine `AGENT_RUN_TRANSITIONS` in `domain/states.py`. AG-01..AG-04, AG-06, AG-09.

## 4. Operator API

`apps/api/src/agent_boundary/api/routers/agent.py` and `services/agent_runs.py`: config, eligible tasks, start, list, detail, steps, cancel. AG-05, AG-11.

## 5. Evidence and tracing

`agent.*` ledger events with `run_id`; `agent.run`, `agent.tool.call`, `agent.model.request` spans; `traceparent` propagated to `/mcp` (`gateway/mcp_app.py`, `observability/tracing.py`). AG-07.

## 6. Web

`/app/agent-runs` (configuration state, start form, run list) and `/app/agent-runs/[id]` (status, usage, final answer, steps, live task events, cancel). View model in `apps/web/src/features/agent/model.ts`. AG-11.

## 7. Verification

Integration tests use `apps/api/tests/integration/scripted_model.py`, a labelled scripted model injected through `AgentService.provider_factory`. Live: `tools/agent_live_verify.py` and `.github/workflows/agent-live.yml` (manual, develop only, owner opt-in, protected environment). AG-12; procedure in agent-runtime.md section 4.
