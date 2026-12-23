"""Budget accounting under concurrency (AZ-*, Phase 005.2).

Budget is consumed when a call is admitted. A later call that finds the budget used up marks the
task ``exhausted``. These tests pin down that an exhausted task stops new admissions but does not
cancel or withhold a call that was admitted before it, and that the admission count is exact.

The ordering is forced with events (no timing assumptions): the admitted call is held between
admission and dispatch, or during dispatch, while another call exhausts the budget.
"""

from __future__ import annotations

import asyncio
import copy

import pytest
from stack import STD_GRANT

pytestmark = pytest.mark.integration

READ_PUBLIC = {"path": "/public/README.txt"}


def _grant(max_calls: int) -> dict:
    g = copy.deepcopy(STD_GRANT)
    g["budget"]["max_calls"] = max_calls
    return g


async def _call_rows(stack, task_id: str) -> list[tuple]:
    from sqlalchemy import text

    async with stack.db.begin() as conn:
        rows = (await conn.execute(text(
            "SELECT seq, state, coalesce(error_code, '') FROM tool_calls WHERE task_id ="
            " CAST(:t AS uuid) ORDER BY seq"), {"t": task_id})).all()
    return [tuple(r) for r in rows]


async def _task_row(stack, task_id: str) -> tuple:
    from sqlalchemy import text

    async with stack.db.begin() as conn:
        return tuple((await conn.execute(text(
            "SELECT state, calls_used, budget FROM tasks WHERE id = CAST(:t AS uuid)"),
            {"t": task_id})).one())


async def test_admitted_call_still_dispatches_after_a_later_call_exhausts_the_budget(
        stack, monkeypatch):
    """Ordering: A admitted (budget 1 used) -> B denied, task exhausted -> A re-checks authority."""
    tid, tok = await stack.new_task(_grant(1))
    gw = stack.state.gateway
    original = gw._authority_lost
    reached, release = asyncio.Event(), asyncio.Event()

    async def held(task_id: str):
        if task_id == tid:
            reached.set()
            await release.wait()
        return await original(task_id)

    monkeypatch.setattr(gw, "_authority_lost", held)
    before = len(stack.upstream_requests())
    first = asyncio.create_task(stack.call(tok, "filesystem__read_file", READ_PUBLIC))
    await asyncio.wait_for(reached.wait(), 15)
    second = await stack.call(tok, "filesystem__read_file", READ_PUBLIC)
    assert second["error"]["code"] == "budget_exhausted"
    assert (await _task_row(stack, tid))[0] == "exhausted"
    release.set()
    result = await asyncio.wait_for(first, 30)
    detail = f"result={result} calls={await _call_rows(stack, tid)} task={await _task_row(stack, tid)}"
    assert "ok" in result, detail
    assert len(stack.upstream_requests()) - before == 1, detail


async def test_admitted_call_result_is_delivered_when_the_budget_runs_out_during_execution(
        stack, monkeypatch):
    """Ordering: A dispatched and still running -> B denied, task exhausted -> A finishes."""
    tid, tok = await stack.new_task(_grant(1))
    gw = stack.state.gateway
    original = gw._dispatch
    reached, release = asyncio.Event(), asyncio.Event()

    async def held(task_id, upstream, tool, nargs):
        if task_id == tid:
            reached.set()
            await release.wait()
        return await original(task_id, upstream, tool, nargs)

    monkeypatch.setattr(gw, "_dispatch", held)
    first = asyncio.create_task(stack.call(tok, "filesystem__read_file", READ_PUBLIC))
    await asyncio.wait_for(reached.wait(), 15)
    second = await stack.call(tok, "filesystem__read_file", READ_PUBLIC)
    assert second["error"]["code"] == "budget_exhausted"
    release.set()
    result = await asyncio.wait_for(first, 30)
    detail = f"result={result} calls={await _call_rows(stack, tid)} task={await _task_row(stack, tid)}"
    assert "ok" in result and "SYNTHETIC TEST DATA" in result["ok"], detail


async def test_revocation_still_stops_an_admitted_call_before_dispatch(stack, monkeypatch):
    """The fix must not let revoked or expired authority through."""
    tid, tok = await stack.new_task(_grant(2))
    gw = stack.state.gateway
    original = gw._authority_lost
    reached, release = asyncio.Event(), asyncio.Event()

    async def held(task_id: str):
        if task_id == tid:
            reached.set()
            await release.wait()
        return await original(task_id)

    monkeypatch.setattr(gw, "_authority_lost", held)
    before = len(stack.upstream_requests())
    first = asyncio.create_task(stack.call(tok, "filesystem__read_file", READ_PUBLIC))
    await asyncio.wait_for(reached.wait(), 15)
    await stack.ops["issuer"].ok("POST", f"/v1/tasks/{tid}/revoke", json={"reason": "stop"})
    release.set()
    result = await asyncio.wait_for(first, 30)
    assert result.get("error", {}).get("code") == "task_not_active", result
    assert len(stack.upstream_requests()) == before


@pytest.mark.parametrize("budget,callers", [(3, 10), (5, 12)])
async def test_concurrent_burst_admits_exactly_the_budget_and_executes_each_once(
        stack, budget, callers):
    """All MCP sessions are opened first, then every call is released at once."""
    tid, tok = await stack.new_task(_grant(budget))
    stack.settings.task_concurrency = 64
    gate = asyncio.Event()
    ready = 0

    async def one():
        nonlocal ready
        async with stack.mcp(tok) as s:
            ready += 1
            await gate.wait()
            res = await s.call_tool("filesystem__read_file", READ_PUBLIC)
        body = "".join(c.text for c in res.content if getattr(c, "type", "") == "text")
        return ("error", body) if res.is_error else ("ok", body)

    try:
        before = len(stack.upstream_requests())
        tasks = [asyncio.create_task(one()) for _ in range(callers)]
        for _ in range(300):
            if ready == callers:
                break
            await asyncio.sleep(0.05)
        assert ready == callers, f"only {ready} sessions opened"
        gate.set()
        results = await asyncio.wait_for(asyncio.gather(*tasks), 60)
    finally:
        stack.settings.task_concurrency = 4
    calls = await _call_rows(stack, tid)
    task = await _task_row(stack, tid)
    sent = len(stack.upstream_requests()) - before
    detail = f"results={[r[0] + ':' + r[1][:60] for r in results]} calls={calls} task={task} upstream={sent}"
    admitted = [c for c in calls if not (c[1] == "denied" and c[2] == "budget_exhausted")]
    # Security invariant: never more admissions or executions than the budget.
    assert task[1] == budget and len(admitted) == budget, detail
    assert sent == budget, detail
    # Every admitted call completes; every other call is refused for budget, nothing else.
    assert all(c[1] == "delivered" for c in admitted), detail
    assert sum(1 for r in results if r[0] == "ok") == budget, detail
    assert len(calls) == callers, detail
