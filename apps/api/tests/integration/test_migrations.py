"""S-06: migrations upgrade from an empty database, downgrade, and upgrade again."""

from __future__ import annotations

import os
import subprocess
import sys
from urllib.parse import urlparse, urlunparse

import asyncpg
import pytest
from conftest import API_DIR, DB_URL

pytestmark = pytest.mark.integration


def run_alembic(url: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "AB_MIGRATION_DATABASE_URL": url}
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(API_DIR / "alembic.ini"), *args],
        cwd=API_DIR, env=env, check=False, capture_output=True, text=True)


async def test_upgrade_downgrade_upgrade_on_fresh_database():
    u = urlparse(DB_URL)
    admin = urlunparse(u._replace(scheme="postgresql"))
    fresh = urlunparse(u._replace(path="/ab_migration_test"))
    conn = await asyncpg.connect(admin)
    try:
        await conn.execute("DROP DATABASE IF EXISTS ab_migration_test")
        await conn.execute("CREATE DATABASE ab_migration_test")
    finally:
        await conn.close()
    for args in (("upgrade", "head"), ("downgrade", "base"), ("upgrade", "head")):
        r = run_alembic(fresh, *args)
        assert r.returncode == 0, f"alembic {' '.join(args)} failed: {r.stderr[-800:]}"
    c2 = await asyncpg.connect(urlunparse(u._replace(scheme="postgresql", path="/ab_migration_test")))
    try:
        tables = {r[0] for r in await c2.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
        assert {"events", "tasks", "approvals", "tool_calls", "decisions", "grants",
                "evidence_checkpoints", "ledger_state"} <= tables
        ledger = await c2.fetchrow("SELECT last_seq, length(last_hash) AS n FROM ledger_state")
        assert ledger["last_seq"] == 0 and ledger["n"] == 32
        triggers = {r[0] for r in await c2.fetch("SELECT tgname FROM pg_trigger WHERE NOT"
                                                 " tgisinternal")}
        assert {"events_append_only", "events_no_truncate", "checkpoints_append_only"} <= triggers
    finally:
        await c2.close()
