"""P-1: feature routers are registered, stay in their namespaces and never shadow each other.

Runs without a database connection.
"""

from __future__ import annotations

import pytest
from agent_boundary.api import routes as core_routes
from agent_boundary.api.app import create_app
from agent_boundary.api.deps import _iter_routes, route_declarations
from agent_boundary.api.routers import PREFIXES, READ_ONLY_PREFIXES, ROUTERS
from agent_boundary.config import Settings
from agent_boundary.evidence.checkpoint import generate_key_file


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    key = tmp_path_factory.mktemp("k") / "signing.key"
    generate_key_file(key)
    s = Settings(database_url="postgresql+asyncpg://x:y@127.0.0.1:1/none", signing_key_file=key)
    return create_app(s)


def _keys(router) -> set[str]:
    return {f"{m} {r.path}" for r in _iter_routes(router.routes) for m in (r.methods or ())
            if m not in ("HEAD", "OPTIONS")}


def _inside(path: str, prefixes: tuple[str, ...]) -> bool:
    return any(path == p or path.startswith(p + "/") for p in prefixes)


def test_every_feature_router_is_registered_with_the_app(app):
    names = [n for n, _ in ROUTERS]
    assert names == ["operations", "evidence", "agent", "analyst"]
    assert set(PREFIXES) == set(names)
    declared = set(route_declarations(app.api))
    for _name, router in ROUTERS:
        assert _keys(router) <= declared


def test_feature_routes_stay_in_their_namespace(app):
    for name, router in ROUTERS:
        for key in _keys(router):
            path = key.split(" ", 1)[1]
            assert _inside(path, PREFIXES[name]), f"{name} router route {key} is outside {PREFIXES[name]}"


def test_namespaces_do_not_overlap_each_other_or_core_routes():
    core = {k.split(" ", 1)[1] for k in _keys(core_routes.router)}
    areas = list(PREFIXES.items())
    for i, (a, pa) in enumerate(areas):
        for b, pb in areas[i + 1:]:
            for x in pa:
                assert not any(_inside(x, (y,)) or _inside(y, (x,)) for y in pb), (a, b, x)
        for p in pa:
            hits = [c for c in core if _inside(c, (p,))]
            assert not hits, f"core routes already use {a} namespace {p}: {hits}"


def test_no_route_is_registered_twice(app):
    seen: dict[str, int] = {}
    for r in _iter_routes(app.api.routes):
        for m in r.methods or ():
            seen[f"{m} {r.path}"] = seen.get(f"{m} {r.path}", 0) + 1
    assert [k for k, n in seen.items() if n > 1] == []


def test_read_only_namespaces_expose_only_get():
    for _name, router in ROUTERS:
        for key in _keys(router):
            method, path = key.split(" ", 1)
            if _inside(path, READ_ONLY_PREFIXES):
                assert method == "GET", f"{key} is in a read-only namespace"
