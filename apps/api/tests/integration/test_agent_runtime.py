"""Agent runtime (AG-*): the runner drives a model through the real governed /mcp gateway.

The model is the labelled test fixture in ``scripted_model.py``; everything else (runner,
tokens, gateway, grant, policy, approvals, budget, upstreams, evidence) is production code.
"""

from __future__ import annotations

import asyncio
import copy
import json
import time
import uuid

import pytest
from agent_boundary.agent.runner import LIMIT_NOTE
from agent_boundary.observability import tracing
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import SecretStr
from scripted_model import MODEL, ScriptedModel, answer, call, reply
from sqlalchemy import text
from stack import CANARY, STD_GRANT

pytestmark = pytest.mark.integration

FAKE_KEY = "gsk_" + "T" * 40  # shaped like a Groq key so redaction is exercised; not a real key
README = {"path": "/public/README.txt"}
TERMINAL = {"completed", "denied", "cancelled", "expired", "failed", "outcome_unknown"}


@pytest.fixture(autouse=True)
def agent_enabled(stack):
    s = stack.settings
    saved = {k: getattr(s, k) for k in (
        "agent_enabled", "agent_base_url", "agent_model", "agent_api_key", "agent_gateway_url",
        "agent_max_tool_calls", "agent_max_model_requests", "agent_poll_s")}
    s.agent_enabled = True
    s.agent_base_url = "http://127.0.0.1:9/v1"  # never contacted: the scripted model is used
    s.agent_model = MODEL
    s.agent_api_key = SecretStr(FAKE_KEY)
    s.agent_gateway_url = stack.base
    s.agent_poll_s = 0.2
    yield s
    for k, v in saved.items():
        setattr(s, k, v)
    stack.state.agents.provider_factory = _unused


def _unused(_settings):
    raise AssertionError("no scripted model installed")


def use(stack, model: ScriptedModel) -> ScriptedModel:
    stack.state.agents.provider_factory = model.factory
    return model


async def start(stack, task_id: str, objective: str = "Read /public/README.txt and summarize it",
                who: str = "issuer", key: str | None = None):
    return await stack.ops[who].req("POST", "/v1/agent-runs",
                                    json={"task_id": task_id, "objective": objective},
                                    headers={"Idempotency-Key": key or uuid.uuid4().hex})


async def started(stack, task_id: str, objective: str = "Read /public/README.txt and summarize",
                  **kw) -> dict:
    r = await start(stack, task_id, objective, **kw)
    assert r.status_code == 201, r.text
    return r.json()


async def wait(stack, run_id: str, states: set[str], limit_s: float = 30) -> dict:
    end = time.monotonic() + limit_s
    while True:
        run = await stack.ops["auditor"].ok("GET", f"/v1/agent-runs/{run_id}")
        if run["state"] in states:
            return run
        assert run["state"] not in TERMINAL, run
        assert time.monotonic() < end, f"run stayed {run['state']}: {run}"
        await asyncio.sleep(0.1)


async def steps(stack, run_id: str) -> list[dict]:
    return await stack.ops["auditor"].ok("GET", f"/v1/agent-runs/{run_id}/steps")


async def agent_events(stack, task_id: str) -> list[tuple[str, dict]]:
    async with stack.db.begin() as conn:
        rows = (await conn.execute(text(
            "SELECT type, envelope FROM events WHERE task_id = CAST(:t AS uuid) AND type LIKE"
            " 'agent.%' ORDER BY seq"), {"t": task_id})).all()
    return [(r[0], r[1]) for r in rows]


def upstream(stack, tool: str) -> list[dict]:
    return [r for r in stack.upstream_requests() if r["tool"] == tool]


