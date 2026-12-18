"""Compatibility probe for the candidate backend stack (ADR 0002).

This is not application code. It exercises real libraries (no mocks) to show
that the candidates install together and that the primitives the specs rely on
work: official MCP SDK over stdio, Ed25519 + SHA-256 + RFC 8785 canonical JSON,
and SQLAlchemy async against a real PostgreSQL.

Exit code is non-zero on the first failed check. Each check prints PASS/FAIL.
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib.metadata as md
import os
import pathlib
import pkgutil
import sys
import tempfile
import textwrap

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}".rstrip(), flush=True)


def check_versions() -> None:
    names = ["fastapi", "pydantic", "sqlalchemy", "alembic", "mcp", "cryptography", "jcs", "asyncpg"]
    detail = ", ".join(f"{n}=={md.version(n)}" for n in names)
    record("versions", True, f"python={sys.version.split()[0]} {detail}")


def discover_mcp_surface() -> None:
    """Print the installed SDK's public surface so specs can cite facts, not memory."""
    import mcp
    import mcp.client
    import mcp.server

    def mods(pkg) -> list[str]:
        return sorted(m.name for m in pkgutil.iter_modules(pkg.__path__))

    print("mcp.server modules:", mods(mcp.server))
    print("mcp.client modules:", mods(mcp.client))
    print("mcp top-level names:", sorted(n for n in dir(mcp) if not n.startswith("_")))
    low = getattr(mcp.server, "Server", None)
    if low is not None:
        print("low-level Server public attrs:", sorted(n for n in dir(low) if not n.startswith("_")))
    import inspect

    if low is not None:
        for name in ("__init__", "add_request_handler", "streamable_http_app", "run"):
            fn = getattr(low, name, None)
            if fn is not None:
                try:
                    print(f"signature Server.{name}{inspect.signature(fn)}")
                except (TypeError, ValueError):
                    print(f"signature Server.{name}: unavailable")
    record("mcp-surface-discovered", True)


def check_crypto() -> None:
    import jcs
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    a = {"b": 1, "a": [3, 2, {"z": None, "y": "é"}]}
    b = {"a": [3, 2, {"y": "é", "z": None}], "b": 1}
    ca, cb = jcs.canonicalize(a), jcs.canonicalize(b)
    record("jcs-canonical-order-independent", ca == cb, ca.decode())
    digest = hashlib.sha256(ca).digest()
    key = Ed25519PrivateKey.generate()
    sig = key.sign(digest)
    key.public_key().verify(sig, digest)
    tampered = hashlib.sha256(jcs.canonicalize({**a, "b": 2})).digest()
    try:
        key.public_key().verify(sig, tampered)
        record("ed25519-detects-tamper", False, "verification accepted altered payload")
    except InvalidSignature:
        record("ed25519-detects-tamper", True)


SERVER = textwrap.dedent(
    """
    try:
        from mcp.server.mcpserver import MCPServer as _Server  # mcp 2.x
    except ImportError:
        from mcp.server.fastmcp import FastMCP as _Server  # mcp 1.x
    mcp = _Server("probe-upstream")

    @mcp.tool()
    def add(a: int, b: int) -> int:
        return a + b

    if __name__ == "__main__":
        mcp.run()
    """
)


async def check_mcp() -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    with tempfile.TemporaryDirectory() as d:
        path = pathlib.Path(d) / "server.py"
        path.write_text(SERVER)
        params = StdioServerParameters(command=sys.executable, args=[str(path)])
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            record("mcp-stdio-list-tools", names == ["add"], str(names))
            res = await session.call_tool("add", {"a": 2, "b": 3})
            text = "".join(getattr(c, "text", "") for c in res.content)
            errored = getattr(res, "is_error", getattr(res, "isError", None))
            record("mcp-stdio-call-tool", text.strip() == "5" and errored is False, text)


async def check_postgres() -> None:
    url = os.environ.get("PROBE_DATABASE_URL")
    if not url:
        record("postgres", False, "PROBE_DATABASE_URL not set (check not run)")
        return
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    async with engine.begin() as conn:
        version = (await conn.execute(text("select version()"))).scalar_one()
        await conn.execute(text("create temp table t(id int primary key, v text)"))
        await conn.execute(text("insert into t values (:i, :v)"), {"i": 1, "v": "x"})
        got = (await conn.execute(text("select v from t where id = :i"), {"i": 1})).scalar_one()
    await engine.dispose()
    record("sqlalchemy-asyncpg-postgres", got == "x", version.split(",")[0])


async def main() -> int:
    check_versions()
    check_crypto()
    discover_mcp_surface()
    await check_mcp()
    await check_postgres()
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
