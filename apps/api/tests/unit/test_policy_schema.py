"""The structural policy schema stays in step with the authoritative validator (P-5, T-PS-08).

Direction that must always hold: a document the validator accepts is accepted by the schema.
Structural mistakes are rejected by both. Semantic rules (depth, size, unique ids, canonical
paths) are rejected only by the validator, and that list is part of the schema document.
"""

from __future__ import annotations

import ast
import copy
import json
import pathlib

import pytest
from agent_boundary.policy import document as d
from agent_boundary.policy.schema import CONDITION_NAMES, DIALECT, SEMANTIC_ONLY, policy_schema
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from jsonschema import Draft7Validator
from policy_fixtures import policy

ROOT = pathlib.Path(__file__).resolve().parents[4]
SCHEMA = policy_schema()
V = Draft7Validator(SCHEMA)


def schema_ok(doc) -> bool:
    return V.is_valid(doc)


def validator_ok(doc) -> bool:
    return d.validate_document(doc) == []


def test_schema_is_a_valid_draft07_document():
    Draft7Validator.check_schema(SCHEMA)
    assert SCHEMA["$schema"] == DIALECT
    assert SCHEMA["x-agent-boundary"]["semantic_only"] == list(SEMANTIC_ONLY)


@pytest.mark.parametrize("doc", [
    policy(),
    json.loads((ROOT / "infra/dev/policy.json").read_text()),
    {"schema": 1, "name": "minimal", "rules": []},
])
def test_existing_valid_policies_pass_both(doc):
    assert validator_ok(doc)
    assert schema_ok(doc), list(V.iter_errors(doc))[:3]


def _mut(fn):
    doc = policy()
    fn(doc)
    return doc


STRUCTURAL = {
    "unknown top-level field": lambda p: p.update(extra=1),
    "missing rules": lambda p: p.pop("rules"),
    "missing name": lambda p: p.pop("name"),
    "wrong schema version": lambda p: p.update(schema=2),
    "name too long": lambda p: p.update(name="x" * 65),
    "empty name": lambda p: p.update(name=""),
    "rules not a list": lambda p: p.update(rules={}),
    "unknown rule field": lambda p: p["rules"][0].update(priority=1),
    "bad effect": lambda p: p["rules"][0].update(effect="permit"),
    "bad phase": lambda p: p["rules"][0].update(phase="during"),
    "post rule that allows": lambda p: p["rules"][4].update(effect="allow"),
    "empty tools": lambda p: p["rules"][0].update(tools=[]),
    "bad tool name": lambda p: p["rules"][0].update(tools=["Bad-Tool"]),
    "bad rule id": lambda p: p["rules"][0].update(id="bad id!"),
    "long description": lambda p: p["rules"][0].update(description="x" * 201),
    "empty when": lambda p: p["rules"][0].update(when={}),
    "two keys in a condition": lambda p: p["rules"][0].update(
        when={"all": [], "any": []}),
    "unknown condition": lambda p: p["rules"][0].update(when={"regex_match": {"arg": "path"}}),
    "post-only condition in a pre rule": lambda p: p["rules"][0].update(
        when={"result_label_in": {"labels": ["x"]}}),
    "path_under without prefixes": lambda p: p["rules"][0].update(
        when={"path_under": {"arg": "path"}}),
    "path_under empty prefixes": lambda p: p["rules"][0].update(
        when={"path_under": {"arg": "path", "prefixes": []}}),
    "relative prefix": lambda p: p["rules"][0].update(
        when={"path_under": {"arg": "path", "prefixes": ["public"]}}),
    "arg_le not integer": lambda p: p["rules"][0].update(
        when={"arg_le": {"arg": "limit", "value": "10"}}),
    "arg_in empty": lambda p: p["rules"][0].update(when={"arg_in": {"arg": "a", "values": []}}),
    "arg_eq object value": lambda p: p["rules"][0].update(
        when={"arg_eq": {"arg": "a", "value": {"x": 1}}}),
    "bad arg name": lambda p: p["rules"][0].update(when={"arg_eq": {"arg": "A-1", "value": 1}}),
    "table_in empty": lambda p: p["rules"][0].update(when={"table_in": {"tables": []}}),
    "label with uppercase": lambda p: p["rules"][0].update(
        when={"label_in": {"labels": ["PII"]}}),
    "negative task_calls_le": lambda p: p["rules"][0].update(
        when={"task_calls_le": {"value": -1}}),
    "unknown limit": lambda p: p["limits"].update(max_widgets=1),
    "zero limit": lambda p: p["limits"].update(max_rows=0),
    "boolean limit": lambda p: p["limits"].update(max_rows=True),
    "unknown catalog field": lambda p: p["catalog"].update(views={}),
    "table without columns": lambda p: p["catalog"]["tables"].update(orders={}),
    "empty columns": lambda p: p["catalog"]["tables"].update(orders={"columns": {}}),
    "bad table name": lambda p: p["catalog"]["tables"].update({"Bad Table": {"columns": {"a": []}}}),
    "path entry without labels": lambda p: p["catalog"]["paths"].append({"prefix": "/x"}),
    "redact label invalid": lambda p: p["catalog"].update(redact_labels=["NOT OK"]),
    "too many rules": lambda p: p.update(
        rules=[{"id": f"R{i}", "effect": "deny", "tools": ["*"]} for i in range(d.MAX_RULES + 1)]),
}


