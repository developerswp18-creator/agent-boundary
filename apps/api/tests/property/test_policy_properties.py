"""Property tests for the evaluator and compiler (GR-02, GR-03, PS-02, AZ-10)."""

from __future__ import annotations

import copy

import pytest

hypothesis = pytest.importorskip("hypothesis")
pytest.importorskip("jcs")
from agent_boundary.policy.compiler import compile_policy  # noqa: E402
from agent_boundary.policy.evaluator import evaluate, grant_violations  # noqa: E402
from hypothesis import given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

TOOLS = ["filesystem__read_file", "filesystem__write_file", "postgres__select_rows"]
PREFIXES = ["/a", "/a/b", "/c", "/"]

cond = st.one_of(
    st.just({"all": []}),
    st.builds(lambda ps: {"path_under": {"arg": "path", "prefixes": ps}},
              st.lists(st.sampled_from(PREFIXES), min_size=1, max_size=2)),
    st.builds(lambda ls: {"label_in": {"labels": ls}},
              st.lists(st.sampled_from(["x", "y"]), min_size=1, max_size=2, unique=True)),
)
rule = st.builds(
    lambda i, e, t, c: {"id": f"r{i}", "effect": e, "tools": t, "when": c},
    st.integers(0, 10**6), st.sampled_from(["allow", "deny", "require_approval"]),
    st.lists(st.sampled_from([*TOOLS, "*"]), min_size=1, max_size=3, unique=True), cond,
)
rules = st.lists(rule, min_size=0, max_size=8, unique_by=lambda r: r["id"])
call = st.fixed_dictionaries({
    "tool": st.sampled_from(TOOLS),
    "args": st.fixed_dictionaries({"path": st.sampled_from(["/a", "/a/b/x", "/c/d", "/z"])}),
    "labels": st.lists(st.sampled_from(["x", "y"]), unique=True),
})


def make(rs):
    return compile_policy({"schema": 1, "name": "p", "rules": rs}).ir


def inp(c, approved=False):
    return {"phase": "pre", "task": {"calls_used": 0}, "grant_tool": {},
            "call": {**c, "binding_hash": "b"},
            "approval": {"present": approved, "binding_hash": "b" if approved else None}}


@settings(max_examples=150, deadline=None)
@given(rules, call, st.booleans())
def test_deny_overrides_and_default_deny(rs, c, approved):
    d = evaluate(make(rs), inp(c, approved))
    matches = [r for r in make(rs)["rules"]
               if ("*" in r["tools"] or c["tool"] in r["tools"])]
    from agent_boundary.policy.evaluator import _Ctx, eval_condition

    ctx = _Ctx(inp(c))
    hit = [r for r in matches if eval_condition(r["when"], ctx)]
    if any(r["effect"] == "deny" for r in hit):
        assert d.outcome == "deny"
    elif not hit:
        assert d.outcome == "deny"
    if d.outcome == "allow":
        assert hit and not any(r["effect"] == "deny" for r in hit)


@settings(max_examples=100, deadline=None)
@given(rules, call, st.randoms())
def test_decision_independent_of_rule_order_and_deterministic(rs, c, rnd):
    shuffled = copy.deepcopy(rs)
    rnd.shuffle(shuffled)
    a, b = compile_policy({"schema": 1, "name": "p", "rules": rs}), compile_policy(
        {"schema": 1, "name": "p", "rules": shuffled})
    assert a.ir_hash == b.ir_hash
    assert evaluate(a.ir, inp(c)) == evaluate(b.ir, inp(c)) == evaluate(a.ir, inp(c))


@settings(max_examples=150, deadline=None)
@given(rules, call, st.lists(st.sampled_from(PREFIXES), min_size=1, max_size=2))
def test_effective_permission_is_intersection_of_grant_and_policy(rs, c, grant_prefixes):
    """AZ-10: an allow requires both the policy and the grant to permit the call."""
    from agent_boundary.policy.guards import normalize_prefix

    gp = [normalize_prefix(p) for p in grant_prefixes]
    grant = {"path_prefixes": gp}
    i = inp(c)
    i["grant_tool"] = grant
    d = evaluate(make(rs), i)
    if d.outcome == "allow":
        assert not grant_violations(c["tool"], c["args"], grant)
    if grant_violations(c["tool"], c["args"], grant):
        assert d.outcome == "deny"


@settings(max_examples=120, deadline=None)
@given(st.lists(st.sampled_from(PREFIXES), min_size=1, max_size=2),
       st.lists(st.sampled_from(PREFIXES[:3]), min_size=1, max_size=2),
       st.sampled_from(["allow", "require_approval"]))
def test_accepted_grants_are_never_denied_for_lack_of_policy_cover(grant_prefixes, rule_prefixes,
                                                                    effect):
    """AZ-01 and AZ-10: if the ceiling check accepts a grant, calls inside it match a rule."""
    from agent_boundary.policy.guards import normalize_prefix
    from agent_boundary.services.ceiling import GrantInvalidError, check_ceiling

    ir = compile_policy({"schema": 1, "name": "p", "rules": [{
        "id": "r", "effect": effect, "tools": ["filesystem__read_file"],
        "when": {"all": [{"path_under": {"arg": "path", "prefixes": rule_prefixes}}]}}]}).ir
    grant = {"tools": {"filesystem__read_file": {
        "path_prefixes": sorted({normalize_prefix(p) for p in grant_prefixes})}}}
    try:
        check_ceiling(grant, ir)
    except GrantInvalidError:
        return
    for prefix in grant["tools"]["filesystem__read_file"]["path_prefixes"]:
        path = prefix.rstrip("/") + "/x" if prefix != "/" else "/x"
        i = inp({"tool": "filesystem__read_file", "args": {"path": path}, "labels": []})
        i["grant_tool"] = grant["tools"]["filesystem__read_file"]
        d = evaluate(ir, i)
        assert d.outcome in ("allow", "require_approval"), (prefix, d)
