"""T-GW-01 spike, part 2: the SDK's HTTP client surface and request/response types."""

from __future__ import annotations

import inspect

import mcp
import mcp.client.client as cc
import mcp.client.streamable_http as sh
import mcp_types as types

print("streamable_http public:", [n for n in dir(sh) if not n.startswith("_")])
for name in ("streamable_http_client", "streamablehttp_client", "StreamableHTTPTransport"):
    obj = getattr(sh, name, None)
    if obj is not None:
        print(f"\n== {name}{inspect.signature(obj) if callable(obj) else ''}")
        print((inspect.getdoc(obj) or "")[:700])
print("\n== mcp.Client")
print(inspect.signature(mcp.Client.__init__))
print((inspect.getdoc(mcp.Client) or "")[:1500])
print("Client methods:", [n for n in dir(mcp.Client) if not n.startswith("_")])
for cls in ("Tool", "CallToolResult", "CallToolRequestParams", "TextContent", "ListToolsResult"):
    c = getattr(types, cls)
    print(f"\n== types.{cls} fields:", {k: str(v.annotation)[:60] for k, v in c.model_fields.items()})
    print("   aliases:", {k: v.alias for k, v in c.model_fields.items() if v.alias})
print("\nClientSession methods:", [n for n in dir(mcp.ClientSession) if not n.startswith("_")])
print("client module source head:\n", inspect.getsource(cc)[:2500])
