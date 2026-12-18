#!/usr/bin/env python3
"""Leaves real data for the browser tests: a denied call, and a held write awaiting approval.

Runs after tools/live_verify.py (which registers upstreams, pins tools and activates the policy).
Everything goes through the public API and an MCP client.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from live_verify import Op, call


async def main(base: str, creds_file: Path) -> None:
    creds = dict(line.split("\t") for line in creds_file.read_text().split("\n") if line)
    issuer = await Op(base, "dev-issuer", creds["dev-issuer"]).login()
    try:
        agent = await issuer.ok("POST", "/v1/agents", json={"name": "ui-seed"})
    except Exception:  # already registered by an earlier run: reuse it
        agent = next(a for a in await issuer.ok("GET", "/v1/agents") if a["name"] == "ui-seed")
    grant = {"tools": {"filesystem__read_file": {"path_prefixes": ["/public/"]},
                       "filesystem__write_file": {"path_prefixes": ["/scratch/"], "max_bytes": 100}},
             "budget": {"max_calls": 20}, "ttl_seconds": 3600}
    task = await issuer.ok("POST", "/v1/tasks", headers={"Idempotency-Key": uuid.uuid4().hex},
                           json={"agent_id": agent["id"], "objective": "seed data for UI tests",
                                 "grant": grant})
    await call(base, task["token"], "filesystem__read_file", {"path": "/public/README.txt"})
    await call(base, task["token"], "filesystem__read_file", {"path": "/restricted/payroll.txt"})
    held = await call(base, task["token"], "filesystem__write_file",
                      {"path": "/scratch/ui-seed.txt", "content": "pending a human decision"})
    print("seeded; pending approval:", held["error"]["approval_id"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--credentials", type=Path, required=True)
    a = ap.parse_args()
    asyncio.run(main(a.base, a.credentials))
