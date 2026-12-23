"""Phase 004.1 regression coverage: access map, metric ranges, topology, approvals context."""

from __future__ import annotations

import re

import pytest

pytestmark = pytest.mark.integration

ROLE_USERS = ["admin", "author", "publisher", "issuer", "approver", "auditor"]
READ = {"path": "/public/README.txt"}
WRITE = {"path": "/scratch/st.txt", "content": "x"}


def _permission_files() -> dict[str, str]:
    from pathlib import Path

    d = Path(__file__).resolve().parents[4] / "docs/operations/permissions"
    return {p.stem: p.read_text() for p in sorted(d.glob("*.md"))}


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "00000000-0000-0000-0000-000000000000", path)


async def test_access_map_matches_server_enforcement_for_every_role(stack):
    """ST-03: the UI map is derived from the declarations; a 'false' entry is really refused."""
    for who in ROLE_USERS:
        client = stack.ops[who]
        me = await client.ok("GET", "/v1/auth/me")
        access = me["access"]
        assert access and any(v for v in access.values())
        for key, allowed in access.items():
            method, path = key.split(" ", 1)
            if method != "GET" or "{" in path or path.endswith("/stream"):
                continue
            r = await client.req(method, path)
            if not allowed:
                assert r.status_code == 403, f"{who} {key} map says denied, got {r.status_code}"
            else:
                assert r.status_code != 403, f"{who} {key} map says allowed, got 403"


async def test_access_map_denies_unprivileged_mutations(stack):
    me = await stack.ops["auditor"].ok("GET", "/v1/auth/me")
    assert me["access"]["POST /v1/evidence/exports"] is True
    assert me["access"]["POST /v1/upstreams"] is False
    assert me["access"]["POST /v1/tasks"] is False
    r = await stack.ops["auditor"].req("POST", "/v1/tasks", json={})
    assert r.status_code == 403
    appr = await stack.ops["approver"].ok("GET", "/v1/auth/me")
    assert appr["access"]["POST /v1/evidence/exports"] is False
    r = await stack.ops["approver"].req("POST", "/v1/evidence/exports", json={})
    assert r.status_code == 403


async def test_metric_ranges_validated_and_labelled(stack):
    _, tok = await stack.new_task()
    await stack.call(tok, "filesystem__read_file", READ)
    for key, minutes in (("15m", 15), ("1h", 60), ("6h", 360), ("24h", 1440), ("7d", 10080)):
        s = await stack.ops["auditor"].ok("GET", f"/v1/metrics/summary?range={key}")
        assert s["range"]["key"] == key and s["range"]["minutes"] == minutes
        assert s["range"]["tz"] == "UTC" and s["range"]["from"].endswith("Z")
        assert "active_tasks" in s["current"] and s["gateway_overhead"]["scope"]
    r = await stack.ops["auditor"].req("GET", "/v1/metrics/summary?range=3y")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_range"
    legacy = await stack.ops["auditor"].ok("GET", "/v1/metrics/summary")
    assert "window_minutes" in legacy and "calls_by_state" in legacy


async def test_metric_range_boundary_excludes_older_calls(stack):
    from sqlalchemy import text

    _, tok = await stack.new_task()
    await stack.call(tok, "filesystem__read_file", READ)
    n = (await stack.ops["auditor"].ok("GET", "/v1/metrics/summary?range=15m"))["calls_total"]
    assert n >= 1
    async with stack.db.begin() as conn:
        await conn.execute(text("UPDATE tool_calls SET created_at = now() - interval '2 hours'"))
    short = await stack.ops["auditor"].ok("GET", "/v1/metrics/summary?range=15m")
    longer = await stack.ops["auditor"].ok("GET", "/v1/metrics/summary?range=6h")
    assert short["calls_total"] == 0 and longer["calls_total"] >= n


async def test_topology_shows_agents_tasks_and_unregistered_requests(stack):
    tid, tok = await stack.new_task()
    await stack.call(tok, "filesystem__read_file", READ)
    await stack.call(tok, "filesystem__does_not_exist", READ)
    topo = await stack.ops["auditor"].ok("GET", "/v1/topology")
    kinds = {n["kind"] for n in topo["nodes"]}
    assert {"upstream", "tool", "agent", "task", "requested_tool"} <= kinds
    ids = {n["id"] for n in topo["nodes"]}
    assert f"task:{tid}" in ids and "requested:filesystem__does_not_exist" in ids
    assert "tool:filesystem__does_not_exist" not in ids
    assert any(e["kind"] == "issued" and e["target"] == f"task:{tid}" for e in topo["edges"])
    calls = [e for e in topo["edges"] if e["kind"] == "calls" and e["source"] == f"task:{tid}"]
    assert len({(e["source"], e["target"]) for e in calls}) == len(calls)  # aggregated