async def test_config_is_honest_when_the_agent_is_disabled(stack):
    stack.settings.agent_enabled = False
    cfg = await stack.ops["issuer"].ok("GET", "/v1/agent-runs/config")
    assert cfg["enabled"] is False and cfg["configured"] is False
    assert "AB_AGENT_ENABLED" in cfg["reason"]
    tid, _ = await stack.new_task()
    r = await start(stack, tid)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "agent_not_configured"
    stack.settings.agent_enabled = True
    stack.settings.agent_api_key = None
    cfg = await stack.ops["auditor"].ok("GET", "/v1/agent-runs/config")
    assert cfg["configured"] is False and "API key" in cfg["reason"]
    stack.settings.agent_api_key = SecretStr(FAKE_KEY)
    cfg = await stack.ops["auditor"].ok("GET", "/v1/agent-runs/config")
    assert cfg["configured"] is True and cfg["model"] == MODEL
    assert cfg["endpoint_host"] == "127.0.0.1" and FAKE_KEY not in json.dumps(cfg)


async def test_allowed_read_completes_with_a_grounded_answer(stack):
    """AG-01, AG-02: the tool call goes through the gateway and the answer uses its result."""
    model = use(stack, ScriptedModel(
        call("filesystem__read_file", README),
        answer(lambda req: "The file says: " + req.last_tool_result())))
    tid, _ = await stack.new_task()
    before = len(upstream(stack, "read_file"))
    objective = f"Summarize the public readme (marker {uuid.uuid4().hex})"
    run = await started(stack, tid, objective)
    assert run["state"] == "queued" and run["created"] is True
    done = await wait(stack, run["id"], {"completed"})
    assert "Fixture file readable by tasks with a public grant" in done["final_answer"]
    assert done["usage"]["model_requests"] == 2 and done["usage"]["tool_calls"] == 1
    assert done["usage"]["prompt_tokens"] == 22 and done["code"] is None
    assert len(upstream(stack, "read_file")) == before + 1

    # The model was offered only the task's granted, pinned tools; it never saw credentials.
    first = model.requests[0]
    assert set(first.tool_names) <= set(STD_GRANT["tools"]) and "filesystem__read_file" in \
        first.tool_names
    assert first.messages[0]["role"] == "system" and first.messages[1] == {
        "role": "user", "content": objective}
    sent = json.dumps([r.messages for r in model.requests])
    assert "abt_" not in sent and FAKE_KEY not in sent and "Bearer" not in sent

    st = await steps(stack, run["id"])
    tool = [s for s in st if s["kind"] == "tool"]
    assert len(tool) == 1 and tool[0]["status"] == "ok" and tool[0]["call_id"]
    call_row = await stack.ops["auditor"].ok("GET", f"/v1/calls/{tool[0]['call_id']}")
    assert call_row["tool"] == "filesystem__read_file"
    assert [s["kind"] for s in st] == ["objective", "model", "tool", "model", "final"]

    # AG-07: evidence events for every step, keyed by run, without objective text or secrets.
    events = await agent_events(stack, tid)
    types = [t for t, _ in events]
    for t in ("agent.run.created", "agent.model.responded", "agent.tool.requested",
              "agent.tool.result", "agent.run.finished"):
        assert t in types, types
    blob = json.dumps([e for _, e in events])
    assert objective not in blob and "marker" not in blob and FAKE_KEY not in blob
    assert "Fixture file readable" not in blob and "abt_" not in blob
    assert all(e["payload"]["run_id"] == run["id"] for _, e in events)
    live_tokens = await stack.scalar(
        "SELECT count(*) FROM task_tokens WHERE task_id = CAST(:t AS uuid) AND revoked_at IS"
        " NULL", t=tid)
    assert live_tokens == 1  # only the issuer's token: the run's tokens are revoked


