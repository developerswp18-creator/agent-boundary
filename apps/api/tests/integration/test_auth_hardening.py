"""Sign-in throttling and idempotent task issuance under concurrency (Phase 005.2)."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import uuid

import httpx
import pytest
from agent_boundary.services import operators, throttle
from sqlalchemy import text
from stack import STD_GRANT

pytestmark = pytest.mark.integration


@contextlib.contextmanager
def limits(stack, **values):
    old = {k: getattr(stack.settings, k) for k in values}
    for k, v in values.items():
        setattr(stack.settings, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(stack.settings, k, v)


async def new_operator(stack, roles=("auditor",)) -> tuple[str, str]:
    name, pw = f"thr-{uuid.uuid4().hex[:8]}", uuid.uuid4().hex + "Aa1!"
    await operators.create_operator(stack.db, name, pw, set(roles), actor="test-setup")
    return name, pw


async def attempt(stack, user: str, pw: str, headers: dict | None = None) -> httpx.Response:
    async with httpx.AsyncClient(base_url=stack.base, timeout=30) as c:
        return await c.post("/v1/auth/login", json={"username": user, "password": pw},
                            headers=headers or {})


async def events_for(stack, etype: str, user: str) -> int:
    h = hashlib.sha256(user.encode()).hexdigest()[:16]
    async with stack.db.begin() as conn:
        return (await conn.execute(text(
            "SELECT count(*) FROM events WHERE type = :t AND envelope->'payload'->>'username_hash'"
            " = :h"), {"t": etype, "h": h})).scalar_one()


async def row(stack, key: str):
    async with stack.db.begin() as conn:
        return (await conn.execute(text(
            "SELECT attempts, locked_until IS NOT NULL FROM login_throttle WHERE key = :k"),
            {"k": key})).one_or_none()


async def test_normal_login_succeeds_and_clears_the_username_counter(stack):
    user, pw = await new_operator(stack)
    assert (await attempt(stack, user, "wrong")).status_code == 401
    assert (await row(stack, throttle.user_key(user)))[0] == 1
    r = await attempt(stack, user, pw)
    assert r.status_code == 200 and r.json()["username"] == user
    assert await row(stack, throttle.user_key(user)) is None


async def test_failed_attempts_are_bounded_then_refused_with_429(stack):
    user, pw = await new_operator(stack)
    with limits(stack, login_max_attempts=3, login_lockout_s=60):
        codes = [(await attempt(stack, user, "wrong")).status_code for _ in range(5)]
        locked = await attempt(stack, user, pw)  # correct password while locked: still refused
    assert codes == [401, 401, 401, 429, 429]
    assert locked.status_code == 429
    assert locked.json()["detail"]["code"] == "too_many_attempts"
    assert 0 < int(locked.headers["Retry-After"]) <= 60


async def test_unknown_and_known_usernames_are_throttled_identically(stack):
    user, _ = await new_operator(stack)
    ghost = f"ghost-{uuid.uuid4().hex[:8]}"
    with limits(stack, login_max_attempts=2, login_lockout_s=60):
        a = [await attempt(stack, user, "x") for _ in range(3)]
        b = [await attempt(stack, ghost, "x") for _ in range(3)]
    assert [r.status_code for r in a] == [r.status_code for r in b] == [401, 401, 429]
    assert a[0].json() == b[0].json() and a[2].json() == b[2].json()


async def test_lock_expires_and_a_legitimate_operator_recovers(stack):
    user, pw = await new_operator(stack)
    with limits(stack, login_max_attempts=2, login_lockout_s=1, login_window_s=1):
        for _ in range(3):
            await attempt(stack, user, "wrong")
        assert (await attempt(stack, user, pw)).status_code == 429
        await asyncio.sleep(2.2)
        assert (await attempt(stack, user, pw)).status_code == 200


async def test_concurrent_attempts_verify_exactly_the_limit_and_audit_is_bounded(stack):
    user, _ = await new_operator(stack)
    with limits(stack, login_max_attempts=4, login_lockout_s=60):
        results = await asyncio.gather(*(attempt(stack, user, f"wrong-{i}") for i in range(12)))
    codes = sorted(r.status_code for r in results)
    assert codes.count(401) == 4 and codes.count(429) == 8, codes
    # Ledger growth is bounded: one event per verified failure, one when the lock starts.
    assert await events_for(stack, "operator.login_failed", user) == 4
    assert await events_for(stack, "operator.login_throttled", user) == 1


async def test_address_limit_applies_across_usernames_behind_a_trusted_proxy(stack):
    users = [await new_operator(stack) for _ in range(4)]
    addr = f"203.0.113.{uuid.uuid4().int % 200 + 1}"
    with limits(stack, trusted_proxies=["127.0.0.1/32"], login_address_max_attempts=3,
                login_lockout_s=60):
        hdr = {"X-Forwarded-For": addr}
        codes = [(await attempt(stack, u, "wrong", hdr)).status_code for u, _ in users]
        other = await attempt(stack, users[3][0], users[3][1], {"X-Forwarded-For": "198.51.100.9"})
    assert codes == [401, 401, 401, 429]
    assert other.status_code == 200  # a different client address is unaffected


async def test_forwarded_for_from_an_untrusted_peer_is_ignored(stack):
    assert throttle.client_address("127.0.0.1", "203.0.113.5", []) == "127.0.0.1"
    assert throttle.client_address("10.0.0.2", "203.0.113.5, 10.0.0.1", ["10.0.0.0/8"]) \
        == "203.0.113.5"
    assert throttle.client_address("10.0.0.2", "10.0.0.3", ["10.0.0.0/8"]) == "10.0.0.2"
    user, pw = await new_operator(stack)
    with limits(stack, login_max_attempts=2, login_lockout_s=60):
        for i in range(3):  # rotating spoofed addresses must not bypass the username limit
            await attempt(stack, user, "wrong", {"X-Forwarded-For": f"192.0.2.{i}"})
        assert (await attempt(stack, user, pw)).status_code == 429


async def test_successful_logins_do_not_exhaust_the_address_counter(stack):
    user, pw = await new_operator(stack)
    with limits(stack, trusted_proxies=["127.0.0.1/32"], login_address_max_attempts=3):
        hdr = {"X-Forwarded-For": f"192.0.2.{uuid.uuid4().int % 200 + 20}"}
        codes = [(await attempt(stack, user, pw, hdr)).status_code for _ in range(6)]
    assert codes == [200] * 6


async def test_expired_counters_are_cleaned_up(stack):
    key = throttle.user_key(f"cleanup-{uuid.uuid4().hex[:8]}")
    async with stack.db.begin() as conn:
        await conn.execute(text(
            "INSERT INTO login_throttle (key, attempts, window_started) VALUES"
            " (:k, 2, now() - interval '1 hour')"), {"k": key})
        removed = await throttle.cleanup(conn, 300)
    assert removed >= 1 and await row(stack, key) is None


async def test_concurrent_task_issuance_with_one_idempotency_key_creates_one_task(stack):
    """Two requests with the same Idempotency-Key race; one task and one token result."""
    key = uuid.uuid4().hex
    body = {"agent_id": stack.agent_id, "objective": "idempotency race", "grant": STD_GRANT}
    client = stack.ops["issuer"]

    async def issue():
        return await client.req("POST", "/v1/tasks", json=body, headers={"Idempotency-Key": key})

    results = await asyncio.gather(*(issue() for _ in range(6)))
    detail = [(r.status_code, r.text[:120]) for r in results]
    assert all(r.status_code == 201 for r in results), detail
    ids = {r.json()["task_id"] for r in results}
    tokens = [r.json()["token"] for r in results if r.json()["token"]]
    assert len(ids) == 1 and len(tokens) == 1, detail