async def test_approvals_carry_review_context(stack):
    tid, tok = await stack.new_task()
    held = await stack.call(tok, "filesystem__write_file", WRITE)
    assert held["error"]["code"] == "approval_required"
    items = await stack.ops["approver"].ok("GET", "/v1/approvals?state=pending")
    a = next(x for x in items if x["task_id"] == tid)
    for k in ("agent", "task_state", "seconds_remaining", "policy_decision", "rule_ids"):
        assert k in a, k
    assert a["seconds_remaining"] > 0 and a["agent"]
    r = await stack.ops["approver"].req("POST", f"/v1/approvals/{a['id']}/decision",
                                        json={"decision": "reject", "note": "no"})
    assert r.status_code < 300, r.text
    detail = await stack.ops["auditor"].ok("GET", f"/v1/approvals/{a['id']}")
    assert detail["decided_by_username"].startswith("approver-")
    assert detail["state"] == "rejected"
    history = await stack.ops["auditor"].ok("GET", "/v1/approvals?state=rejected")
    assert any(x["id"] == a["id"] for x in history)


async def test_role_permissions_doc_matches_declarations(stack):
    """ST-03, P-6: docs/operations/permissions/*.md list exactly the declared routes and roles.

    Each route is documented once, in the file of the router that declares it.
    """
    from agent_boundary.api import routes as core_routes
    from agent_boundary.api.deps import _iter_routes, route_declarations
    from agent_boundary.api.routers import ROUTERS

    all_roles = {"admin", "approver", "auditor", "policy_author", "policy_publisher",
                 "task_issuer"}
    files = _permission_files()
    assert set(files) == {"core", "operations", "evidence", "agent", "analyst"}
    documented: dict[str, set[str]] = {}
    where: dict[str, str] = {}
    for area, text in files.items():
        for line in text.splitlines():
            m = re.match(r"\| `([A-Z]+ [^`]+)` \| (.+) \|$", line)
            if m:
                key, cell = m.group(1), m.group(2).strip()
                assert key not in documented, f"{key} documented in {where.get(key)} and {area}"
                where[key] = area
                documented[key] = (all_roles if cell == "all six roles" else
                                   {"*"} if cell == "any signed-in operator" else
                                   set(cell.split(",")))
    declared: dict[str, set[str]] = {}
    for key, decl in route_declarations(stack.root.api).items():
        if decl in ("public", "MISSING") or key.split()[0] in ("HEAD", "OPTIONS"):
            continue
        declared[key] = {"*"} if decl == "any_operator" else set(decl.split(","))
    assert documented == declared
    owner = {f"{m} {r.path}": "core" for r in _iter_routes(core_routes.router.routes)
             for m in r.methods or ()}
    for area, router in ROUTERS:
        owner |= {f"{m} {r.path}": area for r in _iter_routes(router.routes) for m in r.methods or ()}
    for key, area in where.items():
        assert owner.get(key) == area, f"{key} is documented in {area}.md but declared in {owner.get(key)}"


async def test_revoking_the_task_after_approval_prevents_the_write(stack):
    """ST-06: authority revoked between approval and retry means no upstream write."""
    tid, tok = await stack.new_task()
    held = await stack.call(tok, "filesystem__write_file", WRITE)
    aid = held["error"]["approval_id"]
    r = await stack.ops["approver"].req("POST", f"/v1/approvals/{aid}/decision",
                                        json={"decision": "approve", "note": "ok"})
    assert r.status_code == 200
    before = [x for x in stack.upstream_requests() if x["tool"] == "write_file"]
    await stack.ops["issuer"].ok("POST", f"/v1/tasks/{tid}/revoke", json={"reason": "changed"})
    after = await stack.call(tok, "filesystem__write_file", WRITE)
    assert "error" in after and "ok" not in after
    assert [x for x in stack.upstream_requests() if x["tool"] == "write_file"] == before
