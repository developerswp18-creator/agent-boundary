"""Phase 005.1 shared contracts exercised through the real API."""

from __future__ import annotations

import copy
import uuid

import httpx
import pytest
from jsonschema import Draft7Validator
from stack import POLICY

pytestmark = pytest.mark.integration

ROLE_USERS = ["admin", "author", "publisher", "issuer", "approver", "auditor"]


async def test_policy_schema_is_served_to_every_role_and_requires_a_session(stack):
    for who in ROLE_USERS:
        r = await stack.ops[who].req("GET", "/v1/policies/schema")
        assert r.status_code == 200, (who, r.text)
        assert r.headers["content-type"].startswith("application/schema+json")
        body = r.json()
        assert body["$schema"] == "http://json-schema.org/draft-07/schema#"
        Draft7Validator.check_schema(body)
        me = await stack.ops[who].ok("GET", "/v1/auth/me")
        assert me["access"]["GET /v1/policies/schema"] is True
    async with httpx.AsyncClient(base_url=stack.base) as anon:
        r = await anon.get("/v1/policies/schema")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "unauthenticated"


async def test_schema_path_is_not_captured_by_the_policy_id_route(stack):
    r = await stack.ops["auditor"].req("GET", "/v1/policies/schema")
    assert "rules" in r.json()["properties"]
    missing = await stack.ops["auditor"].req("GET", f"/v1/policies/{uuid.uuid4()}")
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "policy_not_found"


async def test_served_schema_accepts_what_the_server_accepts_and_rejects_structure(stack):
    schema = (await stack.ops["author"].req("GET", "/v1/policies/schema")).json()
    v = Draft7Validator(schema)
    good = copy.deepcopy(POLICY)
    good["name"] = f"schema-check-{uuid.uuid4().hex[:6]}"
    created = await stack.ops["author"].ok("POST", "/v1/policies",
                                           json={"key": f"sc-{uuid.uuid4().hex[:6]}", "document": good})
    assert created["issues"] == [] and v.is_valid(good)
    bad = copy.deepcopy(POLICY)
    bad["rules"][0]["priority"] = 1
    res = await stack.ops["author"].ok("POST", "/v1/policies",
                                       json={"key": f"sc-{uuid.uuid4().hex[:6]}", "document": bad})
    assert res["issues"] and not v.is_valid(bad)
