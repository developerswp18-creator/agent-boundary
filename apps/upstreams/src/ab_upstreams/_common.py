"""Shared helpers for the project-owned upstream servers."""

from __future__ import annotations

import json
import os
import time
from typing import Any


def log_request(tool: str, **fields: Any) -> None:
    """Append a request record to AB_UPSTREAM_LOG (if set).

    Tests and live procedures read it to prove that denied calls never reached the upstream.
    """
    path = os.environ.get("AB_UPSTREAM_LOG")
    if not path:
        return
    rec = {"t": time.time(), "tool": tool, **fields}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
