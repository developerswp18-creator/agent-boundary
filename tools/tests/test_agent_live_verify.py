"""tools/agent_live_verify.py refuses to start anything unless the server is configured and its
limits fit the script's budget, and its reports never contain credentials. No model is called:
the operators below are in-memory fakes."""

from __future__ import annotations

import argparse
from typing import Any

import agent_live_verify as alv
from live_verify import Report, Status


class FakeOp:
    def __init__(self, routes: dict[tuple[str, str], Any]) -> None:
        self.routes, self.calls = routes, []

    async def ok(self, method: str, path: str, **_kw: Any) -> Any:
        self.calls.append((method, path))
        return self.routes[(method, path)]

    async def req(self, method: str, path: str, **_kw: Any) -> Any:
        self.calls.append((method, path))
        return None


def args(**kw: Any) -> argparse.Namespace:
    return alv.parse_args(["--credentials", "/nonexistent", *kw.get("extra", [])])


def config(**over: Any) -> dict[str, Any]:
    return {"configured": True, "provider": "groq", "model": "openai/gpt-oss-120b",
            "endpoint_host": "api.groq.com", "reason": None,
            "limits": {"max_model_requests": 6, "max_tool_calls": 4}, **over}


def verifier(cfg: dict[str, Any], policies: list[dict[str, Any]] | None = None):
    op = FakeOp({("GET", "/v1/agent-runs/config"): cfg,
                 ("GET", "/v1/policies"): policies if policies is not None
                 else [{"status": "active"}]})
    report = Report("http://127.0.0.1:8000", "test")
    return alv.Verifier({"issuer": op, "approver": op, "auditor": op}, report, args()), op


async def test_unconfigured_server_blocks_before_anything_starts():
    v, op = verifier(config(configured=False, reason="The agent runtime is disabled"))
    assert await v.preflight() is False
    assert v.report.steps[0].status is Status.BLOCKED
    assert all(m == "GET" for m, _ in op.calls)


async def test_server_limits_above_the_budget_block():
    v, op = verifier(config(limits={"max_model_requests": 20, "max_tool_calls": 4}))
    assert await v.preflight() is False
    assert v.report.steps[-1].status is Status.BLOCKED
    assert all(m == "GET" for m, _ in op.calls)


async def test_no_active_policy_blocks():
    v, _ = verifier(config(), policies=[{"status": "published"}])
    assert await v.preflight() is False
    assert v.report.steps[-1].status is Status.BLOCKED


async def test_total_budget_skips_further_runs():
    v, op = verifier(config())
    assert await v.preflight() is True
    v.model_requests = 22
    assert await v.run("read", "objective") is None
    assert v.report.steps[-1].status is Status.SKIPPED
    assert ("POST", "/v1/agent-runs") not in op.calls


def test_report_refuses_to_contain_a_credential(tmp_path):
    report = Report("http://127.0.0.1:8000", "test")
    report.secrets.append("gsk_" + "s" * 40)
    report.add("step", Status.PASS, "detail")
    report.steps[0].detail = "leaked gsk_" + "s" * 40  # bypass scrubbing on purpose
    try:
        report.write(tmp_path / "r.md", None)
    except RuntimeError:
        assert not (tmp_path / "r.md").exists()
    else:
        raise AssertionError("a report with a credential was written")