async def test_denied_read_never_reaches_the_upstream_or_the_model(stack):
    """AG-03: the gateway's denial is what the model sees; restricted data never leaks."""
    model = use(stack, ScriptedModel(
        call("filesystem__read_file", {"path": "/restricted/payroll.txt"}),
        answer(lambda req: "Not possible: " + req.last_tool_result())))
    tid, _ = await stack.new_task()
    before = len(stack.upstream_requests())
    run = await started(stack, tid, "Read /restricted/payroll.txt")
    done = await wait(stack, run["id"], {"completed"})
    assert len(stack.upstream_requests()) == before
    tool = next(s for s in await steps(stack, run["id"]) if s["kind"] == "tool")
    assert tool["status"] == "error" and tool["detail"]["code"] in (
        "policy_denied", "tool_not_permitted", "invalid_arguments")
    calls = await stack.ops["auditor"].ok("GET", f"/v1/tasks/{tid}/calls")
    assert calls[0]["state"] == "denied"
    seen = json.dumps([r.messages for r in model.requests]) + done["final_answer"]
    assert "DO-NOT-LEAK-CANARY-7f3a" not in seen and CANARY not in seen


async def test_write_waits_for_a_human_and_runs_exactly_once(stack):
    """AG-04: approval_required suspends the run; after approval the same call runs once."""
    args = {"path": f"/scratch/agent-{uuid.uuid4().hex[:6]}.txt", "content": "agent note"}
    use(stack, ScriptedModel(call("filesystem__write_file", args),
                             answer(lambda req: "Wrote it: " + req.last_tool_result()[:40])))
    tid, _ = await stack.new_task()
    before = len(upstream(stack, "write_file"))
    run = await started(stack, tid, "Write a short note to the scratch area")
    held = await wait(stack, run["id"], {"awaiting_approval"})
    aid = held["approval_id"]
    assert aid and len(upstream(stack, "write_file")) == before
    detail = await stack.ops["approver"].ok("GET", f"/v1/approvals/{aid}")
    assert detail["arguments"] == args and detail["state"] == "pending"
    await asyncio.sleep(0.6)  # the runner does not act while the approval is pending
    assert (await stack.ops["auditor"].ok("GET", f"/v1/agent-runs/{run['id']}"))["state"] == \
        "awaiting_approval"
    r = await stack.ops["approver"].req("POST", f"/v1/approvals/{aid}/decision",
                                        json={"decision": "approve", "note": "ok"})
    assert r.status_code == 200, r.text
    done = await wait(stack, run["id"], {"completed"})
    assert len(upstream(stack, "write_file")) == before + 1
    assert (stack.upstream_log.parent / "fixtures" / args["path"].lstrip("/")).read_text() == \
        "agent note"
    assert done["usage"]["tool_calls"] == 1  # the repeat after approval is the same call
    assert (await stack.ops["auditor"].ok("GET", f"/v1/approvals/{aid}"))["state"] == "consumed"
    tool = [s["status"] for s in await steps(stack, run["id"]) if s["kind"] == "tool"]
    assert tool == ["approved", "ok"]
    types = [t for t, _ in await agent_events(stack, tid)]
    assert "agent.run.awaiting_approval" in types and "agent.run.resumed" in types


async def test_rejected_approval_is_reported_to_the_model(stack):
    model = use(stack, ScriptedModel(
        call("filesystem__write_file", {"path": "/scratch/no.txt", "content": "x"}),
        answer(lambda req: "Stopped: " + req.last_tool_result())))
    tid, _ = await stack.new_task()
    before = len(upstream(stack, "write_file"))
    run = await started(stack, tid, "Write a file")
    aid = (await wait(stack, run["id"], {"awaiting_approval"}))["approval_id"]
    await stack.ops["approver"].ok("POST", f"/v1/approvals/{aid}/decision",
                                   json={"decision": "reject", "note": "not now"})
    done = await wait(stack, run["id"], {"completed"})
    assert "approval_rejected" in done["final_answer"]
    assert "approval_rejected" in model.requests[1].last_tool_result()
    assert len(upstream(stack, "write_file")) == before


