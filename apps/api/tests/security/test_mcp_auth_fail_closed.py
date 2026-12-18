"""Authorization that cannot be established must deny, never fall through (no database needed)."""

from __future__ import annotations

import pytest
from agent_boundary.gateway.mcp_app import McpAuth


class BrokenDb:
    def begin(self):
        raise RuntimeError("database unavailable")


async def run(auth: McpAuth, headers: list[tuple[bytes, bytes]]):
    sent: list[dict] = []

    async def send(msg):
        sent.append(msg)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    await auth({"type": "http", "headers": headers, "path": "/mcp"}, receive, send)
    return sent


@pytest.mark.parametrize("headers", [
    [], [(b"authorization", b"Bearer abt_" + b"A" * 43)], [(b"authorization", b"Basic x")],
])
async def test_database_failure_never_reaches_the_mcp_app(headers):
    called = []

    async def inner(scope, receive, send):
        called.append(1)

    sent = await run(McpAuth(inner, BrokenDb()), headers)  # type: ignore[arg-type]
    assert called == []
    assert sent[0]["status"] in (401, 503)


async def test_valid_looking_token_with_unavailable_backend_is_503_not_allowed():
    called = []

    async def inner(scope, receive, send):
        called.append(1)

    sent = await run(McpAuth(inner, BrokenDb()),  # type: ignore[arg-type]
                     [(b"authorization", b"Bearer abt_" + b"B" * 43)])
    assert called == [] and sent[0]["status"] == 503
