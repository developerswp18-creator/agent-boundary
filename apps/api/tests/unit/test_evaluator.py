from __future__ import annotations

import copy

import pytest
from agent_boundary.policy.compiler import compile_policy
from agent_boundary.policy.evaluator import evaluate, evaluate_safe
from policy_fixtures import inp, policy

pytest.importorskip("jcs")  # compile hashes with RFC 8785 canonical bytes


@pytest.fixture(scope="module")
def ir():
    return compile_policy(policy()).ir


READ_GRANT = {"path_prefixes": ["/public/"], "max_bytes": 1000}


def test_default_deny_when_no_rule_matches(ir):
    d = evaluate(ir, inp("filesystem__read_file", {"path": "/other/x"},
                         grant_tool={"path_prefixes": ["/"]}))
    assert d.outcome == "deny" and d.reasons[0].code == "no_matching_rule"


def test_allow_when_rule_and_grant_permit(ir):
    d = evaluate(ir, inp("filesystem__read_file", {"path": "/public/a.txt"}, grant_tool=READ_GRANT))
    assert d.outcome == "allow" and d.rule_ids == ("R1",)


def test_grant_is_an_upper_bound_even_when_policy_allows(ir):
    d = evaluate(ir, inp("filesystem__read_file", {"path": "/scratch/a"}, grant_tool=READ_GRANT))
    assert d.outcome == "deny" and d.reasons[0].code == "path_outside_grant"


def test_tool_missing_from_grant_denied(ir):
    d = evaluate({**ir}, {**inp("filesystem__read_file", {"path": "/public/a"}), "grant_tool": None})
    assert d.outcome == "deny" and d.reasons[0].code == "tool_not_in_grant"


def test_deny_overrides_allow(ir):
    d = evaluate(ir, inp("filesystem__read_file", {"path": "/public/a"}, grant_tool=READ_GRANT,
                         labels=["restricted"]))
    assert d.outcome == "deny" and "R4" in d.rule_ids


def test_require_approval_then_satisfied_by_bound_approval(ir):
    args = {"path": "/scratch/n.txt", "content": "hi"}
    g = {"path_prefixes": ["/scratch/"], "max_bytes": 100}
    d1 = evaluate(ir, inp("filesystem__write_file", args, grant_tool=g))
    assert d1.outcome == "require_approval"
    ok = evaluate(ir, inp("filesystem__write_file", args, grant_tool=g,
                          approval={"present": True, "binding_hash": "b1"}))
    assert ok.outcome == "allow"
    wrong = evaluate(ir, inp("filesystem__write_file", args, grant_tool=g,
                             approval={"present": True, "binding_hash": "OTHER"}))
    assert wrong.outcome == "require_approval"


def test_deny_still_wins_over_satisfied_approval(ir):
    args = {"path": "/scratch/n.txt", "content": "hi"}
    d = evaluate(ir, inp("filesystem__write_file", args, grant_tool={"path_prefixes": ["/scratch/"]},
                         labels=["restricted"], approval={"present": True, "binding_hash": "b1"}))
    assert d.outcome == "deny"


def test_grant_can_force_approval(ir):
    d = evaluate(ir, inp("filesystem__read_file", {"path": "/public/a"},
                         grant_tool={**READ_GRANT, "require_approval": True}))
    assert d.outcome == "require_approval"


def test_write_size_limits(ir):
    big = {"path": "/scratch/x", "content": "x" * 200}
    d = evaluate(ir, inp("filesystem__write_file", big, grant_tool={"path_prefixes": ["/scratch/"],
                                                                      "max_bytes": 100}))
    assert d.outcome == "deny" and d.reasons[0].code == "write_exceeds_grant"


def test_select_limits_and_columns(ir):
    args = {"table": "customers", "columns": ["id"], "filters": [], "limit": 50}
    g = {"tables": {"customers": ["id"]}, "max_rows": 10}
    assert evaluate(ir, inp("postgres__select_rows", args, grant_tool=g)).reasons[0].code == \
        "limit_exceeds_grant"
    g2 = {"tables": {"customers": ["id"]}, "max_rows": 100}
    assert evaluate(ir, inp("postgres__select_rows", args, grant_tool=g2)).outcome == "allow"
    args_bad = {**args, "columns": ["id", "email"]}
    assert evaluate(ir, inp("postgres__select_rows", args_bad, grant_tool=g2)).reasons[0].code == \
        "column_outside_grant"


def test_policy_limit_enforced(ir):
    tight = copy.deepcopy(ir)
    tight["limits"]["max_rows"] = 5
    args = {"table": "customers", "columns": ["id"], "filters": [], "limit": 50}
    d = evaluate(tight, inp("postgres__select_rows", args,
                            grant_tool={"tables": {"customers": ["id"]}, "max_rows": 100}))
    assert d.reasons[0].code == "limit_exceeds_policy"


def test_evaluation_is_deterministic(ir):
    i = inp("filesystem__read_file", {"path": "/public/a.txt"}, grant_tool=READ_GRANT)
    assert evaluate(ir, i) == evaluate(copy.deepcopy(ir), copy.deepcopy(i))


def test_evaluator_error_fails_closed(ir):
    broken = copy.deepcopy(ir)
    broken["rules"][0]["when"] = {"bogus": {}}
    d = evaluate_safe(broken, inp("filesystem__read_file", {"path": "/public/a"},
                                  grant_tool=READ_GRANT))
    assert d.outcome == "deny" and d.reasons[0].code == "evaluator_error"
    post = evaluate_safe(None, {"phase": "post"})  # type: ignore[arg-type]
    assert post.outcome == "withhold"


def test_step_budget_exceeded_fails_closed(ir, monkeypatch):
    import agent_boundary.policy.evaluator as ev

    monkeypatch.setattr(ev, "MAX_STEPS", 1)
    d = ev.evaluate_safe(ir, inp("filesystem__read_file", {"path": "/public/a"},
                                 grant_tool=READ_GRANT))
    assert d.outcome == "deny" and d.reasons[0].code == "evaluator_error"


def test_post_phase(ir):
    base = dict(grant_tool=READ_GRANT, phase="post")
    ok = evaluate(ir, inp("filesystem__read_file", {"path": "/public/a"}, **base,
                          result={"bytes": 10, "labels": []}))
    assert ok.outcome == "deliver"
    big = evaluate(ir, inp("filesystem__read_file", {"path": "/public/a"}, **base,
                           result={"bytes": 5000, "labels": []}))
    assert big.outcome == "withhold" and big.reasons[0].code == "result_exceeds_grant"
    secret = evaluate(ir, inp("filesystem__read_file", {"path": "/public/a"}, **base,
                              result={"bytes": 10, "labels": ["secret"]}))
    assert secret.outcome == "withhold" and "R5" in secret.rule_ids
    pii = evaluate(ir, inp("postgres__select_rows", {"table": "customers"}, grant_tool={},
                           phase="post", result={"bytes": 10, "labels": ["pii"]}))
    assert pii.outcome == "redact"
    huge = evaluate(ir, inp("postgres__select_rows", {"table": "customers"}, grant_tool={},
                            phase="post", result={"bytes": 10**9, "labels": []}))
    assert huge.outcome == "withhold" and huge.reasons[0].code == "result_too_large"
