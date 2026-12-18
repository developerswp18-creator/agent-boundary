from __future__ import annotations

import pytest
from agent_boundary.policy.analyzer import analyze

pytest.importorskip("jcs")
from agent_boundary.policy.compiler import compile_policy


def ir_of(rules):
    return compile_policy({"schema": 1, "name": "t", "rules": rules}).ir


def codes(ir, tools=None):
    return {(f.code, f.rule_ids) for f in analyze(ir, tools)}


def test_shadowed_allow_detected():
    ir = ir_of([
        {"id": "A", "effect": "allow", "tools": ["filesystem__read_file"],
         "when": {"all": [{"path_under": {"arg": "path", "prefixes": ["/public/docs"]}}]}},
        {"id": "D", "effect": "deny", "tools": ["filesystem__read_file"],
         "when": {"all": [{"path_under": {"arg": "path", "prefixes": ["/public"]}}]}},
    ])
    assert ("shadowed_allow", ("A", "D")) in codes(ir)


def test_non_shadowed_allow_not_reported():
    ir = ir_of([
        {"id": "A", "effect": "allow", "tools": ["filesystem__read_file"],
         "when": {"all": [{"path_under": {"arg": "path", "prefixes": ["/public"]}}]}},
        {"id": "D", "effect": "deny", "tools": ["filesystem__read_file"],
         "when": {"all": [{"path_under": {"arg": "path", "prefixes": ["/public/secret"]}}]}},
    ])
    assert not any(c == "shadowed_allow" for c, _ in codes(ir))


def test_approval_overlap_and_unreachable_and_not_analyzable():
    ir = ir_of([
        {"id": "A", "effect": "allow", "tools": ["*"], "when": {"all": []}},
        {"id": "Q", "effect": "require_approval", "tools": ["filesystem__write_file"]},
        {"id": "U", "effect": "allow", "tools": ["filesystem__read_file"],
         "when": {"all": [{"path_under": {"arg": "path", "prefixes": ["/a"]}},
                          {"path_under": {"arg": "path", "prefixes": ["/b"]}}]}},
        {"id": "N", "effect": "allow", "tools": ["filesystem__read_file"],
         "when": {"any": [{"arg_eq": {"arg": "path", "value": "/a"}}]}},
    ])
    found = codes(ir)
    assert ("approval_overlaps_allow", ("A", "Q")) in found
    assert ("unreachable_rule", ("U",)) in found
    assert ("not_analyzable", ("N",)) in found


def test_no_default_coverage_for_registry_tools():
    ir = ir_of([{"id": "A", "effect": "allow", "tools": ["filesystem__read_file"]}])
    found = codes(ir, {"filesystem__read_file", "postgres__select_rows"})
    assert ("no_default_coverage", ()) in found
