"""O2: every route must declare its authorization. Runs without a database connection."""

from __future__ import annotations

import pytest
from agent_boundary.api.app import create_app
from agent_boundary.api.deps import route_declarations
from agent_boundary.config import Settings
from agent_boundary.evidence.checkpoint import generate_key_file

EXPECTED_PUBLIC = {
    "POST /v1/auth/login", "GET /v1/health/live", "GET /v1/health/ready", "GET /metrics",
}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    key = tmp_path_factory.mktemp("k") / "signing.key"
    generate_key_file(key)
    s = Settings(database_url="postgresql+asyncpg://x:y@127.0.0.1:1/none", signing_key_file=key)
    return create_app(s)


def test_every_route_declares_authorization(app):
    decls = route_declarations(app.api)
    kinds = sorted({type(r).__name__ for r in app.api.routes})
    assert decls, f"no routes found; route types: {kinds}; count={len(app.api.routes)}"
    missing = sorted(k for k, v in decls.items() if v == "MISSING")
    assert not missing, f"routes without an authorization declaration: {missing}"
    assert len(decls) > 30


def test_public_routes_are_exactly_the_expected_set(app):
    decls = route_declarations(app.api)
    public = {k for k, v in decls.items() if v == "public"}
    assert public == EXPECTED_PUBLIC


def test_privileged_actions_are_role_restricted(app):
    d = route_declarations(app.api)
    assert d["POST /v1/approvals/{approval_id}/decision"] == "approver"
    assert d["POST /v1/tasks"] == "task_issuer"
    assert d["POST /v1/tasks/{task_id}/revoke"] == "task_issuer"
    assert d["POST /v1/policies/{pid}/publish"] == "policy_publisher"
    assert d["POST /v1/policy-activations"] == "policy_publisher"
    assert d["POST /v1/policies"] == "policy_author"
    assert d["POST /v1/upstreams"] == "admin"
    assert d["POST /v1/upstreams/tools/{qualified}/pin"] == "admin"
    assert d["POST /v1/evidence/exports"] == "admin,auditor"
