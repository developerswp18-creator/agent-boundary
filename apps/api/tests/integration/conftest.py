"""Integration fixtures: a real PostgreSQL, real migrations, real signer."""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys

import pytest
import pytest_asyncio
from agent_boundary.evidence.signer import Signer
from agent_boundary.persistence.db import Database
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

API_DIR = pathlib.Path(__file__).resolve().parents[2]
DB_URL = os.environ.get("AB_TEST_DATABASE_URL", "")


def alembic(*args: str) -> None:
    env = {**os.environ, "AB_MIGRATION_DATABASE_URL": DB_URL}
    subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(API_DIR / "alembic.ini"), *args],
        cwd=API_DIR, env=env, check=True, capture_output=True, text=True,
    )


@pytest.fixture(scope="session", autouse=True)
def migrated():
    if not DB_URL:
        yield
        return
    alembic("upgrade", "head")
    yield


@pytest_asyncio.fixture(scope="session")
async def db(migrated):
    database = Database(DB_URL)
    yield database
    await database.dispose()


@pytest_asyncio.fixture(scope="session")
async def signer(db):
    s = Signer.from_key(Ed25519PrivateKey.generate())
    async with db.begin() as conn:
        await s.register(conn)
    return s


@pytest_asyncio.fixture(scope="session")
async def stack(migrated, tmp_path_factory):
    from stack import Stack

    st = Stack()
    await st.start(tmp_path_factory.mktemp("stack"), DB_URL)
    yield st
    await st.stop()