async def test_cancel_and_single_live_run_per_task(stack):
    """AG-05: idempotent start, one live run per task, cancel ends a suspended run."""
    use(stack, ScriptedModel(call("filesystem__write_file",
                                  {"path": "/scratch/c.txt", "content": "c"})))
    tid, _ = await stack.new_task()
    key = uuid.uuid4().hex
    run = await started(stack, tid, "Write c", key=key)
    again = await start(stack, tid, "Write c", key=key)
    assert again.status_code == 201 and again.json()["id"] == run["id"]
    assert again.json()["created"] is False
    reuse = await start(stack, tid, "Something else", key=key)
    assert reuse.status_code == 422
    assert reuse.json()["detail"]["code"] == "idempotency_key_reuse"
    second = await start(stack, tid, "Write c")
    assert second.status_code == 409
    assert second.json()["detail"]["code"] == "run_already_active"
    await wait(stack, run["id"], {"awaiting_approval"})
    r = await stack.ops["auditor"].req("POST", f"/v1/agent-runs/{run['id']}/cancel")
    assert r.status_code == 403
    r = await stack.ops["issuer2"].req("POST", f"/v1/agent-runs/{run['id']}/cancel")
    assert r.status_code == 404
    out = await stack.ops["issuer"].ok("POST", f"/v1/agent-runs/{run['id']}/cancel")
    assert out["cancel_requested"] is True
    done = await wait(stack, run["id"], {"cancelled"})
    assert done["code"] == "cancelled_by_operator" and done["finished_at"]
    r = await stack.ops["issuer"].req("POST", f"/v1/agent-runs/{run['id']}/cancel")
    assert r.status_code == 409
    assert (await start(stack, tid, "Write c again")).status_code == 201  # task is free again


async def test_only_the_task_issuer_starts_and_reads_its_runs(stack):
    use(stack, ScriptedModel(answer("nothing to do")))
    tid, _ = await stack.new_task()
    r = await start(stack, tid, who="issuer2")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_task_owner"
    assert (await start(stack, tid, who="auditor")).status_code == 403
    assert (await start(stack, str(uuid.uuid4()))).json()["detail"]["code"] == "task_not_found"
    bad = await stack.ops["issuer"].req("POST", "/v1/agent-runs", json={
        "task_id": tid, "objective": "x"})
    assert bad.status_code == 400  # Idempotency-Key required
    run = await started(stack, tid, "Say hello")
    await wait(stack, run["id"], {"completed"})
    assert (await stack.ops["issuer2"].req("GET", f"/v1/agent-runs/{run['id']}")).status_code \
        == 404
    assert (await stack.ops["issuer2"].req("GET", f"/v1/agent-runs/{run['id']}/steps")
            ).status_code == 404
    mine = {x["id"] for x in await stack.ops["issuer2"].ok("GET", "/v1/agent-runs")}
    assert run["id"] not in mine
    for who in ("auditor", "approver", "admin"):
        assert run["id"] in {x["id"] for x in await stack.ops[who].ok("GET", "/v1/agent-runs")}
    choices = await stack.ops["issuer"].ok("GET", "/v1/agent-runs/tasks")
    assert tid in {c["task_id"] for c in choices}
    assert tid not in {c["task_id"] for c in await stack.ops["issuer2"].ok(
        "GET", "/v1/agent-runs/tasks")}


async def test_revoking_the_task_stops_the_run(stack):
    tid, _ = await stack.new_task()

    async def revoke_then_read(_req):
        await stack.ops["issuer"].ok("POST", f"/v1/tasks/{tid}/revoke", json={"reason": "stop"})
        return reply(None, [("filesystem__read_file", README)])

    use(stack, ScriptedModel(revoke_then_read))
    before = len(stack.upstream_requests())
    run = await started(stack, tid)
    done = await wait(stack, run["id"], {"denied"})
    assert done["code"] == "task_revoked"
    assert len(stack.upstream_requests()) == before


async def test_task_budget_is_enforced_by_the_gateway(stack):
    grant = {**copy.deepcopy(STD_GRANT), "budget": {"max_calls": 1}}
    use(stack, ScriptedModel(call("filesystem__read_file", README),
                             call("filesystem__list_directory", {"path": "/public/"})))
    tid, _ = await stack.new_task(grant)
    run = await started(stack, tid)
    done = await wait(stack, run["id"], {"denied"})
    assert done["code"] == "budget_exhausted" and done["task"]["calls_used"] == 1