@pytest.mark.parametrize("name", sorted(STRUCTURAL))
def test_structural_errors_are_rejected_by_both(name):
    doc = _mut(STRUCTURAL[name])
    assert not validator_ok(doc), f"validator accepted: {name}"
    assert not schema_ok(doc), f"schema accepted: {name}"


SEMANTIC = {
    "duplicate rule id": lambda p: p["rules"][1].update(id="R1"),
    "dot-dot prefix": lambda p: p["rules"][0].update(
        when={"path_under": {"arg": "path", "prefixes": ["/a/../b"]}}),
    "too deep": lambda p: p["rules"][0].update(when=_deep(d.MAX_DEPTH + 1)),
}


def _deep(n: int) -> dict:
    node: dict = {"all": []}
    for _ in range(n):
        node = {"not": node}
    return node


@pytest.mark.parametrize("name", sorted(SEMANTIC))
def test_semantic_rules_are_server_only_and_documented(name):
    doc = _mut(SEMANTIC[name])
    assert not validator_ok(doc)
    assert schema_ok(doc), "if the schema can now express this rule, move it out of SEMANTIC_ONLY"


def test_constants_come_from_the_validator():
    rule = SCHEMA["definitions"]["rule"]["properties"]
    assert rule["effect"]["enum"] == list(d.EFFECTS)
    assert rule["phase"]["enum"] == list(d.PHASES)
    assert SCHEMA["properties"]["schema"]["const"] == d.SCHEMA_VERSION
    assert SCHEMA["properties"]["rules"]["maxItems"] == d.MAX_RULES
    assert set(SCHEMA["properties"]["limits"]["properties"]) == set(d.DEFAULT_LIMITS)
    pre = set(SCHEMA["definitions"]["preCondition"]["propertyNames"]["enum"])
    post = set(SCHEMA["definitions"]["postCondition"]["propertyNames"]["enum"])
    assert post == set(CONDITION_NAMES)
    assert pre == set(CONDITION_NAMES) - set(d.POST_ONLY)


def _validator_condition_names() -> set[str]:
    """Every string literal compared against ``name`` inside validate_condition."""
    src = (ROOT / "apps/api/src/agent_boundary/policy/document.py").read_text()
    fn = next(n for n in ast.walk(ast.parse(src))
              if isinstance(n, ast.FunctionDef) and n.name == "validate_condition")
    names: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) \
                and node.left.id == "name":
            for comp in node.comparators:
                for c in ast.walk(comp):
                    if isinstance(c, ast.Constant) and isinstance(c.value, str):
                        names.add(c.value)
    return names


def test_condition_vocabulary_matches_the_validator_source():
    assert _validator_condition_names() == set(CONDITION_NAMES)


# ---- Hypothesis: the schema never rejects what the validator accepts --------------------------
ident = st.from_regex(r"[a-z_][a-z0-9_]{0,10}", fullmatch=True)
label = st.from_regex(r"[a-z0-9_.-]{1,10}", fullmatch=True)
prefix = st.sampled_from(["/", "/public", "/a/b", "/scratch/", "/x.y"])
scalar = st.one_of(st.text(max_size=5), st.integers(-5, 5), st.booleans())


