#!/usr/bin/env python3
"""Independent live verification against a running compose stack (docs/product/live-verification-plan.md).

Everything here goes through public interfaces: the operator HTTP API, an MCP client on the
published port, `docker compose exec` for observations, and the standalone verifier CLI.
It prints a Markdown report. Exit code is non-zero if any step fails. No step is skipped silently.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path

import httpx
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "--env-file", str(ROOT / ".docker-data/env"),
           "-f", str(ROOT / "infra/compose.yaml"), "--profile", "harness"]
results: list[tuple[str, bool, str]] = []


def step(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", file=sys.stderr, flush=True)


def sh(*args: str, check: bool = True) -> str:
    p = subprocess.run([*COMPOSE, *args], capture_output=True, text=True, check=False)
    if check and p.returncode:
        raise RuntimeError(f"{' '.join(args)} failed: {p.stderr[-400:]}")
    return p.stdout


class Op:
    def __init__(self, base: str, user: str, pw: str) -> None:
        self.http = httpx.AsyncClient(base_url=base, timeout=30)
        self.user, self.pw, self.csrf = user, pw, ""

    async def login(self) -> Op:
        r = await self.http.post("/v1/auth/login", json={"username": self.user,
                                                          "password": self.pw})
        r.raise_for_status()
        self.csrf = r.json()["csrf_token"]
        return self

    async def req(self, method: str, path: str, **kw: object) -> httpx.Response:
        h = {"X-CSRF-Token": self.csrf, **kw.pop("headers", {})}  # type: ignore[arg-type]
        return await self.http.request(method, path, headers=h, **kw)  # type: ignore[arg-type]

    async def ok(self, method: str, path: str, **kw: object):
        r = await self.req(method, path, **kw)
        r.raise_for_status()
        return r.json() if "json" in r.headers.get("content-type", "") else r.content


async def call(base: str, token: str, tool: str, args: dict) -> dict:
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30) as h, \
            streamable_http_client(f"{base}/mcp", http_client=h) as streams, \
            ClientSession(streams[0], streams[1]) as s:
        await s.initialize()
        res = await s.call_tool(tool, args)
    text = "".join(c.text for c in res.content if getattr(c, "type", "") == "text")
    return json.loads(text) if res.is_error else {"ok": text}


def upstream_log() -> list[dict]:
    out = sh("exec", "-T", "api", "sh", "-c", "cat /data/upstream.log 2>/dev/null || true")
    return [json.loads(x) for x in out.splitlines() if x.strip()]


async def main(base: str, creds_file: Path, report: Path | None) -> int:
    creds = dict(line.split("\t") for line in creds_file.read_text().split("\n") if line)
    ops = {k: await Op(base, f"dev-{k}", creds[f"dev-{k}"]).login()
           for k in ("admin", "author", "publisher", "issuer", "approver", "auditor")}
    step("operators can log in with generated credentials", True, "6 roles")

    policy = json.loads((ROOT / "infra/dev/policy.json").read_text())
    d = await ops["author"].ok("POST", "/v1/policies", json={"key": "live", "document": policy})
    await ops["publisher"].ok("POST", f"/v1/policies/{d['id']}/publish", json={})
    await ops["publisher"].ok("POST", "/v1/policy-activations", json={"policy_version_id": d["id"]})
    for name, mod, env in (("filesystem", "ab_upstreams.filesystem_server",
                            ["AB_FIXTURES_ROOT", "AB_UPSTREAM_LOG"]),
                           ("postgres", "ab_upstreams.postgres_server",
                            ["AB_FIXTURES_DATABASE_URL", "AB_UPSTREAM_LOG"])):
        await ops["admin"].ok("POST", "/v1/upstreams", json={
            "name": name, "command": "python", "args": ["-m", mod], "env_names": env})
    reg = await ops["admin"].ok("GET", "/v1/upstreams")
    step("upstream tools discovered with schema hashes", len(reg["tools"]) == 5
         and all(t["observed_hash"] for t in reg["tools"]), f"{len(reg['tools'])} tools")
    for t in reg["tools"]:
        await ops["admin"].ok("POST", f"/v1/upstreams/tools/{t['tool']}/pin",
                              json={"description": f"Pinned by live verification: {t['tool']}"})
    agent = await ops["issuer"].ok("POST", "/v1/agents", json={"name": f"live-{uuid.uuid4().hex[:6]}"})
    grant = {"tools": {
        "filesystem__read_file": {"path_prefixes": ["/public/"]},
        "filesystem__write_file": {"path_prefixes": ["/scratch/"], "max_bytes": 100},
        "postgres__select_rows": {"tables": {"customers": ["id", "plan", "email"]},
                                  "max_rows": 10}},
        "budget": {"max_calls": 4}, "ttl_seconds": 600}
    task = await ops["issuer"].ok("POST", "/v1/tasks", headers={"Idempotency-Key": uuid.uuid4().hex},
                                  json={"agent_id": agent["id"], "objective": "live verification",
                                        "grant": grant})
    tok = task["token"]

    # V-01
    r1 = await call(base, tok, "filesystem__read_file", {"path": "/public/README.txt"})
    r2 = await call(base, tok, "postgres__select_rows",
                    {"table": "customers", "columns": ["id", "plan"], "limit": 5})
    step("V-01 allowed calls return real upstream data",
         "SYNTHETIC TEST DATA" in r1.get("ok", "") and json.loads(r2["ok"])["row_count"] == 5)

    # V-02 (budget 4: two calls left)
    before = len(upstream_log())
    d1 = await call(base, tok, "filesystem__read_file", {"path": "/restricted/payroll.txt"})
    d2 = await call(base, tok, "filesystem__delete_file", {"path": "/public/README.txt"})
    step("V-02 denied calls never reach the upstream",
         d1["error"]["code"] == "policy_denied" and d2["error"]["code"] == "tool_not_permitted"
         and len(upstream_log()) == before, f"codes={d1['error']['code']},{d2['error']['code']}")

    # V-03 budget (calls used: 4)
    d3 = await call(base, tok, "filesystem__read_file", {"path": "/public/README.txt"})
    step("V-03 call budget is enforced", d3["error"]["code"] == "budget_exhausted")

    # V-04 approval
    t2 = await ops["issuer"].ok("POST", "/v1/tasks", headers={"Idempotency-Key": uuid.uuid4().hex},
                                json={"agent_id": agent["id"], "objective": "approval",
                                      "grant": {**grant, "budget": {"max_calls": 10}}})
    w = {"path": "/scratch/live.txt", "content": "written after approval"}
    held = await call(base, t2["token"], "filesystem__write_file", w)
    aid = held["error"]["approval_id"]
    await ops["approver"].ok("POST", f"/v1/approvals/{aid}/decision",
                             json={"decision": "approve", "note": "live verification"})
    done = await call(base, t2["token"], "filesystem__write_file", w)
    again = await call(base, t2["token"], "filesystem__write_file", w)
    writes = [x for x in upstream_log() if x["tool"] == "write_file"]
    step("V-04 approval executes exactly once", "ok" in done
         and again["error"]["code"] == "approval_required" and len(writes) == 1)
    await ops["issuer"].ok("POST", f"/v1/tasks/{t2['task_id']}/revoke", json={"reason": "done"})
    rev = await call(base, t2["token"], "filesystem__read_file", {"path": "/public/README.txt"})
    step("V-04 revoked task is denied", rev["error"]["code"] == "task_not_active")

    # V-06 network placement
    probe = ("import socket,sys\n"
             "def c(h,p):\n"
             "    try: socket.create_connection((h,p),timeout=3).close(); return 'open'\n"
             "    except OSError as e: return 'blocked'\n"
             "print(c('postgres',5432),c('api',8000))")
    out = sh("exec", "-T", "agent", "python", "-c", probe).split()
    step("V-06 agent network cannot reach PostgreSQL but can reach the gateway",
         out == ["blocked", "open"], f"postgres={out[0]} api={out[1]}")
    blob = json.dumps([r1, r2, d1, d2, d3, held, done, again]) + json.dumps(
        await ops["auditor"].ok("GET", "/v1/events", params={"limit": 500}))
    env = (ROOT / ".docker-data/env").read_text()
    secrets = [v.split("=", 1)[1] for v in env.splitlines() if "PASSWORD" in v]
    step("V-06 no configured password appears in responses or events",
         not any(s in blob for s in secrets))

    # V-13 export and verification
    bundle = ops["auditor"]
    data = await bundle.ok("POST", "/v1/evidence/exports", json={})
    work = Path(sys.argv[0]).resolve().parent / ".." / ".cache" / "live"
    work.mkdir(parents=True, exist_ok=True)
    zpath = work / "bundle.zip"
    zpath.write_bytes(data)
    pub = sh("exec", "-T", "api", "python", "-c",
             "from agent_boundary.evidence.signer import Signer;from pathlib import Path;"
             "print(Signer.from_file(Path('/data/signing.key')).public_hex)").strip()
    v = subprocess.run([sys.executable, "-m", "ab_verifier", str(zpath), "--trusted-key", pub,
                        "--json"], capture_output=True, text=True, check=False)
    rep = json.loads(v.stdout)
    step("V-13 exported evidence verifies with an independently obtained key",
         v.returncode == 0 and rep["key_trust"] == "independent",
         f"events={rep['events']} checkpoints={rep['checkpoints']}")
    tdir = work / "tampered"
    with zipfile.ZipFile(zpath) as zf:
        zf.extractall(tdir)
    lines = (tdir / "events.jsonl").read_text().splitlines()
    i = next(n for n, ln in enumerate(lines) if '"policy.decided"' in ln)
    row = json.loads(lines[i])
    row["envelope"]["payload"]["outcome"] = (
        "deny" if row["envelope"]["payload"]["outcome"] == "allow" else "allow")
    lines[i] = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    (tdir / "events.jsonl").write_text("\n".join(lines) + "\n")
    m = json.loads((tdir / "manifest.json").read_text())
    m["files"]["events.jsonl"] = hashlib.sha256((tdir / "events.jsonl").read_bytes()).hexdigest()
    (tdir / "manifest.json").write_text(json.dumps(m))
    bad = subprocess.run([sys.executable, "-m", "ab_verifier", str(tdir), "--json"],
                         capture_output=True, text=True, check=False)
    brep = json.loads(bad.stdout)
    step("V-13 a modified event is detected at its sequence number",
         bad.returncode == 1 and brep["first_failure"]["seq"] == row["envelope"]["seq"],
         f"first_failure={brep['first_failure']}")

    lines_out = ["# Live verification report", "", f"Stack: {base}", "",
                 "| Step | Result | Detail |", "|---|---|---|"]
    lines_out += [f"| {n} | {'PASS' if ok else 'FAIL'} | {d} |" for n, ok, d in results]
    text = "\n".join(lines_out) + "\n"
    print(text)
    if report:
        report.write_text(text)
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--credentials", type=Path, required=True)
    ap.add_argument("--report", type=Path)
    a = ap.parse_args()
    sys.exit(asyncio.run(main(a.base, a.credentials, a.report)))
