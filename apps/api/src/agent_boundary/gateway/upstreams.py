"""Upstream MCP client connections (gateway design 4).

Each upstream runs in its own asyncio task so the SDK's stdio and session context
managers are entered and exited by one task. Other tasks share the live session.
The child process environment is an explicit allow-list, never inherited wholesale.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

log = logging.getLogger(__name__)

ToolsCallback = Callable[["UpstreamConnection", list["ToolInfo"]], Awaitable[None]]


class UpstreamUnavailableError(Exception):
    pass


class UpstreamTimeoutError(Exception):
    pass


class UpstreamFailureError(Exception):
    pass


@dataclass(frozen=True)
class ToolInfo:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class UpstreamResult:
    is_error: bool
    text: str
    non_text_items: int
    raw_bytes: int


def _field(obj: Any, snake: str, camel: str, default: Any = None) -> Any:
    if hasattr(obj, snake):
        return getattr(obj, snake)
    return getattr(obj, camel, default)


class UpstreamConnection:
    def __init__(self, name: str, command: str, args: list[str], env_names: list[str],
                 on_tools: ToolsCallback | None = None, heartbeat_s: float = 5.0,
                 max_backoff_s: float = 30.0) -> None:
        self.name = name
        self.command = command
        self.args = args
        self.env_names = env_names
        self.on_tools = on_tools
        self.heartbeat_s = heartbeat_s
        self.max_backoff_s = max_backoff_s
        self.state = "connecting"
        self.last_error: str | None = None
        self._session: ClientSession | None = None
        self._stop = asyncio.Event()
        self._ready = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def _env(self) -> dict[str, str]:
        return {k: os.environ[k] for k in self.env_names if k in os.environ}

    async def start(self, wait_s: float = 20.0) -> None:
        self._task = asyncio.create_task(self._run(), name=f"upstream-{self.name}")
        try:
            await asyncio.wait_for(self._ready.wait(), wait_s)
        except TimeoutError:
            log.warning("upstream %s not ready after %ss", self.name, wait_s)

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            try:
                await asyncio.wait_for(self._task, 10)
            except (TimeoutError, asyncio.CancelledError):
                self._task.cancel()

    async def _run(self) -> None:
        backoff = 0.5
        while not self._stop.is_set():
            try:
                params = StdioServerParameters(command=self.command, args=self.args,
                                               env=self._env())
                async with stdio_client(params) as (read, write), ClientSession(
                    read, write
                ) as session:
                    await session.initialize()
                    self._session = session
                    await self._heartbeat(session)
                    self.state = "ready"
                    self.last_error = None
                    self._ready.set()
                    backoff = 0.5
                    while not self._stop.is_set():
                        try:
                            await asyncio.wait_for(self._stop.wait(), self.heartbeat_s)
                        except TimeoutError:
                            await asyncio.wait_for(self._heartbeat(session), 10)
            except Exception as exc:
                self.last_error = type(exc).__name__
                log.warning("upstream %s connection error: %s", self.name, self.last_error)
            finally:
                self._session = None
                if not self._stop.is_set():
                    self.state = "down"
            if self._stop.is_set():
                break
            await asyncio.sleep(backoff + random.uniform(0, backoff / 2))  # noqa: S311
            backoff = min(backoff * 2, self.max_backoff_s)
        self.state = "stopped"

    async def _heartbeat(self, session: ClientSession) -> None:
        tools = await self._list(session)
        if self.on_tools is not None:
            try:
                await self.on_tools(self, tools)
            except Exception:
                log.exception("tool sync failed for %s", self.name)

    @staticmethod
    async def _list(session: ClientSession) -> list[ToolInfo]:
        res = await session.list_tools()
        return [
            ToolInfo(t.name, t.description or "",
                     dict(_field(t, "input_schema", "inputSchema", {}) or {}))
            for t in res.tools
        ]

    async def call(self, tool: str, arguments: dict[str, Any], timeout_s: float,
                   max_bytes: int) -> UpstreamResult:
        session = self._session
        if session is None or self.state != "ready":
            raise UpstreamUnavailableError(self.name)
        try:
            async with asyncio.timeout(timeout_s):
                res = await session.call_tool(tool, arguments)
        except TimeoutError as exc:
            raise UpstreamTimeoutError(self.name) from exc
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.state = "degraded"
            raise UpstreamFailureError(type(exc).__name__) from exc
        parts: list[str] = []
        non_text = 0
        size = 0
        for item in res.content:
            if getattr(item, "type", None) == "text":
                t: str = getattr(item, "text", "")
                size += len(t.encode("utf-8"))
                if size <= max_bytes:
                    parts.append(t)
            else:
                non_text += 1
        is_error = bool(_field(res, "is_error", "isError", False))
        return UpstreamResult(is_error, "".join(parts), non_text, size)


class UpstreamPool:
    def __init__(self) -> None:
        self.conns: dict[str, UpstreamConnection] = {}

    def add(self, conn: UpstreamConnection) -> None:
        self.conns[conn.name] = conn

    async def stop(self) -> None:
        await asyncio.gather(*(c.stop() for c in self.conns.values()), return_exceptions=True)

    def get(self, name: str) -> UpstreamConnection:
        try:
            return self.conns[name]
        except KeyError as exc:
            raise UpstreamUnavailableError(name) from exc

    def health(self) -> dict[str, dict[str, Any]]:
        return {n: {"state": c.state, "error": c.last_error} for n, c in self.conns.items()}
