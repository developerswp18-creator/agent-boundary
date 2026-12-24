"""Migration 0006: the application role can save policy test cases (PS-08 under ab_app).

Runs on its own fresh database. At revision 0005 the exact statement used by
``services/policies.add_test`` fails for ``ab_app`` (the defect seen in the compose stack); at
0006 it inserts once and updates in place; downgrade restores the 0005 privileges exactly.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from urllib.parse import urlparse, urlunparse

import asyncpg
import pytest
from conftest import API_DIR, DB_URL

pytestmark = pytest.mark.integration

DB = "ab_migration_0006"
UPSERT = ("INSERT INTO policy_tests (policy_version_id, name, input, expected_outcome) VALUES"
          " ($1::uuid, $2, $3::jsonb, $4) ON CONFLICT (policy_version_id, name) DO UPDATE SET"
          " input = EXCLUDED.input, expected_outcome = EXCLUDED.expected_outcome")
PRIVS = ("SELECT table_name, column_name, privilege_type FROM information_schema.column_privileges"
         " WHERE grantee = $1 UNION SELECT table_name, '*', privilege_type FROM"
         " information_schema.role_table_grants WHERE grantee = $1")


def alembic(url: str, *args: str) -> None:
    env = {**os.environ, "AB_MIGRATION_DATABASE_URL": url}
    r = subprocess.run([sys.executable, "-m", "alembic", "-c", str(API_DIR / "alembic.ini"), *args],
                       cwd=API_DIR, env=env, check=False, capture_output=True, text=True)
    assert r.returncode == 0, f"alembic {' '.join(args)}: {r.stderr[-800:]}"


@pytest.fixture()
async def fresh():
    u = urlparse(DB_URL)
    admin = await asyncpg.connect(urlunparse(u._replace(scheme="postgresql")))
    try:
        await admin.execute(f"DROP DATABASE IF EXISTS {DB}")
        await admin.execute(f"CREATE DATABASE {DB}")
    finally:
        await admin.close()
    yield (urlunparse(u._replace(path=f"/{DB}")),
           urlunparse(u._replace(scheme="postgresql", path=f"/{DB}")))
    admin = await asyncpg.connect(urlunparse(u._replace(scheme="postgresql")))
    try:
        await admin.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
    finally:
        await admin.close()


async def as_role(conn: asyncpg.Connection, role: str, sql: str, *args: object) -> str | None:
    """Run one statement as ``role`` in a rolled-back transaction. Returns the error, if any."""
    tr = conn.transaction()
    await tr.start()
    try:
        await conn.execute(f"SET LOCAL ROLE {role}")
        await conn.execute(sql, *args)
        return None
    except asyncpg.PostgresError as exc:
        return f"{type(exc).__name__}: {exc}"
    finally:
        await tr.rollback()


async def privileges(conn: asyncpg.Connection, role: str) -> set[tuple[str, str, str]]:
    return {(r[0], r[1], r[2]) for r in await conn.fetch(PRIVS, role)}


async def test_0006_lets_the_app_role_save_policy_tests_and_nothing_else(fresh):
    url, pg = fresh
    alembic(url, "upgrade", "0005")
    c = await asyncpg.connect(pg)
    try:
        pid = await c.fetchval(
            "INSERT INTO policy_versions (policy_key, version, document, status) VALUES"
            " ('k', 1, '{}'::jsonb, 'draft') RETURNING id::text")
        inp = json.dumps({"tool": "filesystem__read_file", "arguments": {"path": "/public/a"}})

        # Reproduction at 0005: the add_test statement is refused for ab_app, even on first insert.
        err = await as_role(c, "ab_app", UPSERT, pid, "case", inp, "deny")
        assert err is not None and "InsufficientPrivilege" in err and "policy_tests" in err
        before = {"ab_app": await privileges(c, "ab_app"),
                  "ab_evidence": await privileges(c, "ab_evidence")}
    finally:
        await c.close()

    alembic(url, "upgrade", "head")
    c = await asyncpg.connect(pg)
    try:
        after = await privileges(c, "ab_app")
        assert after - before["ab_app"] == {("policy_tests", "input", "UPDATE"),
                                            ("policy_tests", "expected_outcome", "UPDATE")}
        assert before["ab_app"] <= after
        assert await privileges(c, "ab_evidence") == before["ab_evidence"]
        assert not await c.fetchval("SELECT has_table_privilege('ab_app', 'policy_tests',"
                                    " 'UPDATE')")
        for col, expected in (("input", True), ("expected_outcome", True), ("name", False),
                              ("policy_version_id", False), ("id", False),
                              ("created_at", False)):
            assert await c.fetchval("SELECT has_column_privilege('ab_app', 'policy_tests', $1,"
                                    " 'UPDATE')", col) is expected, col

        # First insert, then a same-name save updates the one row in place.
        await c.execute("SET ROLE ab_app")
        await c.execute(UPSERT, pid, "case", inp, "deny")
        first = await c.fetchrow("SELECT id, created_at FROM policy_tests WHERE"
                                 " policy_version_id = $1::uuid AND name = 'case'", pid)
        inp2 = json.dumps({"tool": "filesystem__read_file", "arguments": {"path": "/public/b"}})
        await c.execute(UPSERT, pid, "case", inp2, "allow")
        rows = await c.fetch("SELECT id, created_at, input, expected_outcome FROM policy_tests"
                             " WHERE policy_version_id = $1::uuid", pid)
        assert len(rows) == 1
        assert rows[0]["id"] == first["id"] and rows[0]["created_at"] == first["created_at"]
        assert json.loads(rows[0]["input"])["arguments"]["path"] == "/public/b"
        assert rows[0]["expected_outcome"] == "allow"
        await c.execute("RESET ROLE")

        # No new rights on the identity columns, and no delete.
        for sql in ("UPDATE policy_tests SET name = 'renamed'",
                    "UPDATE policy_tests SET policy_version_id = gen_random_uuid()",
                    "UPDATE policy_tests SET created_at = now()",
                    "DELETE FROM policy_tests"):
            err = await as_role(c, "ab_app", sql)
            assert err is not None and "InsufficientPrivilege" in err, sql
        # A role without policy rights stays refused.
        err = await as_role(c, "ab_evidence", UPSERT, pid, "other", inp, "deny")
        assert err is not None and "InsufficientPrivilege" in err
    finally:
        await c.close()

    # Downgrade restores the 0005 privileges exactly (the defect returns), upgrade fixes it again.
    alembic(url, "downgrade", "0005")
    c = await asyncpg.connect(pg)
    try:
        assert await privileges(c, "ab_app") == before["ab_app"]
        err = await as_role(c, "ab_app", UPSERT, pid, "case", inp, "deny")
        assert err is not None and "InsufficientPrivilege" in err
    finally:
        await c.close()

    # Clean install from an empty database to head includes the grant.
    alembic(url, "downgrade", "base")
    alembic(url, "upgrade", "head")
    c = await asyncpg.connect(pg)
    try:
        assert await c.fetchval("SELECT has_column_privilege('ab_app', 'policy_tests', 'input',"
                                " 'UPDATE')")
        assert not await c.fetchval("SELECT has_column_privilege('ab_app', 'policy_tests',"
                                    " 'name', 'UPDATE')")
    finally:
        await c.close()
