"""T-GW-12: metrics, spans and events for the gateway, asserted against the real stack."""

from __future__ import annotations

import re

import httpx
import pytest
from agent_boundary.observability import tracing
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import text

pytestmark = pytest.mark.integration

READ = {"path": "/public/README.txt"}
WRITE = {"path": "/scratch/otel.txt", "content": "otel"}


@pytest.fixture()
def spans():
    exp = InMemorySpanExporter()
    assert tracing.configure(exporter=exp, synchronous=True)
    yield exp
    tracing.shutdown()


def _tree(spans, trace_id: int):
    mine = [s for s in spans.get_finished_spans() if s.context.trace_id == trace_id]
    return mine, {s.context.span_id: s for s in mine}


def _ancestors(s, by_id):
    names = []
    while s.parent is not None and s.parent.span_id in by_id:
        s = by_id[s.parent.span_id]
        names.append(s.name)
    return names


async def _events(stack, task_id: str):
    async with stack.db.begin() as conn:
        return (await conn.execute(text(
            "SELECT type, envelope->>'trace_id', call_id::text FROM events WHERE task_id ="
            " CAST(:t AS uuid) ORDER BY seq"), {"t": task_id})).all()


async def test_a_delivered_call_produces_one_correlated_trace(stack, spans):
    tid, tok = await stack.new_task()
    r = await stack.call(tok, "filesystem__read_file", READ)
    assert "ok" in r
    call_events = [e for e in await _events(stack, tid) if e[2]]
    types = [e[0] for e in call_events]
    assert types == ["toolcall.received", "policy.decided", "toolcall.executing",
                     "guardrail.post_decided", "toolcall.completed"], types
    trace_hex = {e[1] for e in call_events}
    assert len(trace_hex) == 1
    trace_id = int(trace_hex.pop(), 16)
    mine, by_id = _tree(spans, trace_id)
    names = {s.name for s in mine}
    for required in ("mcp.request", "auth.task_token", "gateway.call", "gateway.admit",
                     "guardrail.normalize_args", "gateway.decide", "policy.evaluate",
                     "upstream.call", "gateway.post", "ledger.append", "db.transaction"):
        assert required in names, (required, sorted(names))
    by_name = {s.name: s for s in mine}
    assert "gateway.call" in _ancestors(by_name["upstream.call"], by_id)
    assert "mcp.request" in _ancestors(by_name["gateway.call"], by_id)
    assert "gateway.admit" in _ancestors(by_name["policy.evaluate"], by_id) \
        or "gateway.post" in _ancestors(by_name["policy.evaluate"], by_id)
    assert by_name["gateway.call"].attributes["ab.outcome"] == "ok"
    assert by_name["upstream.call"].attributes["ab.upstream"] == "filesystem"
    assert by_name["upstream.call"].end_time > by_name["upstream.call"].start_time
    # Nothing sensitive in any attribute: no token, no argument values, no result text.
    blob = repr([dict(s.attributes) for s in mine]) + repr([s.status.description for s in mine])
    for secret in (tok, READ["path"], "SYNTHETIC TEST DATA"):
        assert secret not in blob


async def test_denied_and_held_calls_are_classified(stack, spans):
    tid, tok = await stack.new_task()
    held = await stack.call(tok, "filesystem__write_file", WRITE)
    assert held["error"]["code"] == "approval_required"
    denied = await stack.call(tok, "filesystem__read_file", {"path": "/restricted/x.txt"})
    assert "error" in denied
    calls = [s for s in spans.get_finished_spans() if s.name == "gateway.call"
             and s.attributes.get("ab.task_id") == tid]
    codes = sorted(s.attributes.get("ab.code") for s in calls)
    assert "approval_required" in codes and denied["error"]["code"] in codes
    assert any(s.name == "approval.hold" for s in spans.get_finished_spans())


async def test_rest_requests_and_operator_authorization_are_traced(stack, spans):
    r = await stack.ops["auditor"].req("POST", "/v1/agents", json={"name": "otel-denied"})
    assert r.status_code == 403
    http = [s for s in spans.get_finished_spans() if s.name == "http.request"
            and s.attributes.get("http.route") == "/v1/agents"]
    assert http and http[-1].attributes["http.response.status_code"] == 403
    authz = [s for s in spans.get_finished_spans() if s.name == "authz.operator"
             and s.context.trace_id == http[-1].context.trace_id]
    assert authz and authz[-1].attributes.get("ab.code") == "forbidden"


async def test_unauthenticated_mcp_request_is_traced_without_the_token(stack, spans):
    async with httpx.AsyncClient(base_url=stack.base) as c:
        r = await c.post("/mcp", headers={"Authorization": "Bearer abt_not-a-real-token"},
                         json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401
    auth = [s for s in spans.get_finished_spans() if s.name == "auth.task_token"]
    assert auth and auth[-1].attributes.get("ab.code") == "unauthenticated"
    assert "abt_not-a-real-token" not in repr([dict(s.attributes) for s in auth])


async def test_metrics_endpoint_reports_the_gateway_metrics_with_real_values(stack):
    _, tok = await stack.new_task()
    assert "ok" in await stack.call(tok, "filesystem__read_file", READ)
    async with httpx.AsyncClient(base_url=stack.base) as c:
        assert (await c.get("/metrics")).status_code == 404  # no token, no metrics
        body = (await c.get("/metrics", headers={"Authorization": "Bearer ci-metrics-token"})).text

    def value(pattern: str) -> float:
        m = re.search(pattern, body, re.M)
        assert m, pattern
        return float(m.group(1))

    assert value(r'^ab_gateway_requests_total\{method="tools/call",outcome="ok"\} (\S+)') >= 1
    assert value(r'^ab_upstream_call_seconds_count\{upstream="filesystem"\} (\S+)') >= 1
    assert value(r'^ab_gateway_overhead_seconds_count (\S+)') >= 1
    assert value(r'^ab_policy_decision_seconds_count\{phase="pre"\} (\S+)') >= 1
    def state(s: str) -> float:  # label order in the exposition is not part of the contract
        return value(rf'^ab_upstream_state\{{(?=[^}}]*upstream="filesystem")(?=[^}}]*state="{s}")'
                     r'[^}]*\} (\S+)')

    assert state("ready") == 1 and state("down") == 0
    assert value(r'^ab_tool_quarantined\{tool="filesystem__read_file"\} (\S+)') == 0
    assert value(r'^ab_ledger_length (\S+)') > 0
