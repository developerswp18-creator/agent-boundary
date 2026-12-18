"""Phase 004 regression tests: concurrency, retries, revoked authority, recovery, registry."""

from __future__ import annotations

import asyncio
import copy
import sys

import pytest
from agent_boundary.config import Settings
from agent_boundary.gateway.pipeline import Gateway
from agent_boundary.services.tasks import authenticate_token
from sqlalchemy import text
from stack import STD_GRANT

pytestmark = pytest.mark.integration

WRITE = {"path": "/scratch/hardening.txt", "content": "once"}
READ = {"path": "/public/README.txt"}


async def writes(stack) -> int:
    return len([r for r in stack.upstream_requests() if r["tool"] == "write_file"])


async def test_one_approval_authorizes_exactly_one_execution_under_concurrent_retries(stack):
    _, tok = await stack.new_task()
    held = await stack.call(tok, "filesystem__write_file", WRITE)
    await stack.ops["approver"].ok("POST", f"/v1/approvals/{held['error']['approval_id']}/decision",
                                   json={"decision": "approve", "note": "hardening"})
    before = await writes(stack)
    stack.settings.task_concurrency = 16
    try:
        results = await asyncio.gather(*(stack.call(tok, "filesystem__write_file", WRITE)
                                         for _ in range(8)))
    finally:
        stack.settings.task_concurrency = 4
    assert sum(1 for r in results if "ok" in r) == 1
    assert await writes(stack) - before == 1
    assert all(r["error"]["code"] == "approval_required" for r in results if "error" in r)


async def test_budget_holds_across_two_gateway_instances(stack):
    """Multi-worker consistency: two independent Gateway objects share only the database."""
    grant = copy.deepcopy(STD_GRANT)
    grant["budget"]["max_calls"] = 4
    tid, tok = await stack.new_task(grant)
    second = Gateway(stack.db, stack.settings, stack.state.pool)
    ctx = await authenticate_token(stack.db, tok)
    assert ctx is not None
    stack.settings.task_concurrency = 32
    try:
        out = await asyncio.gather(
            *(stack.state.gateway.call_tool(ctx, "filesystem__read_file", READ) for _ in range(6)),
            *(second.call_tool(ctx, "filesystem__read_file", READ) for _ in range(6)))
    finally:
        stack.settings.task_concurrency = 4
    ok = [o for o in out if not o.is_error]
    assert len(ok) == 4
    assert await stack.scalar("SELECT calls_used FROM tasks WHERE id = CAST(:t AS uuid)",
                              t=tid) == 4
    assert {o.code for o in out if o.is_error} == {"budget_exhausted"}


async def test_concurrency_limit_is_enforced_from_durable_state(stack):
    """A different worker's in-flight call counts, because the limit reads the database."""
    tid, tok = await stack.new_task()
    async with stack.db.begin() as conn:
        for i in range(1, 5):  # four calls "executing" on another worker
            await conn.execute(text(
                "INSERT INTO tool_calls (task_id, seq, tool, state, trace_id, started_at) VALUES"
                " (CAST(:t AS uuid), :s, 'filesystem__read_file', 'executing', 'ab', now())"),
                {"t": tid, "s": 100 + i})
    before = len(stack.upstream_requests())
    r = await stack.call(tok, "filesystem__read_file", READ)
    assert r["error"]["code"] == "concurrency_limit"
    assert len(stack.upstream_requests()) == before
    assert await stack.scalar("SELECT calls_used FROM tasks WHERE id = CAST(:t AS uuid)",
                              t=tid) == 0  # a refused call consumes no budget


