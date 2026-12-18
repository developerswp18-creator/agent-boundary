#!/usr/bin/env python3
"""Independent live verification against a running compose stack.

Properties (docs/product/live-verification-plan.md):

* A preflight proves the stack under test is the stack being observed, and that every
  observation prerequisite works, BEFORE any application state is changed.
* Setup is idempotent: an already-correct policy, upstream or pin is left alone (SKIPPED).
  Anything that would replace a developer's data is BLOCKED unless explicitly allowed.
* Each run uses its own task, scratch file and run id, and revokes the tasks it created.
* Every step ends as PASS, FAIL, SKIPPED or BLOCKED. Reports are generated from what ran,
  as Markdown and JSON, and are scrubbed of credentials before they are written.

Exit codes: 0 all steps passed, 1 at least one FAIL, 3 BLOCKED (nothing wrongly passed).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
import time
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

import httpx
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_SERVICES = ("api", "postgres")
POLICY_FILE = ROOT / "infra/dev/policy.json"
TOOLS = ("filesystem", "postgres")


class Status(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    SKIPPED = "SKIPPED"
    BLOCKED = "BLOCKED"


@dataclass
class Step:
    name: str
    status: Status
    detail: str = ""


@dataclass
class Report:
    base: str
    run_id: str
    steps: list[Step] = field(default_factory=list)
    secrets: list[str] = field(default_factory=list)
    started: float = field(default_factory=time.time)

    def add(self, name: str, status: Status, detail: str = "") -> Step:
        step = Step(name, status, self.scrub(detail))
        self.steps.append(step)
        print(f"{status.value:8} {name} {step.detail}", file=sys.stderr, flush=True)
        return step

    def scrub(self, text: str) -> str:
        for s in self.secrets:
            if s and len(s) >= 6:
                text = text.replace(s, "[REDACTED]")
        try:
            from agent_boundary.observability.redaction import redact

            return redact(text)
        except ImportError:  # the pattern pass is a second layer, not the only one
            return text

    def count(self, status: Status) -> int:
        return sum(1 for s in self.steps if s.status is status)

    @property
    def exit_code(self) -> int:
        if self.count(Status.FAIL):
            return 1
        if self.count(Status.BLOCKED):
            return 3
        return 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id, "base": self.base,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.started)),
            "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "summary": {s.value: self.count(s) for s in Status},
            "exit_code": self.exit_code,
            "steps": [{"name": s.name, "status": s.status.value, "detail": s.detail}
                      for s in self.steps],
        }

    def markdown(self) -> str:
        d = self.as_dict()
        rows = [f"| {s.name} | {s.status.value} | {s.detail} |" for s in self.steps]
        summary = ", ".join(f"{k} {v}" for k, v in d["summary"].items())
        return "\n".join([
            "# Live verification report", "", f"Run `{self.run_id}` against {self.base}",
            f"Started {d['started_at']}, finished {d['finished_at']}. Result: {summary}.", "",
            "| Step | Status | Detail |", "|---|---|---|", *rows, ""])

    def write(self, md: Path | None, js: Path | None) -> None:
        md_text, js_text = self.markdown(), json.dumps(self.as_dict(), indent=2)
        leaked = [s for s in self.secrets if s and len(s) >= 6 and (s in md_text or s in js_text)]
        if leaked:
            raise RuntimeError("refusing to write a report that contains a credential")
        if md:
            md.write_text(md_text)
        if js:
            js.write_text(js_text + "\n")


Runner = Callable[[list[str]], tuple[int, str]]


def compose_cmd(env_file: Path) -> list[str]:
    return ["docker", "compose", "--env-file", str(env_file),
            "-f", str(ROOT / "infra/compose.yaml"), "--profile", "harness"]


def real_runner(args: list[str]) -> tuple[int, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, check=False, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    return p.returncode, p.stdout if p.returncode == 0 else p.stdout + p.stderr


def parse_ps(out: str) -> dict[str, dict[str, str]]:
    """`docker compose ps --format json` emits one JSON object per line (or a JSON array)."""
    text = out.strip()
    if not text:
        return {}
    rows = json.loads(text) if text.startswith("[") else [json.loads(x) for x in text.splitlines()]
    return {r.get("Service", ""): r for r in rows}


def preflight_docker(run: Runner, compose: list[str], base: str, creds: Path, report: Report
                     ) -> bool:
    """Read-only checks. Returns False (and records BLOCKED) if the stack cannot be trusted."""
    ok = True

    def blocked(name: str, why: str) -> None:
        nonlocal ok
        ok = False
        report.add(name, Status.BLOCKED, why)

    rc, out = run(["docker", "compose", "version"])
    if rc != 0:
        blocked("preflight: docker compose is available", out.strip()[:200] or "not found")
        return False
    report.add("preflight: docker compose is available", Status.PASS)
    rc, out = run([*compose, "ps", "--format", "json"])
    if rc != 0:
        blocked("preflight: compose project is reachable", out.strip()[:200])
        return False
    try:
        services = parse_ps(out)
    except (ValueError, AttributeError):
        blocked("preflight: compose project is reachable", "unparseable `compose ps` output")
        return False
    missing = [s for s in EXPECTED_SERVICES if services.get(s, {}).get("State") != "running"]
    if missing:
        blocked("preflight: required services are running",
                f"not running: {', '.join(missing)}. Is this the Docker engine that started "
                "the stack (WSL and Windows engines differ)?")
        return False
    report.add("preflight: required services are running", Status.PASS,
                ", ".join(sorted(services)))
    rc, out = run([*compose, "port", "api", "8000"])
    published = out.strip().splitlines()[-1] if out.strip() else ""
    host_port = base.split("://", 1)[-1].rstrip("/")
    published_norm = published.replace("0.0.0.0", "127.0.0.1")
    if rc != 0 or published_norm != host_port.replace("localhost", "127.0.0.1"):
        blocked("preflight: base URL is the observed stack", f"compose publishes "
                f"{published or 'nothing'} but --base is {host_port}")
        return False
    report.add("preflight: base URL is the observed stack", Status.PASS, published)
    rc, out = run([*compose, "exec", "-T", "api", "python", "-c", "print('observe-ok')"])
    if rc != 0 or "observe-ok" not in out:
        blocked("preflight: can observe inside the api container", out.strip()[:200])
        return False
    report.add("preflight: can observe inside the api container", Status.PASS)
    try:
        wanted = {ln.split("\t")[0] for ln in creds.read_text().splitlines() if ln.strip()}
    except OSError as exc:
        blocked("preflight: credentials file is readable", str(exc))
        return False
    rc, out = run([*compose, "exec", "-T", "postgres", "psql", "-U", "ab_owner", "-d", "ab",
                   "-Atc", "select username from operators"])
    if rc != 0:
        blocked("preflight: can read the stack's database", out.strip()[:200])
        return False
    absent = sorted(wanted - set(out.split()))
    if absent:
        blocked("preflight: credentials belong to the observed stack",
                f"operators not found in this database: {', '.join(absent)}")
        return False
    report.add("preflight: credentials belong to the observed stack", Status.PASS,
               f"{len(wanted)} operators")
    return ok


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

    async def req(self, method: str, path: str, **kw: Any) -> httpx.Response:
        h = {"X-CSRF-Token": self.csrf, **kw.pop("headers", {})}
        return await self.http.request(method, path, headers=h, **kw)

    async def ok(self, method: str, path: str, **kw: Any) -> Any:
        r = await self.req(method, path, **kw)
        r.raise_for_status()
        return r.json() if "json" in r.headers.get("content-type", "") else r.content


async def call(base: str, token: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30) as h, \
            streamable_http_client(f"{base}/mcp", http_client=h) as streams, \
            ClientSession(streams[0], streams[1]) as s:
        await s.initialize()
        res = await s.call_tool(tool, args)
    text = "".join(c.text for c in res.content if getattr(c, "type", "") == "text")
    return json.loads(text) if res.is_error else {"ok": text}


class Observer:
    def __init__(self, run: Runner, compose: list[str]) -> None:
        self.run, self.compose = run, compose

    def sh(self, *args: str) -> str:
        rc, out = self.run([*self.compose, *args])
        if rc:
            raise RuntimeError(f"{' '.join(args)} failed: {out[-300:]}")
        return out

    def upstream_log(self) -> list[dict[str, Any]]:
        out = self.sh("exec", "-T", "api", "sh", "-c", "cat /data/upstream.log 2>/dev/null || true")
        return [json.loads(x) for x in out.splitlines() if x.strip()]

    def ledger_id(self) -> str:
        return self.sh("exec", "-T", "postgres", "psql", "-U", "ab_owner", "-d", "ab", "-Atc",
                       "select ledger_id from ledger_state").strip()


async def ensure_setup(ops: dict[str, Op], report: Report, replace_policy: bool) -> bool:
    """Idempotent setup. Returns False if something needs a human decision."""
    policy = json.loads(POLICY_FILE.read_text())
    versions = await ops["author"].ok("GET", "/v1/policies")
    active = next((v for v in versions if v["status"] == "active"), None)
    if active is None or replace_policy:
        d = await ops["author"].ok("POST", "/v1/policies", json={"key": "live-verification",
                                                                  "document": policy})
        await ops["publisher"].ok("POST", f"/v1/policies/{d['id']}/publish", json={})
        await ops["publisher"].ok("POST", "/v1/policy-activations",
                                  json={"policy_version_id": d["id"]})
        report.add("setup: verification policy active", Status.PASS,
                   "published and activated a new version")
    else:
        doc = (await ops["author"].ok("GET", f"/v1/policies/{active['id']}"))["document"]
        if doc == policy:
            report.add("setup: verification policy active", Status.SKIPPED,
                       "the active policy already equals infra/dev/policy.json")
        else:
            report.add("setup: verification policy active", Status.BLOCKED,
                       "a different policy is active; not replacing it. Re-run with "
                       "--replace-policy to publish the verification policy")
            return False
    listing = await ops["admin"].ok("GET", "/v1/upstreams")
    for name, mod, env in (("filesystem", "ab_upstreams.filesystem_server",
                            ["AB_FIXTURES_ROOT", "AB_UPSTREAM_LOG"]),
                           ("postgres", "ab_upstreams.postgres_server",
                            ["AB_FIXTURES_DATABASE_URL", "AB_UPSTREAM_LOG"])):
        if name in listing["health"]:
            report.add(f"setup: upstream {name} registered", Status.SKIPPED, "already registered")
            continue
        r = await ops["admin"].req("POST", "/v1/upstreams", json={
            "name": name, "command": "python", "args": ["-m", mod], "env_names": env})
        if r.status_code >= 300:
            report.add(f"setup: upstream {name} registered", Status.BLOCKED, r.text[:200])
            return False
        report.add(f"setup: upstream {name} registered", Status.PASS)
    listing = await ops["admin"].ok("GET", "/v1/upstreams")
    clean = True
    for t in listing["tools"]:
        if t["status"] == "active" and not t["drifted"]:
            continue
        if t["status"] == "quarantined" or t["drifted"]:
            report.add(f"setup: tool {t['tool']} pinned", Status.BLOCKED,
                       "schema changed since it was pinned; an authorized human must review and "
                       "re-pin it. This script never re-pins a changed schema")
            clean = False
            continue
        r = await ops["admin"].req("POST", f"/v1/upstreams/tools/{t['tool']}/pin", json={
            "description": f"Pinned by live verification: {t['tool']}",
            "schema_hash": t["observed_hash"]})
        if r.status_code >= 300:
            report.add(f"setup: tool {t['tool']} pinned", Status.BLOCKED, r.text[:200])
            clean = False
    if clean:
        n = len(listing["tools"])
        report.add("setup: all tools pinned and unchanged", Status.PASS, f"{n} tools")
    return clean


async def run_checks(base: str, ops: dict[str, Op], obs: Observer, report: Report,
                     env_file: Path, work: Path) -> None:
    rid = report.run_id
    created: list[str] = []
    try:
        try:
            agent = await ops["issuer"].ok("POST", "/v1/agents", json={"name": "live-verification"})
        except httpx.HTTPStatusError:
            agent = next(a for a in await ops["issuer"].ok("GET", "/v1/agents")
                         if a["name"] == "live-verification")
        grant = {"tools": {
            "filesystem__read_file": {"path_prefixes": ["/public/"]},
            "filesystem__write_file": {"path_prefixes": ["/scratch/"], "max_bytes": 100},
            "postgres__select_rows": {"tables": {"customers": ["id", "plan", "email"]},
                                      "max_rows": 10}},
            "budget": {"max_calls": 4}, "ttl_seconds": 600}

        async def new_task(objective: str, budget: int) -> dict[str, Any]:
            t = await ops["issuer"].ok("POST", "/v1/tasks",
                                       headers={"Idempotency-Key": uuid.uuid4().hex},
                                       json={"agent_id": agent["id"],
                                             "objective": f"{objective} ({rid})",
                                             "grant": {**grant, "budget": {"max_calls": budget}}})
            created.append(t["task_id"])
            report.secrets.append(t["token"])
            return t  # type: ignore[no-any-return]

        task = await new_task("live verification", 4)
        tok = task["token"]
        r1 = await call(base, tok, "filesystem__read_file", {"path": "/public/README.txt"})
        r2 = await call(base, tok, "postgres__select_rows",
                        {"table": "customers", "columns": ["id", "plan"], "limit": 5})
        ok1 = "SYNTHETIC TEST DATA" in r1.get("ok", "") and json.loads(r2.get("ok", "{}")
                                                                      ).get("row_count") == 5
        report.add("V-01 allowed calls return real upstream data (synthetic fixtures)",
                   Status.PASS if ok1 else Status.FAIL)

        before = len(obs.upstream_log())
        d1 = await call(base, tok, "filesystem__read_file", {"path": "/restricted/payroll.txt"})
        d2 = await call(base, tok, "filesystem__delete_file", {"path": "/public/README.txt"})
        codes = (d1.get("error", {}).get("code"), d2.get("error", {}).get("code"))
        report.add("V-02 denied calls never reach the upstream",
                   Status.PASS if codes == ("policy_denied", "tool_not_permitted")
                   and len(obs.upstream_log()) == before else Status.FAIL, f"codes={codes}")

        d3 = await call(base, tok, "filesystem__read_file", {"path": "/public/README.txt"})
        report.add("V-03 call budget is enforced",
                   Status.PASS if d3.get("error", {}).get("code") == "budget_exhausted"
                   else Status.FAIL)

        t2 = await new_task("approval", 10)
        w = {"path": f"/scratch/live-{rid}.txt", "content": "written after approval"}
        w0 = len([x for x in obs.upstream_log() if x["tool"] == "write_file"])
        held = await call(base, t2["token"], "filesystem__write_file", w)
        aid = held.get("error", {}).get("approval_id")
        if aid is None:
            report.add("V-04 approval executes exactly once", Status.FAIL, "no approval requested")
        else:
            await ops["approver"].ok("POST", f"/v1/approvals/{aid}/decision",
                                     json={"decision": "approve", "note": "live verification"})
            done = await call(base, t2["token"], "filesystem__write_file", w)
            again = await call(base, t2["token"], "filesystem__write_file", w)
            w1 = len([x for x in obs.upstream_log() if x["tool"] == "write_file"])
            report.add("V-04 approval executes exactly once",
                       Status.PASS if "ok" in done and w1 - w0 == 1
                       and again.get("error", {}).get("code") == "approval_required"
                       else Status.FAIL, f"upstream writes this run: {w1 - w0}")
        await ops["issuer"].ok("POST", f"/v1/tasks/{t2['task_id']}/revoke",
                               json={"reason": f"verification {rid} complete"})
        rev = await call(base, t2["token"], "filesystem__read_file", {"path": "/public/README.txt"})
        report.add("V-04 revoked task is denied",
                   Status.PASS if rev.get("error", {}).get("code") == "task_not_active"
                   else Status.FAIL)

        probe = ("import socket\n"
                 "def c(h,p):\n"
                 "    try: socket.create_connection((h,p),timeout=3).close(); return 'open'\n"
                 "    except OSError: return 'blocked'\n"
                 "print(c('postgres',5432),c('api',8000))")
        rc, out = obs.run([*obs.compose, "exec", "-T", "agent", "python", "-c", probe])
        if rc != 0:
            report.add("V-06 agent network cannot reach PostgreSQL but can reach the gateway",
                       Status.BLOCKED, "the agent harness container is not running")
        else:
            res = out.split()
            report.add("V-06 agent network cannot reach PostgreSQL but can reach the gateway",
                       Status.PASS if res == ["blocked", "open"] else Status.FAIL,
                       f"postgres={res[0] if res else '?'} api={res[1] if len(res) > 1 else '?'}")
        env_secrets = [v.split("=", 1)[1] for v in env_file.read_text().splitlines()
                       if "PASSWORD" in v and "=" in v]
        blob = json.dumps([r1, r2, d1, d2, d3, held]) + json.dumps(
            await ops["auditor"].ok("GET", "/v1/events", params={"limit": 500}))
        report.add("V-06 no configured password appears in responses or events",
                   Status.PASS if not any(s in blob for s in env_secrets) else Status.FAIL,
                   f"checked {len(env_secrets)} configured passwords")
        report.secrets.extend(env_secrets)

        data = await ops["auditor"].ok("POST", "/v1/evidence/exports", json={})
        work.mkdir(parents=True, exist_ok=True)
        zpath = work / f"bundle-{rid}.zip"
        zpath.write_bytes(data)
        pub = obs.sh("exec", "-T", "api", "python", "-c",
                     "from agent_boundary.evidence.signer import Signer;from pathlib import Path;"
                     "print(Signer.from_file(Path('/data/signing.key')).public_hex)").strip()
        v = subprocess.run([sys.executable, "-m", "ab_verifier", str(zpath), "--trusted-key", pub,
                            "--json"], capture_output=True, text=True, check=False)
        rep = json.loads(v.stdout)
        report.add("V-13 exported evidence verifies with an independently obtained key",
                   Status.PASS if v.returncode == 0 and rep["key_trust"] == "independent"
                   else Status.FAIL, f"events={rep['events']} checkpoints={rep['checkpoints']}")
        tdir = work / f"tampered-{rid}"
        with zipfile.ZipFile(zpath) as zf:
            zf.extractall(tdir)
        lines = (tdir / "events.jsonl").read_text().splitlines()
        i = next(n for n, ln in enumerate(lines) if '"policy.decided"' in ln)
        row = json.loads(lines[i])
        p = row["envelope"]["payload"]
        p["outcome"] = "deny" if p["outcome"] == "allow" else "allow"
        lines[i] = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        (tdir / "events.jsonl").write_text("\n".join(lines) + "\n")
        m = json.loads((tdir / "manifest.json").read_text())
        m["files"]["events.jsonl"] = hashlib.sha256((tdir / "events.jsonl").read_bytes()).hexdigest()
        (tdir / "manifest.json").write_text(json.dumps(m))
        bad = subprocess.run([sys.executable, "-m", "ab_verifier", str(tdir), "--json"],
                             capture_output=True, text=True, check=False)
        brep = json.loads(bad.stdout)
        seq = (brep.get("first_failure") or {}).get("seq")
        report.add("V-13 a modified event is detected at its sequence number",
                   Status.PASS if bad.returncode == 1 and seq == row["envelope"]["seq"]
                   else Status.FAIL, f"first_failure={brep.get('first_failure')}")
    finally:
        for tid in created:  # clean up only what this run created
            await ops["issuer"].req("POST", f"/v1/tasks/{tid}/revoke",
                                    json={"reason": f"verification {rid} cleanup"})


async def main(args: argparse.Namespace, run: Runner = real_runner) -> int:
    rid = uuid.uuid4().hex[:8]
    report = Report(args.base, rid)
    env_file = args.env_file
    work = ROOT / ".cache" / "live"
    compose = compose_cmd(env_file)
    creds_text = args.credentials.read_text() if args.credentials.exists() else ""
    creds = dict(ln.split("\t") for ln in creds_text.split("\n") if "\t" in ln)
    report.secrets.extend(creds.values())
    try:
        if not env_file.exists():
            report.add("preflight: stack environment file exists", Status.BLOCKED,
                       f"{env_file} not found; run infra/dev-up.sh first")
        elif preflight_docker(run, compose, args.base, args.credentials, report):
            obs = Observer(run, compose)
            ops = {k: await Op(args.base, f"dev-{k}", creds[f"dev-{k}"]).login()
                   for k in ("admin", "author", "publisher", "issuer", "approver", "auditor")}
            api_ledger = (await ops["auditor"].ok("GET", "/v1/evidence/status"))["ledger_id"]
            if api_ledger != obs.ledger_id():
                report.add("preflight: API and observed database are the same ledger",
                           Status.BLOCKED, "the HTTP endpoint is a different stack than the one "
                           "Docker observes")
            else:
                report.add("preflight: API and observed database are the same ledger",
                           Status.PASS)
                if await ensure_setup(ops, report, args.replace_policy):
                    await run_checks(args.base, ops, obs, report, env_file, work)
                else:
                    report.add("verification checks", Status.BLOCKED,
                               "setup needs a human decision (see above); nothing else changed")
            for o in ops.values():
                await o.http.aclose()
    except httpx.HTTPError as exc:
        report.add("run aborted", Status.BLOCKED, f"HTTP error before checks completed: {exc}")
    report.write(args.report, args.json_report)
    print(report.markdown())
    return report.exit_code


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--credentials", type=Path, required=True)
    ap.add_argument("--env-file", type=Path, default=ROOT / ".docker-data/env")
    ap.add_argument("--report", type=Path, help="Markdown report path")
    ap.add_argument("--json-report", type=Path, help="machine-readable report path")
    ap.add_argument("--replace-policy", action="store_true",
                    help="publish and activate the verification policy even if another is active")
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args())))
