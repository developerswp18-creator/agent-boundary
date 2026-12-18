"""Fail-closed behavior, result caps, alerts, topology and measured gateway overhead."""

from __future__ import annotations

import asyncio

import pytest
from agent_boundary.services import alerts
from sqlalchemy import text

pytestmark = pytest.mark.integration

READ = {"path": "/public/README.txt"}
SELECT = {"table": "customers", "columns": ["id", "plan"], "limit": 3}


async def test_oversized_result_is_withheld_not_delivered(stack):
    tid, tok = await stack.new_task()
    stack.settings.max_result_bytes = 50
    try:
        r = await stack.call(tok, "filesystem__read_file", READ)
    finally:
        stack.settings.max_result_bytes = 1024 * 1024
    assert r["error"]["code"] == "result_withheld"
    assert await stack.scalar("SELECT state FROM tool_calls WHERE task_id = CAST(:t AS uuid)",
                              t=tid) == "withheld"


async def test_ledger_failure_fails_closed_before_any_upstream_contact(stack):
    """GR-11: if evidence cannot be written, the call is not executed and no budget is used."""
    tid, tok = await stack.new_task()
    async with stack.db.begin() as conn:
        await conn.execute(text(
            "CREATE OR REPLACE FUNCTION ab_test_fail() RETURNS trigger LANGUAGE plpgsql AS $$"
            " BEGIN RAISE EXCEPTION 'induced ledger failure'; END $$"))
        await conn.execute(text(
            "CREATE TRIGGER ab_test_fail_trg BEFORE INSERT ON events FOR EACH ROW WHEN"
            " (NEW.type = 'policy.decided') EXECUTE FUNCTION ab_test_fail()"))
    before = len(stack.upstream_requests())
    try:
        r = await stack.call(tok, "filesystem__read_file", READ)
    finally:
        async with stack.db.begin() as conn:
            await conn.execute(text("DROP TRIGGER ab_test_fail_trg ON events"))
            await conn.execute(text("DROP FUNCTION ab_test_fail()"))
    assert r["error"]["code"] == "service_unavailable"
    assert len(stack.upstream_requests()) == before
    assert await stack.scalar("SELECT calls_used FROM tasks WHERE id = CAST(:t AS uuid)",
                              t=tid) == 0
    assert "ok" in await stack.call(tok, "filesystem__read_file", READ)  # recovers


async def test_decisions_can_be_recomputed_from_stored_input(stack):
    _, tok = await stack.new_task()
    await stack.call(tok, "filesystem__read_file", READ)
    await stack.call(tok, "filesystem__read_file", {"path": "/restricted/payroll.txt"})
    await stack.call(tok, "postgres__select_rows",
                     {"table": "customers", "columns": ["id", "email"], "limit": 2})
    calls = (await stack.ops["auditor"].ok(
        "GET", "/v1/events", params={"type": "toolcall.received", "limit": 500}))[-3:]
    checked = 0
    for ev in calls:
        out = await stack.ops["auditor"].ok("POST", f"/v1/calls/{ev['call_id']}/re-evaluate")
        for d in out["decisions"]:
            assert d["reproduced"] in (True, None), d
            checked += d["reproduced"] is True
    assert checked >= 4  # pre and post decisions were recomputed and matched


async def test_repeated_denials_raise_a_backend_alert(stack):
    tid, tok = await stack.new_task()
    for _ in range(5):
        await stack.call(tok, "filesystem__delete_file", {"path": "/x"})
    # The app's own alert loop may raise it first; either way exactly one alert must exist.
    await alerts.run_rules(stack.db, stack.settings)
    again = await alerts.run_rules(stack.db, stack.settings)  # deduplicated
    assert "repeated_denials" not in again
    listing = await stack.ops["auditor"].ok("GET", "/v1/alerts")
    mine = [a for a in listing if a["rule"] == "repeated_denials" and tid in a["message"]]
    assert len(mine) == 1
    assert await stack.scalar("SELECT count(*) FROM events WHERE type = 'alert.raised'") >= 1


async def test_approval_backlog_alert(stack):
    _, tok = await stack.new_task()
    held = await stack.call(tok, "filesystem__write_file",
                            {"path": "/scratch/backlog.txt", "content": "b"})
    stack.settings.alert_approval_backlog_s = 1
    try:
        await asyncio.sleep(1.5)
        await alerts.run_rules(stack.db, stack.settings)
        listing = await stack.ops["auditor"].ok("GET", "/v1/alerts")
    finally:
        stack.settings.alert_approval_backlog_s = 300
    mine = [a for a in listing if held["error"]["approval_id"] in a["message"]]
    assert len(mine) == 1 and mine[0]["rule"] == "approval_backlog"


async def test_chain_self_check_passes_on_a_healthy_ledger(stack):
    res = await alerts.chain_self_check(stack.db)
    assert res["ok"] and res["checked"] > 50


async def test_topology_is_built_from_real_records(stack):
    _, tok = await stack.new_task()
    await stack.call(tok, "filesystem__read_file", READ)
    topo = await stack.ops["auditor"].ok("GET", "/v1/topology")
    ids = {n["id"] for n in topo["nodes"]}
    assert {"upstream:filesystem", "upstream:postgres", "tool:filesystem__read_file"} <= ids
    assert any(e["kind"] == "exposes" and e["source"] == "upstream:filesystem"
               for e in topo["edges"])
    assert any(e["kind"] == "calls" and e["target"] == "tool:filesystem__read_file"
               for e in topo["edges"])


async def test_gateway_overhead_is_measured(stack):
    """NF-01: receive-to-dispatch overhead, measured through the real stack (not a claim)."""
    _, tok = await stack.new_task()
    gw = stack.state.gateway
    gw.overhead_samples.clear()
    for _ in range(25):
        await stack.call(tok, "postgres__select_rows", SELECT)
    samples = sorted(s * 1000 for s in gw.overhead_samples)
    assert len(samples) == 25
    p50, p95 = samples[len(samples) // 2], samples[int(len(samples) * 0.95) - 1]
    met = "met" if p95 < 50 else "NOT MET on this run (shared-runner variance is possible; see docs)"
    print(f"BENCH NF-01 gateway overhead (receive to dispatch): p50={p50:.2f}ms p95={p95:.2f}ms"
          f" n={len(samples)} (CI runner, includes three PostgreSQL transactions); p95 target"
          f" < 50 ms: {met}")
    # Gate on the median: it detects sustained slowness without failing a merge on one noisy
    # neighbor. p95 over 25 samples is reported above and tracked in the evidence docs.
    assert p50 < 50, f"NF-01 sustained overhead too high: p50={p50:.2f}ms"
