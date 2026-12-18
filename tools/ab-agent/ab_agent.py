"""Minimal MCP client used as a test harness agent. It makes no decisions.

Any MCP client can replace it. Usage:
  python ab_agent.py --url http://127.0.0.1:8000/mcp --token abt_... list
  python ab_agent.py --url ... --token ... call filesystem__read_file '{"path": "/public/README.txt"}'
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def run(url: str, token: str, cmd: str, tool: str | None, args: dict) -> int:
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(headers=headers, timeout=30) as http, \
            streamable_http_client(url, http_client=http) as streams, \
            ClientSession(streams[0], streams[1]) as session:
        await session.initialize()
        if cmd == "list":
            tools = (await session.list_tools()).tools
            print(json.dumps([{"name": t.name, "description": t.description} for t in tools],
                             indent=2))
            return 0
        res = await session.call_tool(tool or "", args)
        text = "".join(c.text for c in res.content if getattr(c, "type", "") == "text")
        print(text)
        return 1 if res.is_error else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--token", required=True)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    c = sub.add_parser("call")
    c.add_argument("tool")
    c.add_argument("args", nargs="?", default="{}")
    a = ap.parse_args()
    args = json.loads(a.args) if a.cmd == "call" else {}
    return asyncio.run(run(a.url, a.token, a.cmd, getattr(a, "tool", None), args))


if __name__ == "__main__":
    sys.exit(main())
