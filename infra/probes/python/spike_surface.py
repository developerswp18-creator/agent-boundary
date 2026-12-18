"""T-GW-01 spike, part 1: print the installed MCP SDK's low-level server surface.

Output is read by engineers to design the gateway against facts, not memory.
"""

from __future__ import annotations

import inspect
import re

from mcp.server import lowlevel
from mcp.server.lowlevel import server as lls


def show(title: str, text: str, limit: int = 120) -> None:
    print(f"\n===== {title}")
    for line in text.splitlines()[:limit]:
        print(line)


srv = lls.Server
show("Server.__init__ signature", "\n".join(f"{n}: {p.annotation}" for n, p in inspect.signature(srv.__init__).parameters.items()), 60)
src = inspect.getsource(lls)
for name in ("ServerRequestContext", "RequestHandler", "OnCallToolHandler", "OnListToolsHandler"):
    m = re.search(rf"^(class|{name}\s*=).*{name}.*$", src, re.MULTILINE)
    print(f"\n-- {name}:", m.group(0) if m else "not found in lowlevel.server")
for m in re.finditer(r"on_call_tool|on_list_tools", src):
    pass
idx = src.find("on_call_tool")
show("context around on_call_tool", src[max(0, idx - 600): idx + 1800], 80)
show("ServerRequestContext source", inspect.getsource(lls.ServerRequestContext) if hasattr(lls, "ServerRequestContext") else "n/a", 60)
show("streamable_http_app source", inspect.getsource(srv.streamable_http_app), 140)
from mcp.server import mcpserver  # noqa: E402

msrc = inspect.getsource(mcpserver.server)
idx = msrc.find("on_call_tool")
show("MCPServer wiring of on_call_tool", msrc[max(0, idx - 500): idx + 1500], 70)
