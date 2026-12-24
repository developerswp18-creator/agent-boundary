"""End-to-end harness: real PostgreSQL, real app on a real socket, real MCP client, real
upstream subprocesses. Everything is labeled test infrastructure; all decisions and results
inside it are computed by the production code."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sys
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import httpx2
import uvicorn
from ab_upstreams.fixtures import apply_database_fixtures, build_file_tree
from agent_boundary.api.app import create_app
from agent_boundary.config import Settings
from agent_boundary.evidence.checkpoint import generate_key_file
from agent_boundary.evidence.signer import Signer
from agent_boundary.persistence.db import Database
from agent_boundary.services import operators
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import text

UP_PASSWORD = "ci-only-upstream-password"
CANARY = "ab-canary-do-not-leak-91c2"

POLICY: dict[str, Any] = {
    "schema": 1,
    "name": "e2e-fixtures-policy",
    "catalog": {
        "tables": {
            "customers": {"columns": {"id": [], "display_name": [], "email": ["pii"],
                                       "plan": [], "is_test_record": []}},
            "notes": {"columns": {"id": [], "body": [], "created_at": []}},
        },
        "paths": [{"prefix": "/restricted", "labels": ["restricted"]}],
        "redact_labels": ["pii"],
    },
    "limits": {"max_rows": 100, "max_write_bytes": 4096},
    "rules": [
        {"id": "R1", "effect": "allow", "description": "read public and scratch files",
         "tools": ["filesystem__read_file", "filesystem__list_directory"],
         "when": {"all": [{"path_under": {"arg": "path", "prefixes": ["/public", "/scratch"]}}]}},
        {"id": "R2", "effect": "allow", "description": "select from customers",
         "tools": ["postgres__select_rows"],
         "when": {"all": [{"table_in": {"tables": ["customers"]}}]}},
        {"id": "R3", "effect": "require_approval", "description": "writes need a human",
         "tools": ["filesystem__write_file", "postgres__insert_row"], "when": {"all": []}},
        {"id": "R4", "effect": "deny", "description": "never touch restricted data",
         "tools": ["*"], "when": {"any": [{"label_in": {"labels": ["restricted"]}}]}},
        {"id": "R6", "effect": "allow", "description": "security analyst reads evidence",
         "tools": ["evidence__task_overview", "evidence__list_events", "evidence__list_calls",
                   "evidence__get_call", "evidence__policy_rules",
                   "evidence__checkpoint_coverage"], "when": {"all": []}},
    ],
}

TOOL_DESCRIPTIONS = {
    "filesystem__read_file": "Read a text file from the fixtures tree.",
    "filesystem__list_directory": "List a directory in the fixtures tree.",
    "filesystem__write_file": "Write a text file in the fixtures tree (needs approval).",
    "postgres__select_rows": "Select rows from allow-listed fixtures tables.",
    "postgres__insert_row": "Insert a note row (needs approval).",
}

STD_GRANT: dict[str, Any] = {
    "tools": {
        "filesystem__read_file": {"path_prefixes": ["/public/"]},
        "filesystem__list_directory": {"path_prefixes": ["/public/"]},
        "filesystem__write_file": {"path_prefixes": ["/scratch/"], "max_bytes": 100},
        "postgres__select_rows": {"tables": {"customers": ["id", "display_name", "plan",
                                                            "email"]}, "max_rows": 10},
        "postgres__insert_row": {"tables": {"notes": ["body"]}},
    },
    "budget": {"max_calls": 50},
    "ttl_seconds": 600,
}


class OperatorClient:
    def __init__(self, base: str, username: str, password: str) -> None:
        self.username, self.password = username, password
        self.http = httpx.AsyncClient(base_url=base, timeout=30)
        self.csrf = ""

    async def login(self) -> OperatorClient:
        r = await self.http.post("/v1/auth/login", json={"username": self.username,
                                                          "password": self.password})
        r.raise_for_status()
        self.csrf = r.json()["csrf_token"]
        return self

    async def req(self, method: str, path: str, **kw: Any) -> httpx.Response:
        headers = {"X-CSRF-Token": self.csrf, **kw.pop("headers", {})}
        return await self.http.request(method, path, headers=headers, **kw)

    async def ok(self, method: str, path: str, **kw: Any) -> Any:
        r = await self.req(method, path, **kw)
        assert r.status_code < 300, f"{method} {path} -> {r.status_code} {r.text}"
        return r.json() if r.headers.get("content-type", "").startswith("application/json") \
            else r.content


class Stack:
    def __init__(self) -> None:
        self.base = ""
        self.ops: dict[str, OperatorClient] = {}
        self.settings: Settings
        self.db: Database
        self.root: Any
        self.upstream_log: Path
        self.key_path: Path
        self.signer_pub = ""
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task[None] | None = None
        self._env_backup: dict[str, str | None] = {}

    @property
    def state(self) -> Any:
        return self.root.api.state

    def upstream_requests(self) -> list[dict[str, Any]]:
        if not self.upstream_log.exists():
            return []
        return [json.loads(line) for line in self.upstream_log.read_text().splitlines()]

    async def scalar(self, sql: str, **params: Any) -> Any:
        async with self.db.begin() as conn:
            return (await conn.execute(text(sql), params)).scalar_one()

    async def start(self, tmp: Path, db_url: str) -> None:
        self.upstream_log = tmp / "upstream.log"
        root = tmp / "fixtures"
        build_file_tree(root)
        self.key_path = tmp / "signing.key"
        generate_key_file(self.key_path)
        self.signer_pub = Signer.from_file(self.key_path).public_hex
        u = urlparse(db_url.replace("+asyncpg", ""))
        admin = (f"host={u.hostname} port={u.port} dbname={u.path.lstrip('/')} "
                 f"user={u.username} password={u.password}")
        apply_database_fixtures(admin, UP_PASSWORD)
        up_conn = (f"host={u.hostname} port={u.port} dbname={u.path.lstrip('/')} "
                   f"user=ab_upstream password={UP_PASSWORD}")
        for k, v in {"AB_FIXTURES_ROOT": str(root), "AB_FIXTURES_DATABASE_URL": up_conn,
                     "AB_UPSTREAM_LOG": str(self.upstream_log), "AB_CANARY": CANARY}.items():
            self._env_backup[k] = os.environ.get(k)
            os.environ[k] = v
        self.settings = Settings(
            database_url=db_url, signing_key_file=self.key_path, secure_cookies=False,
            allowed_hosts=["127.0.0.1:*", "localhost:*"],
            allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
            upstream_timeout_s=5.0, heartbeat_s=0.5, sweep_interval_s=0.5, approval_ttl_s=600,
            checkpoint_every=50, checkpoint_idle_s=1.0, signer_stale_after_s=30.0, metrics_token="ci-metrics-token",
            # every test request comes from 127.0.0.1; address limits are tested explicitly
            login_address_max_attempts=100000)
        self.db = Database(db_url)
        self.root = create_app(self.settings)
        cfg = uvicorn.Config(self.root, host="127.0.0.1", port=0, log_level="warning",
                             lifespan="on")
        self._server = uvicorn.Server(cfg)
        self._server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        self._task = asyncio.create_task(self._server.serve())
        for _ in range(200):
            if self._server.started:
                break
            await asyncio.sleep(0.05)
        assert self._server.started, "server did not start"
        port = self._server.servers[0].sockets[0].getsockname()[1]
        self.base = f"http://127.0.0.1:{port}"
        await self._bootstrap()

    async def _bootstrap(self) -> None:
        sfx = uuid.uuid4().hex[:6]
        specs = {"admin": {"admin"}, "author": {"policy_author"},
                 "publisher": {"policy_publisher"}, "issuer": {"task_issuer"},
                 "issuer2": {"task_issuer"}, "approver": {"approver"},
                 "approver2": {"approver"}, "auditor": {"auditor"}}
        for name, roles in specs.items():
            pw = uuid.uuid4().hex + "Aa1!"
            await operators.create_operator(self.db, f"{name}-{sfx}", pw, roles, actor="test-setup")
            self.ops[name] = await OperatorClient(self.base, f"{name}-{sfx}", pw).login()
        await self.publish_policy(POLICY)
        for name, mod, env in (
            ("filesystem", "ab_upstreams.filesystem_server",
             ["AB_FIXTURES_ROOT", "AB_UPSTREAM_LOG"]),
            ("postgres", "ab_upstreams.postgres_server",
             ["AB_FIXTURES_DATABASE_URL", "AB_UPSTREAM_LOG"]),
        ):
            await self.ops["admin"].ok("POST", "/v1/upstreams", json={
                "name": name, "command": sys.executable, "args": ["-m", mod], "env_names": env})
        await self.pin_all()
        self.agent_id = (await self.ops["issuer"].ok(
            "POST", "/v1/agents", json={"name": f"test-agent-{sfx}"}))["id"]

    async def pin_all(self, acknowledge: bool = False) -> None:
        """Review (read the observed hash) and pin every known tool."""
        reg = await self.ops["admin"].ok("GET", "/v1/upstreams")
        seen = {t["tool"]: t for t in reg["tools"]}
        for tool, desc in TOOL_DESCRIPTIONS.items():
            r = await self.ops["admin"].req("POST", f"/v1/upstreams/tools/{tool}/pin", json={
                "description": desc, "schema_hash": seen[tool]["observed_hash"],
                "acknowledge_change": acknowledge})
            assert r.status_code == 200, r.text

    async def publish_policy(self, doc: dict[str, Any], key: str = "e2e") -> str:
        d = await self.ops["author"].ok("POST", "/v1/policies", json={"key": key, "document": doc})
        assert not d["issues"], d
        pub = self.ops["publisher"]
        await pub.ok("POST", f"/v1/policies/{d['id']}/publish", json={})
        await pub.ok("POST", "/v1/policy-activations", json={"policy_version_id": d["id"]})
        return str(d["id"])

    async def new_task(self, grant: dict[str, Any] | None = None, *, issuer: str = "issuer",
                       objective: str = "e2e test task", key: str | None = None
                       ) -> tuple[str, str]:
        body = {"agent_id": self.agent_id, "objective": objective,
                "grant": grant or STD_GRANT}
        data = await self.ops[issuer].ok(
            "POST", "/v1/tasks", json=body,
            headers={"Idempotency-Key": key or uuid.uuid4().hex})
        return data["task_id"], data["token"]

    @contextlib.asynccontextmanager
    async def mcp(self, token: str) -> AsyncIterator[ClientSession]:
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"},
                                      timeout=30) as http, \
                streamable_http_client(f"{self.base}/mcp", http_client=http) as streams, \
                ClientSession(streams[0], streams[1]) as session:
            await session.initialize()
            yield session

    async def call(self, token: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """Call a tool through the real gateway. Returns {'error': {...}} or {'ok': text}."""
        async with self.mcp(token) as s:
            res = await s.call_tool(tool, args)
        body = "".join(c.text for c in res.content if getattr(c, "type", "") == "text")
        if res.is_error:
            return json.loads(body)
        return {"ok": body}

    async def stop(self) -> None:
        for op in self.ops.values():
            await op.http.aclose()
        if self._server:
            self._server.should_exit = True
        if self._task:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._task, 20)
        await self.db.dispose()
        for k, v in self._env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
