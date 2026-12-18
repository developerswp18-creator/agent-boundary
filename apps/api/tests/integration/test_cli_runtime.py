"""The administration CLI against a real PostgreSQL as the application role (ST-01)."""

from __future__ import annotations

import asyncio
import os
import stat
import uuid
from urllib.parse import urlparse

import httpx
import pytest
from agent_boundary import cli, runtime_config
from agent_boundary.services import operators
from sqlalchemy import text
from stack import OperatorClient

pytestmark = pytest.mark.integration
APP_PW = "A:p@ss/w#rd?%41&=+ x"  # URL-reserved characters on purpose


@pytest.fixture
async def app_env(stack, monkeypatch):
    """Give the ab_app role a hard password and point the CLI at the database by components."""
    async with stack.db.begin() as conn:
        quoted = (await conn.execute(text("SELECT quote_literal(:p)"), {"p": APP_PW})).scalar_one()
        await conn.exec_driver_sql(f"ALTER ROLE ab_app LOGIN PASSWORD {quoted}")
    u = urlparse(os.environ["AB_TEST_DATABASE_URL"].replace("+asyncpg", ""))
    for k, v in {"AB_DB_HOST": u.hostname, "AB_DB_PORT": str(u.port), "AB_DB_NAME": u.path.lstrip("/"),
                 "AB_APP_DB_PASSWORD": APP_PW}.items():
        monkeypatch.setenv(k, v)
    for k in ("AB_DATABASE_URL", "AB_DB_USER", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    yield
    async with stack.db.begin() as conn:
        await conn.exec_driver_sql("ALTER ROLE ab_app NOLOGIN")


async def run_cli(*argv: str) -> int:
    return await asyncio.to_thread(cli.main, list(argv))


async def test_rotate_dev_credentials_through_the_cli_as_the_app_role(stack, app_env, tmp_path, capsys):
    sfx = uuid.uuid4().hex[:6]
    names = [f"dev-rot{sfx}a", f"dev-rot{sfx}b"]
    pws = {}
    for n in names:
        pws[n] = "initial-" + uuid.uuid4().hex
        await operators.create_operator(stack.db, n, pws[n], {"auditor"})
    old = await OperatorClient(stack.base, names[0], pws[names[0]]).login()
    assert (await old.req("GET", "/v1/auth/me")).status_code == 200
    keyfile_hash = await stack.scalar("SELECT encode(event_hash,'hex') FROM events WHERE seq = 1")
    n_events = await stack.scalar("SELECT count(*) FROM events")

    out = tmp_path / "new-creds.tsv"
    assert await run_cli("rotate-dev-credentials", "--out", str(out)) == 0
    shown = capsys.readouterr()
    new = dict(ln.split("\t") for ln in out.read_text().splitlines())
    assert stat.S_IMODE(out.stat().st_mode) == 0o600  # safe permissions
    for secret in [*new.values(), *pws.values(), APP_PW]:
        assert secret not in shown.out + shown.err  # never printed

    assert (await old.req("GET", "/v1/auth/me")).status_code == 401  # session invalidated
    async with httpx.AsyncClient(base_url=stack.base) as c:
        bad = await c.post("/v1/auth/login", json={"username": names[0], "password": pws[names[0]]})
        good = await c.post("/v1/auth/login", json={"username": names[0], "password": new[names[0]]})
    assert bad.status_code == 401 and good.status_code == 200
    # existing evidence is untouched and only extended
    assert await stack.scalar("SELECT encode(event_hash,'hex') FROM events WHERE seq = 1") == keyfile_hash
    assert await stack.scalar("SELECT count(*) FROM events") > n_events
    # a second run into the same file must refuse and change nothing
    before = out.read_text()
    assert await run_cli("rotate-dev-credentials", "--out", str(out)) == 3
    assert out.read_text() == before
    await old.http.aclose()


async def test_cli_runs_as_the_app_role_not_the_owner(stack, app_env):
    url = runtime_config.app_database_url()
    assert "ab_app" in url
    from agent_boundary.persistence.db import Database

    db = Database(url)
    try:
        async with db.begin() as conn:
            who = (await conn.execute(text("SELECT current_user"))).scalar_one()
            assert who == "ab_app"
            with pytest.raises(Exception, match=r"permission denied|not permitted"):
                await conn.execute(text("UPDATE events SET type = type"))
    finally:
        await db.dispose()


async def test_missing_password_is_a_sanitized_error_not_an_owner_fallback(stack, app_env, monkeypatch,
                                                                            capsys):
    monkeypatch.delenv("AB_APP_DB_PASSWORD")
    monkeypatch.setenv("POSTGRES_PASSWORD", "owner-secret-fallback-check")
    assert await run_cli("revoke-sessions", "dev-nobody") == 2
    err = capsys.readouterr().err
    assert "owner-secret-fallback-check" not in err and "AB_APP_DB_PASSWORD" in err


async def test_rotate_password_for_one_operator_and_revoke_sessions(stack, app_env, monkeypatch, capsys):
    name = f"dev-one{uuid.uuid4().hex[:6]}"
    await operators.create_operator(stack.db, name, "initial-password-12345", {"auditor"})
    c = await OperatorClient(stack.base, name, "initial-password-12345").login()
    assert await run_cli("revoke-sessions", name) == 0
    assert (await c.req("GET", "/v1/auth/me")).status_code == 401
    monkeypatch.setenv("AB_ADMIN_PASSWORD", "brand-new-password-98765")
    assert await run_cli("rotate-password", name) == 0
    assert "brand-new-password-98765" not in capsys.readouterr().out
    async with httpx.AsyncClient(base_url=stack.base) as h:
        ok = await h.post("/v1/auth/login", json={"username": name,
                                                  "password": "brand-new-password-98765"})
    assert ok.status_code == 200
    await c.http.aclose()
