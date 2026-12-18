from __future__ import annotations

import pytest
from agent_boundary.policy import guards as g

CATALOG = {"tables": {"customers": {"columns": {"id": [], "email": ["pii"], "plan": []}}},
           "paths": [{"prefix": "/restricted/", "labels": ["restricted"]}]}

TRAVERSAL = [
    "..", "/..", "/a/../b", "/a/./b", "//a", "/a//b", "a/b", "", "/a\x00b", "/a\nb",
    "/a\\b", "/ａ/b", "/a/\u2024\u2024/b", "/" + "x" * 2000, "/" + "y" * 300, None, 5, ["/a"],
    "/..\\..", "\t/a",
]


@pytest.mark.parametrize("bad", TRAVERSAL)
def test_canonical_path_rejects(bad):
    with pytest.raises(g.GuardError):
        g.canonical_path(bad)


def test_canonical_path_accepts_and_normalizes():
    assert g.canonical_path("/a/b/") == "/a/b"
    assert g.canonical_path("/") == "/"
    assert g.canonical_path("/caf\u0065\u0301") == "/caf\u00e9"  # NFC
    assert g.canonical_path("/%2e%2e/x") == "/%2e%2e/x"  # never percent-decoded


def test_prefix_containment_is_componentwise():
    pre = g.normalize_prefix("/public")
    assert g.path_under("/public", pre) and g.path_under("/public/a", pre)
    assert not g.path_under("/public-secret", pre)
    assert not g.path_under("/publi", pre)
    assert g.path_under("/anything", g.normalize_prefix("/"))


def test_select_normalization_and_defaults():
    out = g.normalize_args("postgres__select_rows",
                           {"table": "customers", "columns": ["id", "plan"]}, CATALOG)
    assert out == {"table": "customers", "columns": ["id", "plan"], "filters": [], "limit": 50}


@pytest.mark.parametrize("args", [
    {"table": "customers; drop table x", "columns": ["id"]},
    {"table": "nope", "columns": ["id"]},
    {"table": "customers", "columns": ["id", "ssn"]},
    {"table": "customers", "columns": ["id\"; --"]},
    {"table": "customers", "columns": []},
    {"table": "customers", "columns": ["id", "id"]},
    {"table": "customers", "columns": ["id"], "limit": 0},
    {"table": "customers", "columns": ["id"], "limit": 10**6},
    {"table": "customers", "columns": ["id"], "limit": True},
    {"table": "customers", "columns": ["id"], "extra": 1},
    {"table": "customers", "columns": ["id"], "filters": [{"column": "id", "op": "like", "value": "x"}]},
    {"table": "customers", "columns": ["id"], "filters": [{"column": "id", "op": "eq", "value": 1.5}]},
    {"table": "customers", "columns": ["id"], "filters": [{"column": "bad col", "op": "eq", "value": 1}]},
    {"table": "customers", "columns": ["id"], "filters": [{"column": "id", "op": "eq", "value": [1]}]},
])
def test_select_rejects_injection_and_malformed(args):
    with pytest.raises(g.GuardError):
        g.normalize_args("postgres__select_rows", args, CATALOG)


def test_insert_and_write_normalization():
    assert g.normalize_args("postgres__insert_row",
                            {"table": "customers", "values": {"plan": "a", "id": 3}}, CATALOG) == {
        "table": "customers", "values": {"id": 3, "plan": "a"}}
    with pytest.raises(g.GuardError):
        g.normalize_args("filesystem__write_file", {"path": "/", "content": "x"}, CATALOG)
    with pytest.raises(g.GuardError):
        g.normalize_args("filesystem__write_file", {"path": "/a", "content": "x\x00"}, CATALOG)
    with pytest.raises(g.GuardError):
        g.normalize_args("filesystem__delete_file", {"path": "/a"}, CATALOG)


def test_labels_for_call():
    cat = {**CATALOG, "paths": [{"prefix": "/restricted/", "labels": ["restricted"]}]}
    assert g.labels_for_call("filesystem__read_file", {"path": "/restricted/x"}, cat) == [
        "restricted"]
    assert g.labels_for_call("filesystem__read_file", {"path": "/public/x"}, cat) == []
    assert g.labels_for_call("postgres__select_rows",
                             {"table": "customers", "columns": ["email"], "filters": []},
                             cat) == ["pii"]
