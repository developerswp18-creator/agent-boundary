"""Credential rotation invalidates sessions without leaking secrets or touching evidence."""

from __future__ import annotations

import uuid

import httpx
import pytest
from agent_boundary.services import operators
from stack import OperatorClient

pytestmark = pytest.mark.integration


async def test_rotation_ends_sessions_and_old_password_stops_working(stack):
    name = f"rot-{uuid.uuid4().hex[:8]}"
    old, new = "old-password-" + uuid.uuid4().hex, "new-password-" + uuid.uuid4().hex
    await operators.create_operator(stack.db, name, old, {"auditor"})
    a = await OperatorClient(stack.base, name, old).login()
    b = await OperatorClient(stack.base, name, old).login()
    assert (await a.req("GET", "/v1/auth/me")).status_code == 200
    ended = await operators.rotate_password(stack.db, name, new, actor="test")
    assert ended == 2
    assert (await a.req("GET", "/v1/auth/me")).status_code == 401  # sessions invalidated
    assert (await b.req("GET", "/v1/auth/me")).status_code == 401
    async with httpx.AsyncClient(base_url=stack.base) as c:
        bad = await c.post("/v1/auth/login", json={"username": name, "password": old})
        good = await c.post("/v1/auth/login", json={"username": name, "password": new})
    assert bad.status_code == 401 and good.status_code == 200
    for secret in (old, new):
        assert await stack.scalar("SELECT count(*) FROM events WHERE envelope::text LIKE :p",
                                  p=f"%{secret}%") == 0
        assert await stack.scalar("SELECT count(*) FROM operators WHERE password_hash LIKE :p",
                                  p=f"%{secret}%") == 0
    ev = await stack.scalar("SELECT payload FROM (SELECT envelope->'payload' AS payload FROM"
                            " events WHERE type = 'operator.password_rotated' ORDER BY seq DESC"
                            " LIMIT 1) t")
    assert ev["sessions_revoked"] == 2 and "password" not in " ".join(ev)
    await a.http.aclose()
    await b.http.aclose()


async def test_rotation_never_modifies_existing_evidence(stack):
    n0 = await stack.scalar("SELECT count(*) FROM events")
    h0 = await stack.scalar("SELECT encode(event_hash, 'hex') FROM events WHERE seq = 1")
    name = f"rot-{uuid.uuid4().hex[:8]}"
    await operators.create_operator(stack.db, name, "initial-password-12345", {"auditor"})
    await operators.rotate_password(stack.db, name, "another-password-12345")
    assert await stack.scalar("SELECT count(*) FROM events") > n0  # append only
    assert await stack.scalar("SELECT encode(event_hash, 'hex') FROM events WHERE seq = 1") == h0


async def test_unknown_operator_and_weak_password_are_rejected(stack):
    with pytest.raises(operators.OperatorError):
        await operators.rotate_password(stack.db, "does-not-exist", "long-enough-password-1")
    with pytest.raises(operators.OperatorError):
        await operators.rotate_password(stack.db, "does-not-exist", "short")
    with pytest.raises(operators.OperatorError):
        await operators.revoke_sessions(stack.db, "does-not-exist")
