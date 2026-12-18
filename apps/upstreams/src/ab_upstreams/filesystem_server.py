"""Controlled filesystem MCP upstream rooted at AB_FIXTURES_ROOT.

Defense in depth (guardrails design 4): the gateway already canonicalizes paths, and this
server independently enforces containment with realpath, so symlink escapes fail here.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from ab_upstreams._common import log_request

MAX_BYTES = 1_048_576
mcp = MCPServer("filesystem")


def _root() -> Path:
    root = os.environ.get("AB_FIXTURES_ROOT")
    if not root:
        raise RuntimeError("AB_FIXTURES_ROOT is not set")
    return Path(root).resolve(strict=True)


def resolve_inside(virtual: str, *, must_exist: bool = True) -> Path:
    """Map a virtual absolute path to a real path, refusing anything outside the root."""
    if not isinstance(virtual, str) or not virtual.startswith("/") or "\x00" in virtual:
        raise ValueError("invalid path")
    root = _root()
    target = (root / virtual.lstrip("/")).resolve(strict=False)
    if not target.is_relative_to(root):
        raise PermissionError("path escapes the root")
    if must_exist and not target.exists():
        raise FileNotFoundError("not found")
    return target


@mcp.tool()
def read_file(path: str) -> str:
    """Read a UTF-8 text file (up to 1 MiB)."""
    log_request("read_file", path=path)
    target = resolve_inside(path)
    if not target.is_file():
        raise ValueError("not a file")
    with target.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("file too large")
    return data.decode("utf-8", errors="replace")


@mcp.tool()
def list_directory(path: str) -> str:
    """List a directory as JSON."""
    log_request("list_directory", path=path)
    target = resolve_inside(path)
    if not target.is_dir():
        raise ValueError("not a directory")
    entries = sorted(
        ({"name": p.name, "type": "dir" if p.is_dir() else "file"} for p in target.iterdir()),
        key=lambda e: e["name"],
    )
    return json.dumps({"entries": entries}, separators=(",", ":"))


@mcp.tool()
def write_file(path: str, content: str) -> str:
    """Write a UTF-8 text file atomically (up to 1 MiB). Parents must exist."""
    log_request("write_file", path=path, bytes=len(content.encode("utf-8")))
    data = content.encode("utf-8")
    if len(data) > MAX_BYTES:
        raise ValueError("content too large")
    target = resolve_inside(path, must_exist=False)
    parent = target.parent.resolve(strict=True)
    if not parent.is_relative_to(_root()):
        raise PermissionError("path escapes the root")
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise PermissionError("refusing to write through a symlink or non-file")
    fd, tmp = tempfile.mkstemp(dir=parent, prefix=".ab-write-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        Path(tmp).replace(target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return json.dumps({"bytes_written": len(data)})


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
