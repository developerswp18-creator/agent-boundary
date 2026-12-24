"""Agent-facing MCP server over Streamable HTTP (gateway design 3).

Authentication happens per request in an ASGI wrapper, before the SDK parses the
payload. The authenticated task is passed to handlers through the ASGI scope.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp, Receive, Scope, Send

from agent_boundary.config import Settings
from agent_boundary.gateway.pipeline import CallOutcome, Gateway
from agent_boundary.observability import metrics, tracing
from agent_boundary.persistence.db import Database
from agent_boundary.services.tasks import TaskContext, authenticate_token

log = logging.getLogger(__name__)
SCOPE_KEY = "ab_task"


class MissingTaskContextError(Exception):
    """Fail closed if a handler runs without an authenticated task."""


def _task(ctx: Any) -> TaskContext:
    req = getattr(ctx, "request", None)
    task = req.scope.get(SCOPE_KEY) if req is not None else None
    if not isinstance(task, TaskContext):
        raise MissingTaskContextError
    return task


def build_server(gateway: Gateway) -> Server[Any]:
    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        task = _task(ctx)
        tools: list[dict[str, Any]] = []
        if task.state == "active" and not task.expired:
            tools = await gateway.list_tools(task)
        metrics.MCP_REQUESTS.labels("tools/list", "ok").inc()
        return types.ListToolsResult.model_validate({"tools": tools})

    async def on_call_tool(ctx: Any, params: Any) -> types.CallToolResult:
        task = _task(ctx)
        t0 = time.perf_counter()
        outcome: CallOutcome = await gateway.call_tool(task, params.name, params.arguments)
        metrics.TOOL_CALLS.labels("error:" + (outcome.code or "?") if outcome.is_error
                                  else "ok").inc()
        metrics.MCP_REQUESTS.labels("tools/call", "error" if outcome.is_error else "ok").inc()
        log.debug("call handled in %.3fs", time.perf_counter() - t0)
        return types.CallToolResult.model_validate({
            "content": [{"type": "text", "text": outcome.agent_text()}],
            "isError": outcome.is_error,
        })

    return Server("agent-boundary", version="0.1.0", on_list_tools=on_list_tools,
                  on_call_tool=on_call_tool)


class McpAuth:
    """ASGI wrapper: 401 before any MCP processing unless the bearer token is valid (GW-01)."""

    def __init__(self, app: ASGIApp, db: Database) -> None:
        self.app, self.db = app, db

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status: dict[str, int] = {}

        async def send_status(message: Any) -> None:
            if message["type"] == "http.response.start":
                status["code"] = int(message["status"])
            await send(message)

        tp = next((v.decode("latin-1") for k, v in scope["headers"] if k == b"traceparent"), None)
        with tracing.remote_parent({"traceparent": tp} if tp else {}), \
                tracing.span("mcp.request", **{"http.request.method": scope.get("method")}) as sp:
            await self._handle(scope, receive, send_status)
            tracing.set_attrs(sp, **{"http.response.status_code": status.get("code")})
            if status.get("code", 500) >= 400:
                tracing.fail(sp, f"http_{status.get('code', 500)}")

    async def _handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        token = None
        for k, v in scope["headers"]:
            if k == b"authorization":
                value = v.decode("latin-1")
                if value[:7].lower() == "bearer ":
                    token = value[7:].strip()
                break
        with tracing.span("auth.task_token") as auth_span:
            try:
                task = await authenticate_token(self.db, token)
            except Exception:
                log.exception("authentication backend failure")
                tracing.fail(auth_span, "service_unavailable")
                await _reject(send, 503, "service_unavailable")
                return
            tracing.set_attrs(auth_span, **{"ab.outcome": "ok" if task else "denied",
                                            "ab.task_id": task.task_id if task else None})
            if task is None:
                tracing.fail(auth_span, "unauthenticated")
        if task is None:
            metrics.AUTH_FAILURES.labels("task_token").inc()
            await _reject(send, 401, "unauthenticated")
            return
        scope[SCOPE_KEY] = task
        await self.app(scope, receive, send)


async def _reject(send: Send, status: int, code: str) -> None:
    body = json.dumps({"error": {"code": code}}).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    if status == 401:
        headers.append((b"www-authenticate", b'Bearer realm="agent-boundary"'))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def build_mcp_asgi(gateway: Gateway, db: Database, settings: Settings) -> tuple[ASGIApp, Any]:
    """Return (authenticated ASGI app, inner Starlette app whose lifespan must be entered)."""
    server = build_server(gateway)
    inner = server.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        max_request_body_size=settings.max_body_bytes,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=settings.allowed_hosts,
            allowed_origins=settings.allowed_origins,
        ),
    )
    return McpAuth(inner, db), inner
