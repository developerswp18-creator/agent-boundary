"""GW-10: only the upstream connection module reads the process environment for upstreams."""

from __future__ import annotations

import pathlib
import re

SRC = pathlib.Path(__file__).resolve().parents[2] / "src" / "agent_boundary"
ENV_USE = re.compile(r"os\.environ|os\.getenv|\bgetenv\(")


def test_agent_facing_code_never_reads_environment_variables():
    for rel in ("gateway/mcp_app.py", "gateway/pipeline.py", "gateway/results.py",
                "gateway/registry.py", "services/tasks.py", "services/approvals.py"):
        assert not ENV_USE.search((SRC / rel).read_text()), rel


def test_upstream_environment_is_an_explicit_allow_list():
    text = (SRC / "gateway" / "upstreams.py").read_text()
    assert "for k in self.env_names if k in os.environ" in text
    assert "dict(os.environ)" not in text and "**os.environ" not in text