async def test_recovery_only_touches_stale_calls(stack):
    tid, _ = await stack.new_task()
    async with stack.db.begin() as conn:
        fresh, stale = [(await conn.execute(text(
            "INSERT INTO tool_calls (task_id, seq, tool, state, trace_id, started_at) VALUES"
            " (CAST(:t AS uuid), :s, 'filesystem__read_file', 'executing', 'ab', now() -"
            " make_interval(secs => :age)) RETURNING id::text"),
            {"t": tid, "s": s, "age": age})).scalar_one() for s, age in ((1, 0), (2, 3600))]
    await stack.state.gateway.recover()  # default threshold: upstream timeout plus margin
    states = {r[0]: r[1] for r in (await _rows(stack, [fresh, stale]))}
    assert states[fresh] == "executing"  # another worker may still be running it
    assert states[stale] == "failed"
    async with stack.db.begin() as conn:
        await conn.execute(text("UPDATE tool_calls SET state = 'failed' WHERE id ="
                                " CAST(:i AS uuid)"), {"i": fresh})


async def _rows(stack, ids):
    async with stack.db.begin() as conn:
        return (await conn.execute(text("SELECT id::text, state FROM tool_calls WHERE id ="
                                        " ANY(CAST(:i AS uuid[]))"), {"i": ids})).all()


async def test_authority_is_rechecked_immediately_before_dispatch(stack, monkeypatch):
    """Revocation after the decision commits but before the upstream call stops the call."""
    tid, tok = await stack.new_task()
    gw = stack.state.gateway
    real = gw._authority_lost

    async def revoke_then_check(task_id: str):
        await stack.ops["issuer"].ok("POST", f"/v1/tasks/{task_id}/revoke",
                                     json={"reason": "revoked mid-flight"})
        return await real(task_id)

    monkeypatch.setattr(gw, "_authority_lost", revoke_then_check)
    before = len(stack.upstream_requests())
    r = await stack.call(tok, "filesystem__read_file", READ)
    assert r["error"]["code"] == "task_not_active"
    assert len(stack.upstream_requests()) == before  # never dispatched
    assert await stack.scalar("SELECT state FROM tool_calls WHERE task_id = CAST(:t AS uuid)",
                              t=tid) == "cancelled"


async def test_authority_check_fails_closed_when_state_is_unreadable(stack, monkeypatch):
    _, tok = await stack.new_task()
    gw = stack.state.gateway
    real_begin = gw.db.begin
    calls = {"n": 0}

    class Boom:
        async def __aenter__(self):
            raise RuntimeError("database unavailable")

        async def __aexit__(self, *a):
            return False

    async def lost(task_id: str):
        monkeypatch.setattr(gw.db, "begin", lambda: Boom())
        try:
            return await real(task_id)
        finally:
            monkeypatch.setattr(gw.db, "begin", real_begin)
            calls["n"] += 1

    real = gw._authority_lost
    monkeypatch.setattr(gw, "_authority_lost", lost)
    before = len(stack.upstream_requests())
    r = await stack.call(tok, "filesystem__read_file", READ)
    assert r["error"]["code"] == "service_unavailable" and calls["n"] == 1
    assert len(stack.upstream_requests()) == before


async def test_token_past_retention_is_unauthenticated(stack):
    import httpx
    tid, tok = await stack.new_task()
    async with stack.db.begin() as conn:
        await conn.execute(text("UPDATE task_tokens SET expires_at = now() - interval '1 second'"
                                " WHERE task_id = CAST(:t AS uuid)"), {"t": tid})
    async with httpx.AsyncClient() as c:
        r = await c.post(f"{stack.base}/mcp", json={"jsonrpc": "2.0", "id": 1, "method":
                                                    "tools/list"},
                         headers={"Authorization": f"Bearer {tok}",
                                  "Accept": "application/json, text/event-stream"})
    assert r.status_code == 401


async def test_repeated_identical_registration_changes_nothing(stack):
    admin = stack.ops["admin"]
    spec = {"name": "filesystem", "command": sys.executable,
            "args": ["-m", "ab_upstreams.filesystem_server"],
            "env_names": ["AB_FIXTURES_ROOT", "AB_UPSTREAM_LOG"]}
    n0 = await stack.scalar("SELECT count(*) FROM events WHERE type LIKE 'upstream.%'")
    conn_before = stack.state.pool.conns["filesystem"]
    r = await admin.ok("POST", "/v1/upstreams", json=spec)
    assert r["changed"] is False and r["created"] is False
    assert stack.state.pool.conns["filesystem"] is conn_before  # not restarted
    assert await stack.scalar("SELECT count(*) FROM events WHERE type LIKE 'upstream.%'") == n0


