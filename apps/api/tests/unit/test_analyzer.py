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


def test_label_dependent_deny_is_explicitly_uncertain_not_conflict_free():
    """R4-style rule: deny on a data label. Never silently classified as conflict-free."""
    ir = ir_of([
        {"id": "A", "effect": "allow", "tools": ["filesystem__read_file"],
         "when": {"all": [{"path_under": {"arg": "path", "prefixes": ["/public"]}}]}},
        {"id": "R4", "effect": "deny", "tools": ["*"],
         "when": {"any": [{"label_in": {"labels": ["restricted"]}}]}},
    ])
    findings = analyze(ir)
    codes_ = {(f.code, f.rule_ids) for f in findings}
    assert ("not_analyzable", ("R4",)) in codes_
    assert ("possibly_shadowed_allow", ("A", "R4")) in codes_
    assert not any(f.code == "shadowed_allow" for f in findings)  # not provable, so not claimed
    msg = next(f.message for f in findings if f.code == "not_analyzable")
    assert "label_in" in msg or "any" in msg


def test_any_of_path_prefixes_is_merged_and_remains_exact():
    ir = ir_of([
        {"id": "A", "effect": "allow", "tools": ["filesystem__read_file"],
         "when": {"all": [{"path_under": {"arg": "path", "prefixes": ["/a/x"]}}]}},
        {"id": "D", "effect": "deny", "tools": ["filesystem__read_file"],
         "when": {"any": [{"path_under": {"arg": "path", "prefixes": ["/a"]}},
                          {"path_under": {"arg": "path", "prefixes": ["/b"]}}]}},
    ])
    found = codes(ir)
    assert ("shadowed_allow", ("A", "D")) in found
    assert not any(c == "not_analyzable" for c, _ in found)


def test_possible_overlap_when_an_approval_rule_has_unsupported_conditions():
    ir = ir_of([
        {"id": "A", "effect": "allow", "tools": ["filesystem__write_file"]},
        {"id": "Q", "effect": "require_approval", "tools": ["filesystem__write_file"],
         "when": {"all": [{"arg_le": {"arg": "limit", "value": 5}}]}},
    ])
    found = codes(ir)
    assert ("possible_overlap", ("A", "Q")) in found
    assert ("not_analyzable", ("Q",)) in found
    assert not any(c == "approval_overlaps_allow" for c, _ in found)


def test_disjoint_tools_never_report_overlap_even_with_unsupported_conditions():
    ir = ir_of([
        {"id": "A", "effect": "allow", "tools": ["filesystem__read_file"]},
        {"id": "Q", "effect": "require_approval", "tools": ["postgres__insert_row"],
         "when": {"any": [{"label_in": {"labels": ["pii"]}}]}},
    ])
    assert not any(c in ("possible_overlap", "approval_overlaps_allow") for c, _ in codes(ir))
