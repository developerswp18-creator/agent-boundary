"""The verification tool's own logic: preflight, statuses, reports and secret scrubbing.

The runner is injected, so these tests drive the real code with scripted docker output.
They do not claim anything about a live stack.
"""

from __future__ import annotations

import json

import live_verify as lv
import pytest

BASE = "http://127.0.0.1:8000"
GOOD_PS = "\n".join(json.dumps({"Service": s, "State": "running"})
                    for s in ("api", "postgres", "agent"))


def scripted(overrides: dict[str, tuple[int, str]] | None = None):
    table: dict[str, tuple[int, str]] = {
        "docker compose version": (0, "v2"),
        " ps ": (0, GOOD_PS),
        " port api 8000": (0, "127.0.0.1:8000\n"),
        "print('observe-ok')": (0, "observe-ok\n"),
        "select username from operators": (0, "dev-admin\ndev-auditor\n"),
    }
    table.update(overrides or {})

    def run(args: list[str]) -> tuple[int, str]:
        joined = " ".join(args)
        for key, val in table.items():
            if key in joined or (key == " ps " and joined.endswith("ps --format json")):
                return val
        return 1, f"unscripted: {joined}"

    return run


@pytest.fixture
def creds(tmp_path):
    p = tmp_path / "c.tsv"
    p.write_text("dev-admin\tpw-admin-secret\ndev-auditor\tpw-auditor-secret\n")
    return p


def run_pre(run, creds, base=BASE):
    rep = lv.Report(base, "t1")
    ok = lv.preflight_docker(run, ["docker", "compose"], base, creds, rep)
    return ok, rep


def test_healthy_stack_passes_preflight(creds):
    ok, rep = run_pre(scripted(), creds)
    assert ok and rep.count(lv.Status.BLOCKED) == 0 and rep.exit_code == 0


def test_missing_docker_is_blocked_before_anything_else(creds):
    ok, rep = run_pre(scripted({"docker compose version": (127, "docker: not found")}), creds)
    assert not ok and rep.exit_code == 3
    assert rep.steps[-1].status is lv.Status.BLOCKED


def test_services_not_running_blocks_with_engine_mismatch_hint(creds):
    """The WSL/Windows engine mismatch: HTTP may answer, but Docker sees no running stack."""
    ok, rep = run_pre(scripted({" ps ": (0, "")}), creds)
    assert not ok and rep.exit_code == 3
    assert "engine" in rep.steps[-1].detail


def test_only_some_required_services_running_is_blocked(creds):
    ps = json.dumps({"Service": "api", "State": "running"})
    ok, rep = run_pre(scripted({" ps ": (0, ps)}), creds)
    assert not ok and "postgres" in rep.steps[-1].detail


def test_base_url_that_is_not_the_published_port_is_blocked(creds):
    ok, rep = run_pre(scripted({" port api 8000": (0, "127.0.0.1:9000\n")}), creds)
    assert not ok and rep.steps[-1].status is lv.Status.BLOCKED
    assert "9000" in rep.steps[-1].detail


def test_credentials_for_another_stack_are_blocked(creds):
    ok, rep = run_pre(scripted({"select username from operators": (0, "someone-else\n")}), creds)
    assert not ok and "dev-admin" in rep.steps[-1].detail


def test_unreadable_credentials_file_is_blocked(tmp_path):
    ok, rep = run_pre(scripted(), tmp_path / "missing.tsv")
    assert not ok and rep.steps[-1].status is lv.Status.BLOCKED


def test_exit_codes_distinguish_fail_blocked_and_pass():
    r = lv.Report(BASE, "x")
    r.add("a", lv.Status.PASS)
    r.add("b", lv.Status.SKIPPED, "already done")
    assert r.exit_code == 0
    r.add("c", lv.Status.BLOCKED)
    assert r.exit_code == 3
    r.add("d", lv.Status.FAIL)
    assert r.exit_code == 1  # a real failure outranks a block


def test_reports_are_generated_from_recorded_steps_and_scrub_secrets(tmp_path):
    r = lv.Report(BASE, "r1")
    r.secrets = ["pw-admin-secret", "abt_" + "Z" * 43]
    r.add("step with leak", lv.Status.FAIL, "got pw-admin-secret and abt_" + "Z" * 43)
    md, js = tmp_path / "r.md", tmp_path / "r.json"
    r.write(md, js)
    data = json.loads(js.read_text())
    assert data["summary"] == {"PASS": 0, "FAIL": 1, "SKIPPED": 0, "BLOCKED": 0}
    assert data["steps"][0]["status"] == "FAIL" and data["exit_code"] == 1
    for text in (md.read_text(), js.read_text()):
        assert "pw-admin-secret" not in text and "Z" * 43 not in text
    assert "SKIPPED" in md.read_text() and "BLOCKED" in md.read_text()


def test_writer_refuses_a_report_containing_a_credential(tmp_path):
    r = lv.Report(BASE, "r2")
    r.secrets = ["another-secret-value"]
    r.steps.append(lv.Step("unscrubbed", lv.Status.PASS, "another-secret-value"))
    with pytest.raises(RuntimeError):
        r.write(tmp_path / "x.md", None)
    assert not (tmp_path / "x.md").exists()


def test_parse_ps_accepts_json_lines_and_arrays():
    one = lv.parse_ps('{"Service":"api","State":"running"}\n{"Service":"postgres","State":"exited"}')
    assert one["postgres"]["State"] == "exited"
    arr = lv.parse_ps('[{"Service":"api","State":"running"}]')
    assert arr["api"]["State"] == "running"
    assert lv.parse_ps("") == {}


def test_missing_env_file_is_blocked_without_touching_the_stack(tmp_path, creds):
    import asyncio
    calls: list[list[str]] = []

    def run(args):
        calls.append(args)
        return 0, ""

    args = lv.parse_args(["--credentials", str(creds), "--env-file", str(tmp_path / "nope"),
                          "--report", str(tmp_path / "r.md"), "--json-report",
                          str(tmp_path / "r.json")])
    assert asyncio.run(lv.main(args, run)) == 3
    assert calls == []  # nothing was executed
    assert json.loads((tmp_path / "r.json").read_text())["summary"]["BLOCKED"] == 1
