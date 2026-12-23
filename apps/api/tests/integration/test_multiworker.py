"""Two separate API processes on one PostgreSQL database (Phase 005.2).

Architecture: the session ``stack`` fixture provides the migrated test database, the registered
upstreams, the signing key and the fixtures. This module starts two more API processes (``A`` and
``B``) with ``uvicorn --factory agent_boundary.api.app:create_app`` on their own ports, sharing
the database, the signing key, the upstream request log and one session secret file. Requests are
routed explicitly: every check states which worker serves each request. Each worker starts its
own upstream processes, and every upstream appends one line per executed request to the shared
log, so execution counts are real.

MCP is served in stateless mode (``stateless_http=True``), so no sticky routing is needed.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import signal
import socket
import subprocess
import sys
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import httpx2
import pytest
import pytest_asyncio
from agent_boundary.services import operators, security
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import text
from stack import POLICY, STD_GRANT

pytestmark = pytest.mark.integration

READ = {"path": "/public/README.txt"}
WRITE = {"path": "/scratch/multiworker.txt", "content": "two workers"}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Worker:
    def __init__(self, name: str, env: dict[str, str], tmp: Path, port: int | None = None):
        self.name, self.env, self.tmp = name, env, tmp
        self.port = port or _free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.proc: subprocess.Popen | None = None
        self.log = tmp / f"worker-{name}.log"

    async def start(self) -> None:
        out = self.log.open("ab")
        self.proc = subprocess.Popen(  # noqa: ASYNC220 - started once, awaited by polling below
            [sys.executable, "-m", "uvicorn", "--factory", "agent_boundary.api.app:create_app",
             "--host", "127.0.0.1", "--port", str(self.port), "--log-level", "warning"],
            env=self.env, stdout=out, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 90
        async with httpx.AsyncClient(timeout=5) as c:
            while time.monotonic() < deadline:
                if self.proc.poll() is not None:
                    raise AssertionError(f"worker {self.name} exited: {self.tail()}")
                try:
                    r = await c.get(f"{self.url}/v1/health/ready")
                    if r.status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.3)
        raise AssertionError(f"worker {self.name} not ready: {self.tail()}")

    async def stop(self, sig: int = signal.SIGTERM) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.send_signal(sig)
            for _ in range(100):
                if self.proc.poll() is not None:
                    break
                await asyncio.sleep(0.1)
            if self.proc.poll() is None:
                self.proc.kill()

    def tail(self) -> str:
        try:
            return self.log.read_text(errors="replace")[-2000:]
        except OSError:
            return ""


@pytest_asyncio.fixture(scope="module")
async def cluster(stack, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("workers")
    secret = tmp / "session.secret"
    security.write_secret_file(secret)
    env = {**os.environ,
           "AB_DATABASE_URL": stack.settings.database_url,
           "AB_SIGNING_KEY_FILE": str(stack.key_path),
           "AB_SESSION_SECRET_FILE": str(secret),
           "AB_SECURE_COOKIES": "false",
           "AB_ALLOWED_HOSTS": '["127.0.0.1:*","localhost:*"]',
           "AB_ALLOWED_ORIGINS": '["http://127.0.0.1:*","http://localhost:*"]',
           "AB_UPSTREAM_TIMEOUT_S": "5", "AB_HEARTBEAT_S": "0.5", "AB_SWEEP_INTERVAL_S": "0.5",
           "AB_CHECKPOINT_EVERY": "50", "AB_CHECKPOINT_IDLE_S": "1",
           "AB_SIGNER_STALE_AFTER_S": "30", "AB_TASK_CONCURRENCY": "64",
           "AB_LOGIN_MAX_ATTEMPTS": "4", "AB_LOGIN_LOCKOUT_S": "60",
           "AB_LOGIN_ADDRESS_MAX_ATTEMPTS": "100000"}
    a, b = Worker("A", env, tmp), Worker("B", env, tmp)
    await asyncio.gather(a.start(), b.start())
    state = {"A": a, "B": b, "env": env, "tmp": tmp, "stack": stack}
    yield state
    for w in [a, b, *[v for v in state.values() if isinstance(v, Worker)]]:
        await w.stop()


async def operator(stack, roles: set[str]) -> tuple[str, str]:
    name, pw = f"mw-{uuid.uuid4().hex[:8]}", uuid.uuid4().hex + "Aa1!"
    await operators.create_operator(stack.db, name, pw, roles, actor="test-setup")
    return name, pw


class Session:
    """One operator's browser: one cookie jar, requests routed to a named worker."""

    def __init__(self, cluster):
        self.c = cluster
        self.http = httpx.AsyncClient(timeout=30)
        self.csrf = ""

    async def login(self, worker: str, user: str, pw: str) -> Session:
        r = await self.http.post(f"{self.c[worker].url}/v1/auth/login",
                                 json={"username": user, "password": pw})
        assert r.status_code == 200, r.text
        self.csrf = r.json()["csrf_token"]
        return self

    async def req(self, worker: str, method: str, path: str, csrf: str | None = None, **kw):
        headers = {"X-CSRF-Token": self.csrf if csrf is None else csrf, **kw.pop("headers", {})}
        return await self.http.request(method, f"{self.c[worker].url}{path}", headers=headers,
                                       **kw)