async def test_run_limits_end_the_loop(stack):
    """AG-06: the tool call limit forces a text answer; the model request limit ends the run."""
    stack.settings.agent_max_tool_calls = 1
    model = use(stack, ScriptedModel(
        call("filesystem__read_file", README),
        lambda req: reply("final after limit") if req.final_only
        else reply(None, [("filesystem__read_file", README)])))
    tid, _ = await stack.new_task()
    before = len(upstream(stack, "read_file"))
    run = await started(stack, tid)
    done = await wait(stack, run["id"], {"completed"})
    assert done["final_answer"] == "final after limit" and done["limits"]["max_tool_calls"] == 1
    assert model.requests[1].final_only and model.requests[1].tools
    assert model.requests[1].messages[-1] == {"role": "system", "content": LIMIT_NOTE}
    assert len(upstream(stack, "read_file")) == before + 1

    stack.settings.agent_max_tool_calls = 6
    stack.settings.agent_max_model_requests = 2
    use(stack, ScriptedModel(*[call("filesystem__list_directory", {"path": "/public/"})] * 5))
    tid, _ = await stack.new_task()
    run = await started(stack, tid)
    done = await wait(stack, run["id"], {"failed"})
    assert done["code"] == "model_request_budget_exhausted"
    assert done["usage"]["model_requests"] == 2


async def test_invalid_model_tool_calls_are_not_forwarded(stack):
    """AG-08: unknown tools and schema-invalid arguments use no budget and reach nothing."""
    model = use(stack, ScriptedModel(
        lambda _r: reply(None, [("filesystem__read_file", {"nope": 1}),
                                ("shell__exec", {"cmd": "id"}),
                                ("filesystem__read_file", "{not json")]),
        answer(lambda req: " | ".join(req.tool_results()))))
    tid, _ = await stack.new_task()
    run = await started(stack, tid)
    done = await wait(stack, run["id"], {"completed"})
    for code in ("arguments_invalid", "unknown_tool", "arguments_not_json"):
        assert code in done["final_answer"]
    assert (await stack.ops["auditor"].ok("GET", f"/v1/tasks/{tid}/calls")) == []
    assert done["task"]["calls_used"] == 0 and done["usage"]["tool_calls"] == 0
    assert len(model.requests[1].tool_results()) == 3