async def test_changing_an_upstream_definition_requires_explicit_confirmation(stack):
    admin = stack.ops["admin"]
    changed = {"name": "filesystem", "command": sys.executable,
               "args": ["-c", "print('different program')"], "env_names": []}
    r = await admin.req("POST", "/v1/upstreams", json=changed)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "upstream_definition_changed"
    cmd = await stack.scalar("SELECT args::text FROM upstreams WHERE name = 'filesystem'")
    assert "filesystem_server" in cmd  # nothing changed


async def test_pin_requires_the_reviewed_hash_and_is_idempotent(stack):
    admin = stack.ops["admin"]
    reg = await admin.ok("GET", "/v1/upstreams")
    row = next(t for t in reg["tools"] if t["tool"] == "postgres__select_rows")
    url = "/v1/upstreams/tools/postgres__select_rows/pin"
    desc = row["pinned_description"]
    wrong = await admin.req("POST", url, json={"description": desc, "schema_hash": "0" * 64})
    assert wrong.status_code == 409
    assert wrong.json()["detail"]["code"] == "schema_changed_since_review"
    n0 = await stack.scalar("SELECT count(*) FROM events WHERE type IN ('tool.pinned',"
                            " 'tool.repinned')")
    same = await admin.ok("POST", url, json={"description": desc,
                                             "schema_hash": row["observed_hash"]})
    assert same["changed"] is False
    assert await stack.scalar("SELECT count(*) FROM events WHERE type IN ('tool.pinned',"
                              " 'tool.repinned')") == n0  # repeated verification adds no events


async def test_settings_default_to_safe_limits():
    s = Settings(database_url="postgresql+asyncpg://x:y@h/d", signing_key_file="/nonexistent")
    assert s.allow_self_approval is False and s.secure_cookies is True
    assert s.metrics_token is None and s.task_concurrency <= 64


async def test_overdue_signing_fails_readiness_and_denies_calls_until_it_recovers(stack, monkeypatch):
    """GR-11 / T-EV-08: with the signer unavailable the system stops accepting new work."""
    import httpx
    from agent_boundary.evidence import service

    _, tok = await stack.new_task()
    assert "ok" in await stack.call(tok, "filesystem__read_file", READ)  # healthy baseline

    async def unavailable(*a, **k):
        raise RuntimeError("signer unavailable")

    monkeypatch.setattr(service, "create_checkpoint", unavailable)
    stack.settings.signer_stale_after_s = 1.0
    gw = stack.state.gateway
    try:
        # create an event that cannot be signed, then wait for it to become overdue
        await stack.call(tok, "filesystem__read_file", READ)
        await asyncio.sleep(2.5)
        gw._signer_checked = 0.0  # drop the 1 s cache so the next call re-reads state
        before = len(stack.upstream_requests())
        r = await stack.call(tok, "filesystem__read_file", READ)
        assert r["error"]["code"] == "service_unavailable"
        assert len(stack.upstream_requests()) == before  # not executed
        async with httpx.AsyncClient(base_url=stack.base) as c:
            ready = await c.get("/v1/health/ready")
        assert ready.status_code == 503 and ready.json()["checks"]["signer"]["ok"] is False
    finally:
        monkeypatch.undo()
        stack.settings.signer_stale_after_s = 30.0
    for _ in range(40):  # the real checkpoint loop catches up and the system recovers
        await asyncio.sleep(0.5)
        gw._signer_checked = 0.0
        if "ok" in await stack.call(tok, "filesystem__read_file", READ):
            break
    else:
        pytest.fail("system did not recover after signing resumed")