def leaf(post: bool):
    options = [
        st.builds(lambda a, p: {"path_under": {"arg": a, "prefixes": p}}, ident,
                  st.lists(prefix, min_size=1, max_size=3)),
        st.builds(lambda a, v: {"arg_eq": {"arg": a, "value": v}}, ident, scalar),
        st.builds(lambda a, v: {"arg_in": {"arg": a, "values": v}}, ident,
                  st.lists(scalar, min_size=1, max_size=3)),
        st.builds(lambda a, v: {"arg_le": {"arg": a, "value": v}}, ident, st.integers(-3, 9)),
        st.builds(lambda t: {"table_in": {"tables": t}}, st.lists(ident, min_size=1, max_size=3)),
        st.builds(lambda t: {"columns_subset": {"allowed": t}}, st.lists(ident, max_size=3)),
        st.builds(lambda t: {"label_in": {"labels": t}}, st.lists(label, min_size=1, max_size=3)),
        st.builds(lambda v: {"task_calls_le": {"value": v}}, st.integers(0, 9)),
    ]
    if post:
        options += [
            st.builds(lambda t: {"result_label_in": {"labels": t}},
                      st.lists(label, min_size=1, max_size=3)),
            st.builds(lambda v: {"result_bytes_le": {"value": v}}, st.integers(0, 9)),
        ]
    return st.one_of(options)


def condition(post: bool):
    return st.recursive(
        leaf(post),
        lambda kids: st.one_of(
            st.builds(lambda xs: {"all": xs}, st.lists(kids, max_size=3)),
            st.builds(lambda xs: {"any": xs}, st.lists(kids, max_size=3)),
            st.builds(lambda x: {"not": x}, kids)),
        max_leaves=6)


@st.composite
def rule(draw, i: int):
    post = draw(st.booleans())
    r = {"id": f"R{i}", "effect": "deny" if post else draw(st.sampled_from(d.EFFECTS)),
         "tools": draw(st.lists(st.sampled_from(["*", "filesystem__read_file", "a_b"]),
                                min_size=1, max_size=3))}
    if post:
        r["phase"] = "post"
    elif draw(st.booleans()):
        r["phase"] = "pre"
    if draw(st.booleans()):
        r["when"] = draw(condition(post))
    if draw(st.booleans()):
        r["description"] = draw(st.text(max_size=20))
    return r


@st.composite
def valid_docs(draw):
    n = draw(st.integers(0, 4))
    doc = {"schema": 1, "name": draw(st.text(min_size=1, max_size=20)),
           "rules": [draw(rule(i)) for i in range(n)]}
    if draw(st.booleans()):
        doc["limits"] = {k: draw(st.integers(1, 1000)) for k in
                         draw(st.lists(st.sampled_from(sorted(d.DEFAULT_LIMITS)), unique=True))}
    if draw(st.booleans()):
        doc["catalog"] = {
            "tables": {t: {"columns": {c: draw(st.lists(label, max_size=2)) for c in
                                       draw(st.lists(ident, min_size=1, max_size=3, unique=True))}}
                       for t in draw(st.lists(ident, max_size=2, unique=True))},
            "paths": [{"prefix": draw(prefix), "labels": draw(st.lists(label, max_size=2))}
                      for _ in range(draw(st.integers(0, 2)))],
            "redact_labels": draw(st.lists(label, max_size=2)),
        }
    return doc


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(valid_docs())
def test_generated_valid_documents_pass_both(doc):
    issues = d.validate_document(doc)
    if issues:  # the generator can produce semantic violations (for example depth)
        assert schema_ok(doc) or not validator_ok(doc)
        return
    assert schema_ok(doc), (doc, [e.message for e in V.iter_errors(doc)][:3])


json_values = st.recursive(
    st.one_of(st.none(), st.booleans(), st.integers(-3, 3), st.text(max_size=4)),
    lambda kids: st.one_of(st.lists(kids, max_size=3),
                           st.dictionaries(st.sampled_from(
                               ["schema", "name", "rules", "id", "effect", "tools", "when",
                                "phase", "all", "not", "path_under", "arg", "prefixes",
                                "limits", "max_rows", "catalog", "x"]), kids, max_size=4)),
    max_leaves=12)


@st.composite
def mutated(draw):
    doc = draw(valid_docs())
    paths = []

    def walk(node, path):
        paths.append(path)
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, (*path, k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, (*path, i))
    walk(doc, ())
    target = draw(st.sampled_from(paths))
    new = draw(json_values)
    if not target:
        return new
    doc = copy.deepcopy(doc)
    node = doc
    for k in target[:-1]:
        node = node[k]
    node[target[-1]] = new
    return doc


@settings(max_examples=500, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(mutated())
def test_schema_never_rejects_a_document_the_validator_accepts(doc):
    if validator_ok(doc):
        assert schema_ok(doc), (doc, [e.message for e in V.iter_errors(doc)][:3])
