from __future__ import annotations

import pytest
from agent_boundary.policy.document import PolicyInvalidError, validate_document
from policy_fixtures import policy


def ptrs(doc):
    return {i.pointer for i in validate_document(doc)}


def test_fixture_policy_is_valid():
    assert validate_document(policy()) == []


@pytest.mark.parametrize("mutate,pointer", [
    (lambda d: d.update(extra=1), "/extra"),
    (lambda d: d.update(schema=2), "/schema"),
    (lambda d: d.update(schema=True), "/schema"),
    (lambda d: d["rules"][0].update(effect="permit"), "/rules/0/effect"),
    (lambda d: d["rules"][0].update(bogus=1), "/rules/0/bogus"),
    (lambda d: d["rules"][0].update(tools=[]), "/rules/0/tools"),
    (lambda d: d["rules"][0].update(tools=["Bad Tool"]), "/rules/0/tools/0"),
    (lambda d: d["rules"][1].update(id="R1"), "/rules/1/id"),
    (lambda d: d["rules"][0].update(when={"nope": {}}), "/rules/0/when/nope"),
    (lambda d: d["rules"][0].update(when={"all": [], "any": []}), "/rules/0/when"),
    (lambda d: d["rules"][0].update(when={"result_bytes_le": {"value": 1}}),
     "/rules/0/when/result_bytes_le"),
    (lambda d: d["rules"][0].update(when={"path_under": {"arg": "path", "prefixes": ["/a/../b"]}}),
     "/rules/0/when/path_under/prefixes/0"),
    (lambda d: d["rules"][0].update(when={"arg_le": {"arg": "limit", "value": "3"}}),
     "/rules/0/when/arg_le/value"),
    (lambda d: d["rules"][4].update(effect="allow"), "/rules/4/effect"),
    (lambda d: d["limits"].update(max_rows=0), "/limits/max_rows"),
    (lambda d: d["limits"].update(unknown=1), "/limits/unknown"),
    (lambda d: d["catalog"]["tables"]["customers"]["columns"].update({"Bad Col": []}),
     "/catalog/tables/customers/columns/Bad Col"),
])
def test_invalid_documents_have_located_errors(mutate, pointer):
    d = policy()
    mutate(d)
    assert pointer in ptrs(d), ptrs(d)


def test_depth_and_rule_limits():
    d = policy()
    cond = {"all": []}
    for _ in range(12):
        cond = {"not": cond}
    d["rules"][0]["when"] = cond
    assert any("nesting" in i.message for i in validate_document(d))
    d = policy()
    d["rules"] = [{"id": f"r{i}", "effect": "deny", "tools": ["*"]} for i in range(501)]
    assert any("more than" in i.message for i in validate_document(d))
    assert validate_document([]) and validate_document("x")


def test_compile_rejects_invalid():
    pytest.importorskip("jcs")
    from agent_boundary.policy.compiler import compile_policy

    d = policy()
    d["rules"][0]["effect"] = "x"
    with pytest.raises(PolicyInvalidError):
        compile_policy(d)


def test_compile_is_order_independent_and_hash_changes_with_semantics():
    pytest.importorskip("jcs")
    import copy
    import random

    from agent_boundary.policy.compiler import compile_policy

    base = compile_policy(policy())
    rng = random.Random(7)
    for _ in range(25):
        d = copy.deepcopy(policy())
        rng.shuffle(d["rules"])
        for r in d["rules"]:
            rng.shuffle(r["tools"])
            for node in (r.get("when") or {}).get("all", []):
                if "path_under" in node:
                    rng.shuffle(node["path_under"]["prefixes"])
        d = dict(reversed(list(d.items())))
        assert compile_policy(d).ir_hash == base.ir_hash
    changed = policy()
    changed["rules"][0]["effect"] = "deny"
    assert compile_policy(changed).ir_hash != base.ir_hash