@asynccontextmanager
async def mcp(url: str, token: str):
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30) as h, \
            streamable_http_client(f"{url}/mcp", http_client=h) as streams, \
            ClientSession(streams[0], streams[1]) as s:
        await s.initialize()
        yield s


async def call(url: str, token: str, tool: str, args: dict) -> dict:
    async with mcp(url, token) as s:
        res = await s.call_tool(tool, args)
    body = "".join(c.text for c in res.content if getattr(c, "type", "") == "text")
    return json.loads(body) if res.is_error else {"ok": body}


async def issue(sess: Session, worker: str, agent_id: str, grant: dict) -> tuple[str, str]:
    r = await sess.req(worker, "POST", "/v1/tasks", headers={"Idempotency-Key": uuid.uuid4().hex},
                       json={"agent_id": agent_id, "objective": "multi-worker", "grant": grant})
    assert r.status_code == 201, r.text
    return r.json()["task_id"], r.json()["token"]


@pytest_asyncio.fixture(scope="module")
async def people(cluster):
    stack = cluster["stack"]
    issuer = await Session(cluster).login("A", *await operator(stack, {"task_issuer"}))
    approver = await Session(cluster).login("B", *await operator(stack, {"approver"}))
    auditor = await Session(cluster).login("A", *await operator(stack, {"auditor"}))
    publisher = await Session(cluster).login("A", *await operator(stack, {"policy_publisher"}))
    author = await Session(cluster).login("B", *await operator(stack, {"policy_author"}))
    r = await issuer.req("B", "POST", "/v1/agents", json={"name": f"mw-{uuid.uuid4().hex[:6]}"})
    assert r.status_code == 201, r.text
    return {"issuer": issuer, "approver": approver, "auditor": auditor, "publisher": publisher,
            "author": author, "agent_id": r.json()["id"]}


async def writes(stack) -> int:
    return len([x for x in stack.upstream_requests() if x["tool"] == "write_file"])


# ---- sessions, CSRF, roles ---------------------------------------------------------------------
async def test_session_and_csrf_issued_by_one_worker_are_valid_on_the_other(cluster, people):
    s = people["issuer"]  # logged in on A
    me = await s.req("B", "GET", "/v1/auth/me")
    assert me.status_code == 200 and "task_issuer" in me.json()["roles"]
    assert me.json()["csrf_token"] == s.csrf  # same derivation on both workers
    ok = await s.req("B", "POST", "/v1/agents", json={"name": f"mw-{uuid.uuid4().hex[:6]}"})
    assert ok.status_code == 201, ok.text
    bad = await s.req("B", "POST", "/v1/agents", csrf="0" * 64,
                      json={"name": f"mw-{uuid.uuid4().hex[:6]}"})
    assert bad.status_code == 403 and bad.json()["detail"]["code"] == "csrf_invalid"


