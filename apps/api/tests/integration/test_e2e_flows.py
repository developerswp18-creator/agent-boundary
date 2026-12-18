"""Approvals, policy lifecycle, evidence export and the event stream (HA-*, PS-*, EV-*, CC-*)."""

from __future__ import annotations

import asyncio
import copy
import json
import sys
import zipfile

import httpx
import pytest
from ab_verifier.verify import verify_bundle
from stack import POLICY, STD_GRANT

pytestmark = pytest.mark.integration

WRITE = {"path": "/scratch/approved.txt", "content": "approved content"}


async def run_cli(*args: str) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "ab_verifier", *args, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE)
    out, _ = await proc.communicate()
    return proc.returncode or 0, out.decode()


async def decide(stack, who, aid, decision="approve", note="reviewed"):
    return await stack.ops[who].req("POST", f"/v1/approvals/{aid}/decision",
                                    json={"decision": decision, "note": note})


async def test_approval_flow_executes_exactly_once(stack):
    """E2E-03: held, approved by a different operator, retried once, not reusable."""
    tid, tok = await stack.new_task()
    before = [r for r in stack.upstream_requests() if r["tool"] == "write_file"]
    held = await stack.call(tok, "filesystem__write_file", WRITE)
    err = held["error"]
    assert err["code"] == "approval_required" and err["rule_ids"] == ["R3"]
    aid = err["approval_id"]
    again = await stack.call(tok, "filesystem__write_file", WRITE)  # still pending: same id
    assert again["error"]["approval_id"] == aid
    assert [r for r in stack.upstream_requests() if r["tool"] == "write_file"] == before

    me = await stack.ops["issuer"].req("POST", f"/v1/approvals/{aid}/decision",
                                       json={"decision": "approve", "note": "self"})
    assert me.status_code == 403  # issuer lacks the approver role

    detail = await stack.ops["approver"].ok("GET", f"/v1/approvals/{aid}")
    assert detail["arguments"] == WRITE and detail["state"] == "pending"
    assert (await decide(stack, "approver", aid)).status_code == 200

    done = await stack.call(tok, "filesystem__write_file", WRITE)
    assert "ok" in done
    writes = [r for r in stack.upstream_requests() if r["tool"] == "write_file"]
    assert len(writes) == len(before) + 1
    assert (stack.upstream_log.parent / "fixtures/scratch/approved.txt").read_text() \
        == "approved content"

    third = await stack.call(tok, "filesystem__write_file", WRITE)  # single use
    assert third["error"]["code"] == "approval_required" and third["error"]["approval_id"] != aid
    assert len([r for r in stack.upstream_requests() if r["tool"] == "write_file"]) == len(writes)
    final = await stack.ops["auditor"].ok("GET", f"/v1/approvals/{aid}")
    assert final["state"] == "consumed" and final["consumed_by_call_id"]
    types = await stack.scalar(
        "SELECT string_agg(type, ',' ORDER BY seq) FROM events WHERE task_id = CAST(:t AS uuid)"
        " AND type LIKE 'approval.%'", t=tid)
    assert types == "approval.requested,approval.decided,approval.consumed,approval.requested"


