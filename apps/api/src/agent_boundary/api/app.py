"""Application factory: operator REST API plus the agent-facing MCP endpoint."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from collections.abc import AsyncIterator
from typing import Any

from fastapi import FastAPI, Request
from sqlalchemy import text
from starlette.types import ASGIApp, Receive, Scope, Send

from agent_boundary.agent.runner import AgentService
from agent_boundary.api.routers import ROUTERS
from agent_boundary.api.routes import router
from agent_boundary.api.stream import EventHub
from agent_boundary.config import Settings
from agent_boundary.evidence import service as evidence
from agent_boundary.evidence.signer import Signer
from agent_boundary.gateway import registry
from agent_boundary.gateway.mcp_app import build_mcp_asgi
from agent_boundary.gateway.pipeline import Gateway
from agent_boundary.gateway.upstreams import UpstreamConnection, UpstreamPool
from agent_boundary.observability import tracing
from agent_boundary.persistence.db import Database
from agent_boundary.services import security

log = logging.getLogger(__name__)


class Root:
    """Route /mcp to the authenticated MCP app and everything else to the REST API."""

    def __init__(self, api: FastAPI, mcp: ASGIApp) -> None:
        self.api, self.mcp = api, mcp

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and (scope["path"] == "/mcp"
                                        or scope["path"].startswith("/mcp/")):
            await self.mcp(scope, receive, send)
        else:
            await self.api(scope, receive, send)


def create_app(settings: Settings | None = None) -> ASGIApp:
    settings = settings or Settings()  # type: ignore[call-arg]
    db = Database(settings.database_url)
    signer = Signer.from_file(settings.signing_key_file)
    pool = UpstreamPool()
    gateway = Gateway(db, settings, pool)
    mcp_asgi, mcp_inner = build_mcp_asgi(gateway, db, settings)
    hub = EventHub(db)
    agents = AgentService(db, settings)
    stop = asyncio.Event()

    async def start_upstream(name: str, command: str, args: list[str], env_names: list[str]
                             ) -> None:
        async def on_tools(conn: UpstreamConnection, tools: list[Any]) -> None:
            await registry.sync_tools(db, conn.name, tools)

        if name in pool.conns:
            await pool.conns[name].stop()
        conn = UpstreamConnection(name, command, args, env_names, on_tools=on_tools,
                                  heartbeat_s=settings.heartbeat_s)
        pool.add(conn)
        await conn.start()

    async def sweeper() -> None:
        from agent_boundary.services import tasks as task_svc

        while not stop.is_set():
            try:
                from agent_boundary.services import throttle

                async with db.begin() as conn:
                    await throttle.cleanup(conn, settings.login_window_s)
                for tid in await task_svc.sweep_expired(db):
                    gateway.cancel_task_calls(tid)
                await gateway.recover()
            except Exception:
                log.exception("sweep failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), settings.sweep_interval_s)

    async def alert_loop() -> None:
        from agent_boundary.services import alerts

        n = 0
        while not stop.is_set():
            try:
                await alerts.run_rules(db, settings, pool.health())
                n += 1
                if n % 6 == 0:
                    await alerts.chain_self_check(db)
            except Exception:
                log.exception("alert rules failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), 5.0)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        from agent_boundary.observability import redaction

        redaction.install()
        traced = settings.otel_exporter != "none" and tracing.configure(
            settings.otel_exporter, endpoint=settings.otel_endpoint,
            sample_ratio=settings.otel_sample_ratio, service_name=settings.otel_service_name,
            max_queue=settings.otel_max_queue, export_timeout_s=settings.otel_export_timeout_s)
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
            redaction.install(logging.getLogger(name))
        async with db.begin() as conn:
            await signer.register(conn)
            rows = (await conn.execute(text("SELECT name, command, args, env_names FROM"
                                            " upstreams"))).all()
        await gateway.recover()
        hub.start()
        bg = [asyncio.create_task(evidence.checkpoint_loop(
                  db, signer, settings.checkpoint_every, settings.checkpoint_idle_s, stop)),
              asyncio.create_task(sweeper()), asyncio.create_task(alert_loop()),
              asyncio.create_task(agents.loop(stop))]
        async with mcp_inner.router.lifespan_context(mcp_inner):
            for name, command, args, env_names in rows:
                await start_upstream(name, command, list(args), list(env_names))
            try:
                yield
            finally:
                stop.set()
                for t in bg:
                    t.cancel()
                await asyncio.gather(*bg, return_exceptions=True)
                await pool.stop()
                await hub.stop()
                await db.dispose()
                if traced:
                    tracing.shutdown()

    api = FastAPI(title="Agent Boundary", version="0.1.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    api.state.db = db
    api.state.settings = settings
    api.state.signer = signer
    api.state.pool = pool
    api.state.gateway = gateway
    api.state.hub = hub
    api.state.agents = agents
    if settings.session_secret_file is not None:
        # Shared by every worker and kept across restarts (security.load_shared_secret).
        api.state.csrf_secret = security.load_shared_secret(settings.session_secret_file)
    else:
        log.warning("AB_SESSION_SECRET_FILE is not set: CSRF tokens are valid only in this process"
                    " and end when it restarts; set it when running more than one worker")
        api.state.csrf_secret = secrets.token_bytes(32)
    api.state.metrics_token = settings.metrics_token
    api.state.start_upstream = start_upstream
    api.include_router(router)
    for _area, feature_router in ROUTERS:
        api.include_router(feature_router)

    @api.middleware("http")
    async def trace_requests(request: Request, call_next: Any) -> Any:
        with tracing.span("http.request", **{"http.request.method": request.method}) as sp:
            resp = await call_next(request)
            route = request.scope.get("route")
            tracing.set_attrs(sp, **{"http.route": getattr(route, "path", None),
                                     "http.response.status_code": resp.status_code})
            if resp.status_code >= 500:
                tracing.fail(sp, f"http_{resp.status_code}")
            return resp

    @api.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Any:
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Cache-Control", "no-store")
        resp.headers.setdefault("Content-Security-Policy",
                                "default-src 'none'; frame-ancestors 'none'")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        return resp

    return Root(api, mcp_asgi)