async def test_role_authorization_is_identical_on_both_workers(people):
    for w in ("A", "B"):
        r = await people["auditor"].req(w, "POST", "/v1/agents", json={"name": "nope"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "forbidden"
        assert (await people["auditor"].req(w, "GET", "/v1/approvals")).status_code == 200


async def test_sign_in_throttling_is_shared_by_both_workers(cluster):
    user, pw = await operator(cluster["stack"], {"auditor"})

    async def attempt(w: str, p: str) -> int:
        async with httpx.AsyncClient(timeout=30) as c:
            return (await c.post(f"{cluster[w].url}/v1/auth/login",
                                 json={"username": user, "password": p})).status_code

    codes = await asyncio.gather(*(attempt("AB"[i % 2], f"bad{i}") for i in range(10)))
    assert sorted(codes).count(401) == 4 and sorted(codes).count(429) == 6, codes
    assert await attempt("A", pw) == 429 and await attempt("B", pw) == 429


# ---- budget, revocation, expiry ----------------------------------------------------------------
async def test_budget_is_exact_across_workers_and_each_admitted_call_executes_once(cluster, people):
    stack = cluster["stack"]
    grant = copy.deepcopy(STD_GRANT)
    grant["budget"]["max_calls"] = 4
    tid, tok = await issue(people["issuer"], "A", people["agent_id"], grant)
    gate = asyncio.Event()
    opened = 0

    async def one(i: int):
        nonlocal opened
        async with mcp(cluster["AB"[i % 2]].url, tok) as s:
            opened += 1
            await gate.wait()
            res = await s.call_tool("filesystem__read_file", READ)
        return not res.is_error

    before = len(stack.upstream_requests())
    tasks = [asyncio.create_task(one(i)) for i in range(12)]
    for _ in range(300):
        if opened == 12:
            break
        await asyncio.sleep(0.05)
    gate.set()
    results = await asyncio.wait_for(asyncio.gather(*tasks), 60)
    async with stack.db.begin() as conn:
        used = (await conn.execute(text("SELECT calls_used FROM tasks WHERE id = CAST(:t AS uuid)"),
                                   {"t": tid})).scalar_one()
        states = (await conn.execute(text(
            "SELECT state, coalesce(error_code,''), count(*) FROM tool_calls WHERE task_id ="
            " CAST(:t AS uuid) GROUP BY 1, 2 ORDER BY 1, 2"), {"t": tid})).all()
    sent = len(stack.upstream_requests()) - before
    detail = f"ok={sum(results)} used={used} upstream={sent} states={states}"
    assert used == 4 and sent == 4 and sum(results) == 4, detail


async def test_revocation_on_one_worker_stops_calls_on_the_other(cluster, people):
    tid, tok = await issue(people["issuer"], "A", people["agent_id"], STD_GRANT)
    assert "ok" in await call(cluster["B"].url, tok, "filesystem__read_file", READ)
    r = await people["issuer"].req("A", "POST", f"/v1/tasks/{tid}/revoke", json={"reason": "mw"})
    assert r.status_code == 200, r.text
    res = await call(cluster["B"].url, tok, "filesystem__read_file", READ)
    assert res["error"]["code"] == "task_not_active"


async def test_expiry_is_enforced_by_either_worker(cluster, people):
    grant = copy.deepcopy(STD_GRANT)
    grant["ttl_seconds"] = 2
    _tid, tok = await issue(people["issuer"], "B", people["agent_id"], grant)
    await asyncio.sleep(3)
    res = await call(cluster["A"].url, tok, "filesystem__read_file", READ)
    assert res["error"]["code"] in ("task_expired", "task_not_active"), res


# ---- approvals ---------------------------------------------------------------------------------
async def test_concurrent_decisions_on_two_workers_resolve_once_and_the_approval_is_single_use(
        cluster, people):
    stack = cluster["stack"]
    approver2 = await Session(cluster).login("A", *await operator(stack, {"approver"}))
    _tid, tok = await issue(people["issuer"], "A", people["agent_id"], STD_GRANT)
    held = await call(cluster["A"].url, tok, "filesystem__write_file", WRITE)
    aid = held["error"]["approval_id"]
    body = {"decision": "approve", "note": "mw"}
    r1, r2 = await asyncio.gather(
        people["approver"].req("B", "POST", f"/v1/approvals/{aid}/decision", json=body),
        approver2.req("A", "POST", f"/v1/approvals/{aid}/decision", json=body))
    assert sorted([r1.status_code, r2.status_code]) == [200, 409], (r1.text, r2.text)
    before = await writes(stack)
    retry_a, retry_b = await asyncio.gather(
        call(cluster["A"].url, tok, "filesystem__write_file", WRITE),
        call(cluster["B"].url, tok, "filesystem__write_file", WRITE))
    oks = [r for r in (retry_a, retry_b) if "ok" in r]
    assert len(oks) == 1, (retry_a, retry_b)
    assert await writes(stack) - before == 1  # exactly one real write across both workers


async def test_idempotent_issuance_across_workers(cluster, people):
    key = uuid.uuid4().hex
    body = {"agent_id": people["agent_id"], "objective": "idem", "grant": STD_GRANT}
    rs = await asyncio.gather(*(people["issuer"].req(w, "POST", "/v1/tasks", json=body,
                                                     headers={"Idempotency-Key": key})
                                for w in "ABAB"))
    assert all(r.status_code == 201 for r in rs), [(r.status_code, r.text[:100]) for r in rs]
    assert len({r.json()["task_id"] for r in rs}) == 1
    assert sum(1 for r in rs if r.json()["token"]) == 1


# ---- policy activation, events -----------------------------------------------------------------
async def test_policy_activated_on_one_worker_is_used_by_the_other(cluster, people):
    doc = copy.deepcopy(POLICY)
    r = await people["author"].req("B", "POST", "/v1/policies",
                                   json={"key": f"mw-{uuid.uuid4().hex[:6]}", "document": doc})
    pid = r.json()["id"]
    assert (await people["publisher"].req("A", "POST", f"/v1/policies/{pid}/publish",
                                          json={})).status_code == 200
    assert (await people["publisher"].req("A", "POST", "/v1/policy-activations",
                                          json={"policy_version_id": pid})).status_code == 200
    r = await people["issuer"].req("B", "POST", "/v1/tasks",
                                   headers={"Idempotency-Key": uuid.uuid4().hex},
                                   json={"agent_id": people["agent_id"], "objective": "p",
                                         "grant": STD_GRANT})
    assert r.status_code == 201 and r.json()["policy_version_id"] == pid


async def test_event_appended_through_one_worker_streams_from_the_other(cluster, people):
    head = (await people["auditor"].req("B", "GET", "/v1/metrics/summary")).json()["ledger_head"]
    name = f"mw-stream-{uuid.uuid4().hex[:6]}"

    async def read_stream() -> bool:
        url = f"{cluster['B'].url}/v1/events/stream?after={head}"
        async with people["auditor"].http.stream("GET", url) as resp:
            assert resp.status_code == 200
            async for line in resp.aiter_lines():
                if line.startswith("data:") and name in line:
                    return True
        return False

    reader = asyncio.create_task(read_stream())
    await asyncio.sleep(0.5)
    r = await people["issuer"].req("A", "POST", "/v1/agents", json={"name": name})
    assert r.status_code == 201
    assert await asyncio.wait_for(reader, 15)


# ---- recovery and restarts ---------------------------------------------------------------------
async def test_a_stale_execution_is_recovered_once_and_never_re_executed(cluster, people):
    """A call left 'executing' by a crashed worker is marked unknown_outcome, not retried."""
    stack = cluster["stack"]
    tid, _tok = await issue(people["issuer"], "A", people["agent_id"], STD_GRANT)
    call_id = str(uuid.uuid4())
    async with stack.db.begin() as conn:
        await conn.execute(text(
            "INSERT INTO tool_calls (id, task_id, seq, tool, state, trace_id, created_at,"
            " started_at) VALUES (CAST(:c AS uuid), CAST(:t AS uuid), 1,"
            " 'filesystem__write_file', 'executing', :tr, now() - interval '1 hour',"
            " now() - interval '1 hour')"), {"c": call_id, "t": tid, "tr": uuid.uuid4().hex})
    before = await writes(stack)
    state = None
    for _ in range(60):
        async with stack.db.begin() as conn:
            state = (await conn.execute(text(
                "SELECT state, error_code FROM tool_calls WHERE id = CAST(:c AS uuid)"),
                {"c": call_id})).one()
        if state[0] != "executing":
            break
        await asyncio.sleep(0.5)
    assert tuple(state) == ("failed", "unknown_outcome"), state
    async with stack.db.begin() as conn:
        n = (await conn.execute(text(
            "SELECT count(*) FROM events WHERE type = 'system.recovered_call' AND call_id ="
            " CAST(:c AS uuid)"), {"c": call_id})).scalar_one()
    assert n == 1 and await writes(stack) == before


async def test_restarted_worker_keeps_sessions_and_csrf_and_a_new_secret_invalidates_csrf(
        cluster, people):
    s = people["issuer"]
    b = cluster["B"]
    await b.stop()
    restarted = Worker("B", cluster["env"], cluster["tmp"], port=b.port)
    restarted.log = cluster["tmp"] / "worker-B-restarted.log"
    await restarted.start()
    cluster["B"] = restarted
    assert (await s.req("B", "GET", "/v1/auth/me")).status_code == 200
    ok = await s.req("B", "POST", "/v1/agents", json={"name": f"mw-{uuid.uuid4().hex[:6]}"})
    assert ok.status_code == 201, ok.text
    other = cluster["tmp"] / "rotated.secret"
    security.write_secret_file(other)
    c = Worker("C", {**cluster["env"], "AB_SESSION_SECRET_FILE": str(other)}, cluster["tmp"])
    cluster["C"] = c
    await c.start()
    try:
        assert (await s.req("C", "GET", "/v1/auth/me")).status_code == 200  # session survives
        r = await s.req("C", "POST", "/v1/agents", json={"name": f"mw-{uuid.uuid4().hex[:6]}"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "csrf_invalid"
    finally:
        await c.stop()