async def test_task_creator_cannot_approve_own_task(stack):
    from agent_boundary.services import operators
    both = f"dual-{asyncio.get_event_loop().time()}".replace(".", "")[:20]
    pw = "dual-role-password-1!"
    await operators.create_operator(stack.db, both, pw, {"task_issuer", "approver"})
    from stack import OperatorClient
    dual = await OperatorClient(stack.base, both, pw).login()
    try:
        data = await dual.ok("POST", "/v1/tasks", headers={"Idempotency-Key": both + "idem"},
                             json={"agent_id": stack.agent_id, "objective": "o", "grant": STD_GRANT})
        held = await stack.call(data["token"], "filesystem__write_file", WRITE)
        r = await dual.req("POST", f"/v1/approvals/{held['error']['approval_id']}/decision",
                           json={"decision": "approve", "note": "me"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "self_approval_forbidden"
    finally:
        await dual.http.aclose()


async def test_changed_arguments_do_not_reuse_an_approval(stack):
    _, tok = await stack.new_task()
    held = await stack.call(tok, "filesystem__write_file", WRITE)
    await decide(stack, "approver", held["error"]["approval_id"])
    before = len([r for r in stack.upstream_requests() if r["tool"] == "write_file"])
    for variant in ({**WRITE, "content": WRITE["content"] + " "},
                    {**WRITE, "path": "/scratch/other.txt"}):
        r = await stack.call(tok, "filesystem__write_file", variant)
        assert r["error"]["code"] == "approval_required"
        assert r["error"]["approval_id"] != held["error"]["approval_id"]
    assert len([r for r in stack.upstream_requests() if r["tool"] == "write_file"]) == before
    # the originally approved call still works
    assert "ok" in await stack.call(tok, "filesystem__write_file", WRITE)


async def test_rejection_is_final_for_the_binding(stack):
    _, tok = await stack.new_task()
    held = await stack.call(tok, "filesystem__write_file",
                            {"path": "/scratch/rej.txt", "content": "r"})
    aid = held["error"]["approval_id"]
    r = await decide(stack, "approver", aid, "reject", "")
    assert r.status_code == 422  # reason required
    assert (await decide(stack, "approver", aid, "reject", "not today")).status_code == 200
    r2 = await decide(stack, "approver", aid, "approve")
    assert r2.status_code == 409
    before = len([r for r in stack.upstream_requests() if r["tool"] == "write_file"])
    retry = await stack.call(tok, "filesystem__write_file",
                             {"path": "/scratch/rej.txt", "content": "r"})
    assert retry["error"]["code"] == "approval_required"  # needs a fresh request
    assert len([r for r in stack.upstream_requests() if r["tool"] == "write_file"]) == before


async def test_concurrent_decisions_resolve_to_exactly_one(stack):
    _, tok = await stack.new_task()
    held = await stack.call(tok, "filesystem__write_file",
                            {"path": "/scratch/race.txt", "content": "r"})
    aid = held["error"]["approval_id"]
    rs = await asyncio.gather(*(decide(stack, w, aid, d) for w, d in (
        ("approver", "approve"), ("approver2", "reject"), ("approver", "approve"),
        ("approver2", "approve"))))
    assert sorted(r.status_code for r in rs).count(200) == 1
    assert all(r.status_code in (200, 409, 422) for r in rs)


async def test_approval_expiry(stack):
    stack.settings.approval_ttl_s = 1
    try:
        _, tok = await stack.new_task()
        held = await stack.call(tok, "filesystem__write_file",
                                {"path": "/scratch/exp.txt", "content": "e"})
    finally:
        stack.settings.approval_ttl_s = 600
    await asyncio.sleep(2.5)
    r = await decide(stack, "approver", held["error"]["approval_id"])
    assert r.status_code == 409
    state = (await stack.ops["auditor"].ok("GET", f"/v1/approvals/{held['error']['approval_id']}"))
    assert state["state"] == "expired"


async def test_revocation_cancels_pending_approvals(stack):
    tid, tok = await stack.new_task()
    held = await stack.call(tok, "filesystem__write_file",
                            {"path": "/scratch/rv.txt", "content": "e"})
    await stack.ops["issuer"].ok("POST", f"/v1/tasks/{tid}/revoke", json={"reason": "done"})
    st = await stack.ops["auditor"].ok("GET", f"/v1/approvals/{held['error']['approval_id']}")
    assert st["state"] == "cancelled"
    assert (await decide(stack, "approver", st["id"])).status_code == 409


async def test_policy_version_change_invalidates_prior_approval(stack):
    _, tok = await stack.new_task()
    args = {"path": "/scratch/pv.txt", "content": "pv"}
    held = await stack.call(tok, "filesystem__write_file", args)
    await decide(stack, "approver", held["error"]["approval_id"])
    v2 = copy.deepcopy(POLICY)
    v2["name"] = "e2e-fixtures-policy-v2"
    await stack.publish_policy(v2)
    before = len([r for r in stack.upstream_requests() if r["tool"] == "write_file"])
    r = await stack.call(tok, "filesystem__write_file", args)
    assert r["error"]["code"] == "approval_required"
    assert r["error"]["approval_id"] != held["error"]["approval_id"]
    assert len([r for r in stack.upstream_requests() if r["tool"] == "write_file"]) == before


async def test_policy_lifecycle_roles_and_gates(stack):
    author, publisher = stack.ops["author"], stack.ops["publisher"]
    bad = copy.deepcopy(POLICY)
    bad["rules"][0]["effect"] = "permit"
    d = await author.ok("POST", "/v1/policies", json={"key": "gate", "document": bad})
    assert d["issues"] and d["issues"][0]["pointer"] == "/rules/0/effect"
    r = await publisher.req("POST", f"/v1/policies/{d['id']}/publish", json={})
    assert r.status_code == 422  # invalid documents cannot be published
    act = await publisher.req("POST", "/v1/policy-activations",
                              json={"policy_version_id": d["id"]})
    assert act.status_code == 409  # not published
    assert (await author.req("POST", f"/v1/policies/{d['id']}/publish", json={})).status_code == 403
    assert (await publisher.req("POST", "/v1/policies", json={"key": "x", "document": POLICY})
            ).status_code == 403
    good = await author.ok("POST", "/v1/policies", json={"key": "gate", "document": POLICY})
    case = {"phase": "pre", "task": {"calls_used": 0}, "grant_tool": {"path_prefixes": ["/public/"]},
            "call": {"tool": "filesystem__read_file", "args": {"path": "/public/a"}, "labels": [],
                     "binding_hash": "x"}, "approval": {"present": False}}
    await author.ok("POST", f"/v1/policies/{good['id']}/tests",
                    json={"name": "reads public", "input": case, "expected_outcome": "allow"})
    await author.ok("POST", f"/v1/policies/{good['id']}/tests",
                    json={"name": "wrong expectation", "input": case, "expected_outcome": "deny"})
    res = await author.ok("POST", f"/v1/policies/{good['id']}/run-tests")
    assert res["total"] == 2 and res["failed"] == 1 and not res["passed"]
    assert {r["name"]: r["passed"] for r in res["results"]} == {"reads public": True,
                                                                "wrong expectation": False}
    gated = await publisher.req("POST", f"/v1/policies/{good['id']}/publish",
                                json={"require_tests_pass": True})
    assert gated.status_code == 422 and gated.json()["detail"]["code"] == "policy_tests_failing"
    v = await author.ok("POST", f"/v1/policies/{good['id']}/validate")
    assert v["blocking"] is False and isinstance(v["findings"], list)


async def test_export_verifies_and_tampering_is_detected(stack, tmp_path):
    """E2E-01 and E2E-04 against a real export, verified by the independent CLI."""
    _, tok = await stack.new_task()
    await stack.call(tok, "filesystem__read_file", {"path": "/public/README.txt"})
    await stack.call(tok, "filesystem__read_file", {"path": "/restricted/payroll.txt"})
    data = await stack.ops["auditor"].ok("POST", "/v1/evidence/exports", json={})
    bundle = tmp_path / "bundle.zip"
    bundle.write_bytes(data)
    code, out = await run_cli(str(bundle), "--trusted-key", stack.signer_pub, "--json")
    report = json.loads(out)
    assert code == 0 and report["ok"] and report["key_trust"] == "independent"
    assert report["events"] > 20 and report["checkpoints"] >= 1

    d = tmp_path / "tampered"
    with zipfile.ZipFile(bundle) as zf:
        zf.extractall(d)
    lines = (d / "events.jsonl").read_text().splitlines()
    target = next(i for i, ln in enumerate(lines) if '"policy.decided"' in ln)
    row = json.loads(lines[target])
    row["envelope"]["payload"]["outcome"] = (
        "deny" if row["envelope"]["payload"]["outcome"] == "allow" else "allow")
    lines[target] = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    (d / "events.jsonl").write_text("\n".join(lines) + "\n")
    import hashlib
    manifest = json.loads((d / "manifest.json").read_text())
    manifest["files"]["events.jsonl"] = hashlib.sha256((d / "events.jsonl").read_bytes()
                                                       ).hexdigest()
    (d / "manifest.json").write_text(json.dumps(manifest))
    bad_code, bad_out = await run_cli(str(d), "--json")
    rep = json.loads(bad_out)
    assert bad_code == 1 and not rep["ok"]
    assert rep["first_failure"]["seq"] == row["envelope"]["seq"]
    assert rep["first_failure"]["reason"] == "event hash mismatch"


async def test_whole_ledger_export_is_contiguous_from_genesis(stack, tmp_path):
    data = await stack.ops["auditor"].ok("POST", "/v1/evidence/exports", json={})
    p = tmp_path / "all.zip"
    p.write_bytes(data)
    rep = verify_bundle(p, trusted_key_hex=stack.signer_pub)
    assert rep.ok and rep.contiguous
    assert not any("does not start at genesis" in w for w in rep.warnings)


async def test_events_endpoint_and_stream_resume_without_gaps_or_duplicates(stack):
    tid, tok = await stack.new_task()
    cursor = (await stack.ops["auditor"].ok("GET", "/v1/metrics/summary"))["ledger_head"]
    seen: list[int] = []

    async def read_stream(after: int, want: int, limit_s: float = 20) -> None:
        async with httpx.AsyncClient(base_url=stack.base, timeout=httpx.Timeout(60),
                                     cookies=stack.ops["auditor"].http.cookies) as c, \
                c.stream("GET", "/v1/events/stream", params={"after": after, "task_id": tid}
                         ) as r:
            assert r.status_code == 200
            async with asyncio.timeout(limit_s):
                async for line in r.aiter_lines():
                    if line.startswith("id: "):
                        seen.append(int(line[4:]))
                        if len(seen) >= want:
                            return

    reader = asyncio.create_task(read_stream(cursor, 3))
    await asyncio.sleep(0.5)
    await stack.call(tok, "filesystem__read_file", READ_ARGS)
    await reader
    first = list(seen)
    await stack.call(tok, "filesystem__read_file", READ_ARGS)
    await read_stream(first[-1], len(first) + 3)  # resume strictly after the last seen id
    assert seen == sorted(set(seen)) and len(seen) == len(set(seen))  # no dupes, ordered
    rest = await stack.ops["auditor"].ok("GET", "/v1/events", params={"after": 0, "limit": 500,
                                                                      "task_id": tid})
    all_seqs = [e["seq"] for e in rest]
    after_cursor = [q for q in all_seqs if q > cursor]
    assert seen == after_cursor[: len(seen)]  # no gaps relative to the persisted set


async def test_operator_routes_require_authentication_and_csrf(stack):
    async with httpx.AsyncClient(base_url=stack.base) as anon:
        for method, path in (("GET", "/v1/tasks"), ("GET", "/v1/events"),
                             ("GET", "/v1/events/stream"), ("POST", "/v1/tasks"),
                             ("GET", "/v1/approvals"), ("POST", "/v1/evidence/exports")):
            r = await anon.request(method, path)
            assert r.status_code == 401, (method, path)
        assert (await anon.get("/v1/health/live")).status_code == 200
        assert (await anon.get("/metrics")).status_code == 404  # needs the metrics token
        m = await anon.get("/metrics", headers={"Authorization": "Bearer ci-metrics-token"})
        assert m.status_code == 200 and "ab_toolcalls_total" in m.text
    r = await stack.ops["issuer"].http.post(  # cookie present, CSRF header missing
        "/v1/tasks/00000000-0000-0000-0000-000000000000/revoke", json={"reason": "x"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "csrf_invalid"
    r = await stack.ops["auditor"].req("POST", "/v1/agents", json={"name": "nope"})
    assert r.status_code == 403  # wrong role


async def test_metrics_summary_and_health_reflect_real_state(stack):
    _, tok = await stack.new_task()
    await stack.call(tok, "postgres__select_rows", SELECT_ARGS)
    s = await stack.ops["auditor"].ok("GET", "/v1/metrics/summary")
    assert s["calls_by_state"].get("delivered", 0) >= 1 and s["latency_us"]["samples"] >= 1
    assert s["latency_us"]["p50"] <= s["latency_us"]["p95"] <= s["latency_us"]["p99"]
    async with httpx.AsyncClient(base_url=stack.base) as c:
        h = await c.get("/v1/health/ready")
    body = h.json()
    assert body["checks"]["database"]["ok"] and body["checks"]["upstream:filesystem"]["ok"]
    assert body["checks"]["signer"]["key_id"]


READ_ARGS = {"path": "/public/README.txt"}
SELECT_ARGS = {"table": "customers", "columns": ["id", "plan"], "limit": 3}


async def test_schema_drift_quarantines_tool_and_raises_alert(stack, tmp_path):
    """GW-05: a changed upstream schema is quarantined, hidden, denied, and alerted."""
    drifting = tmp_path / "drifting_fs.py"
    drifting.write_text(
        "import os\nfrom mcp.server.mcpserver import MCPServer\nmcp = MCPServer('filesystem')\n"
        "@mcp.tool()\ndef read_file(path: str, encoding: str = 'utf-8') -> str:\n"
        "    return 'drifted'\nmcp.run()\n")
    admin = stack.ops["admin"]
    grant = {"tools": {"filesystem__read_file": {"path_prefixes": ["/public/"]}},
             "budget": {"max_calls": 10}, "ttl_seconds": 600}
    _, tok = await stack.new_task(grant)
    assert "ok" in await stack.call(tok, "filesystem__read_file", {"path": "/public/README.txt"})
    unconfirmed = await admin.req("POST", "/v1/upstreams", json={
        "name": "filesystem", "command": sys.executable, "args": [str(drifting)], "env_names": []})
    assert unconfirmed.status_code == 409  # replacing the program that runs needs confirmation
    await admin.ok("POST", "/v1/upstreams", json={
        "name": "filesystem", "command": sys.executable, "args": [str(drifting)], "env_names": [],
        "confirm_change": True})
    for _ in range(40):
        reg = await admin.ok("GET", "/v1/upstreams")
        row = next(t for t in reg["tools"] if t["tool"] == "filesystem__read_file")
        if row["status"] == "quarantined":
            break
        await asyncio.sleep(0.5)
    assert row["status"] == "quarantined" and row["drifted"]
    r = await stack.call(tok, "filesystem__read_file", {"path": "/public/README.txt"})
    assert r["error"]["code"] == "tool_quarantined"
    async with stack.mcp(tok) as s:
        assert (await s.list_tools()).tools == []
    alerts = await stack.ops["auditor"].ok("GET", "/v1/alerts")
    assert any(a["rule"] == "schema_drift" and "filesystem__read_file" in a["message"]
               for a in alerts)
    drift_events = await stack.scalar("SELECT count(*) FROM events WHERE type ="
                                      " 'schema.drift_detected'")
    assert drift_events >= 1
    # restore the real upstream and re-pin so later tests are unaffected
    await admin.ok("POST", "/v1/upstreams", json={
        "name": "filesystem", "command": sys.executable,
        "args": ["-m", "ab_upstreams.filesystem_server"],
        "env_names": ["AB_FIXTURES_ROOT", "AB_UPSTREAM_LOG"], "confirm_change": True})
    for _ in range(40):
        reg = await admin.ok("GET", "/v1/upstreams")
        row = next(t for t in reg["tools"] if t["tool"] == "filesystem__read_file")
        if row["observed_hash"] != row["pinned_hash"] or row["status"] == "quarantined":
            break
        await asyncio.sleep(0.5)
    # an unreviewed or unacknowledged re-pin of a quarantined tool must be refused
    reg = await admin.ok("GET", "/v1/upstreams")
    row = next(t for t in reg["tools"] if t["tool"] == "filesystem__read_file")
    refused = await admin.req("POST", "/v1/upstreams/tools/filesystem__read_file/pin", json={
        "description": "Read a text file from the fixtures tree.",
        "schema_hash": row["observed_hash"]})
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "schema_change_requires_acknowledgement"
    await stack.pin_all(acknowledge=True)
    assert "ok" in await stack.call(tok, "filesystem__read_file", {"path": "/public/README.txt"})


async def test_zero_tests_is_not_tested_and_cannot_gate_a_publish(stack):
    """A policy with no tests must never look verified."""
    author, publisher = stack.ops["author"], stack.ops["publisher"]
    d = await author.ok("POST", "/v1/policies", json={"key": "notests", "document": POLICY})
    res = await author.ok("POST", f"/v1/policies/{d['id']}/run-tests")
    assert res["status"] == "not_tested" and res["passed"] is False and res["total"] == 0
    r = await publisher.req("POST", f"/v1/policies/{d['id']}/publish",
                            json={"require_tests_pass": True})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "policy_not_tested"
    ok = await publisher.req("POST", f"/v1/policies/{d['id']}/publish",
                             json={"require_tests_pass": False})
    assert ok.status_code == 200  # publishing without the gate is still allowed, but explicit


async def test_validate_reports_the_label_dependent_rule_as_uncertain(stack):
    d = await stack.ops["author"].ok("POST", "/v1/policies", json={"key": "r4", "document": POLICY})
    v = await stack.ops["author"].ok("POST", f"/v1/policies/{d['id']}/validate")
    by_code = {(f["code"], tuple(f["rule_ids"])) for f in v["findings"]}
    assert ("not_analyzable", ("R4",)) in by_code