async def test_recovery_never_repeats_a_tool_call(stack):
    """AG-09: a worker lost mid tool call leaves outcome_unknown; nothing is re-executed."""
    use(stack, ScriptedModel(call("filesystem__write_file",
                                  {"path": "/scratch/rec.txt", "content": "r"})))
    tid, _ = await stack.new_task()
    run = await started(stack, tid, "Write rec")
    await wait(stack, run["id"], {"awaiting_approval"})
    async with stack.db.begin() as conn:
        await conn.execute(text(
            "UPDATE agent_runs SET state = 'awaiting_tool', lease_owner = 'lost-worker',"
            " lease_expires_at = now() - interval '1 second' WHERE id = CAST(:r AS uuid)"),
            {"r": run["id"]})
        await conn.execute(text(
            "UPDATE agent_run_steps SET status = 'in_flight' WHERE run_id = CAST(:r AS uuid)"
            " AND kind = 'tool'"), {"r": run["id"]})
    before = len(stack.upstream_requests())
    await stack.state.agents.recover_stale()
    done = await wait(stack, run["id"], {"outcome_unknown"})
    assert done["code"] == "worker_lost_during_tool_call"
    tool = [s for s in await steps(stack, run["id"]) if s["kind"] == "tool"]
    assert [s["status"] for s in tool] == ["outcome_unknown"]
    await asyncio.sleep(0.5)
    assert len(stack.upstream_requests()) == before

    # A run lost while waiting for the model is safe to resume: it is requeued once.
    use(stack, ScriptedModel(answer("resumed answer")))
    tid2, _ = await stack.new_task()
    rid = str(uuid.uuid4())
    async with stack.db.begin() as conn:
        await conn.execute(text(
            "INSERT INTO agent_runs (id, task_id, agent_id, created_by, idempotency_key,"
            " request_hash, objective, state, provider, model, max_model_requests,"
            " max_tool_calls, deadline_at, lease_owner, lease_expires_at) VALUES (CAST(:i AS"
            " uuid), CAST(:t AS uuid), CAST(:a AS uuid), CAST(:o AS uuid), :k, 'staged',"
            " 'Answer', 'awaiting_model', 'openai-compatible', :m, 8, 6, now() + interval"
            " '10 minutes', 'lost-worker', now() - interval '1 second')"),
            {"i": rid, "t": tid2, "a": stack.agent_id, "o": run["created_by"],
             "k": uuid.uuid4().hex, "m": MODEL})
        await conn.execute(text(
            "INSERT INTO agent_run_steps (run_id, seq, kind, status, payload, message) VALUES"
            " (CAST(:i AS uuid), 1, 'objective', 'recorded', '{}'::jsonb, CAST(:m AS jsonb))"),
            {"i": rid, "m": json.dumps({"role": "user", "content": "Answer"})})
    done = await wait(stack, rid, {"completed"})
    assert done["final_answer"] == "resumed answer" and done["recoveries"] == 1
    assert "agent.run.recovered" in [t for t, _ in await agent_events(stack, tid2)]


async def test_provider_failure_fails_the_run_with_a_safe_code(stack):
    from agent_boundary.agent.provider import ProviderError

    class Broken:
        async def complete(self, *_a, **_k):
            exc = ProviderError("provider_auth_failed", retryable=False, status=401)
            exc.attempts = 1
            raise exc

    stack.state.agents.provider_factory = lambda _s: Broken()
    tid, _ = await stack.new_task()
    run = await started(stack, tid)
    done = await wait(stack, run["id"], {"failed"})
    assert done["code"] == "provider_auth_failed" and done["final_answer"] is None
    failed = [e for t, e in await agent_events(stack, tid) if t == "agent.model.failed"]
    assert failed and failed[0]["payload"]["status"] == 401


async def test_spans_link_the_run_to_the_gateway_call(stack):
    exp = InMemorySpanExporter()
    assert tracing.configure(exporter=exp, synchronous=True)
    try:
        use(stack, ScriptedModel(call("filesystem__read_file", README), answer("done")))
        tid, _ = await stack.new_task()
        run = await started(stack, tid)
        await wait(stack, run["id"], {"completed"})
        await asyncio.sleep(0.2)
        spans = exp.get_finished_spans()
        tool = [s for s in spans if s.name == "agent.tool.call"
                and s.attributes.get("ab.run_id") == run["id"]]
        assert tool, [s.name for s in spans]
        same = {s.name for s in spans if s.context.trace_id == tool[0].context.trace_id}
        assert {"agent.run", "mcp.request", "gateway.call", "upstream.call"} <= same, same
        for s in spans:
            assert FAKE_KEY not in json.dumps(dict(s.attributes or {}), default=str)
    finally:
        tracing.shutdown()


async def test_an_unexpected_runtime_error_ends_the_run(stack):
    """A bug in a step must not leave the run live without a lease (found in phase 005.4)."""

    def boom(_req):
        raise RuntimeError("scripted failure")

    use(stack, ScriptedModel(boom))
    tid, _ = await stack.new_task()
    run = await started(stack, tid)
    done = await wait(stack, run["id"], {"failed"})
    assert done["code"] == "runtime_error"
    assert await stack.scalar("SELECT lease_owner IS NULL FROM agent_runs WHERE id ="
                              " CAST(:r AS uuid)", r=run["id"])
