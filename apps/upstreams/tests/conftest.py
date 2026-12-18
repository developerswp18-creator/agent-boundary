from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest
from ab_upstreams.fixtures import apply_database_fixtures, build_file_tree
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

TEST_DB = os.environ.get("AB_TEST_DATABASE_URL", "")
UP_PASSWORD = "ci-only-upstream-password"


def conninfo(user: str, password: str) -> str:
    u = urlparse(TEST_DB.replace("+asyncpg", ""))
    return (f"host={u.hostname} port={u.port} dbname={u.path.lstrip('/')} "
            f"user={user} password={password}")


@pytest.fixture(scope="session")
def fixtures_root(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("fixtures")
    build_file_tree(root)
    return root


@pytest.fixture(scope="session")
def db_ready():
    if not TEST_DB:
        pytest.skip("AB_TEST_DATABASE_URL not set")
    u = urlparse(TEST_DB.replace("+asyncpg", ""))
    apply_database_fixtures(conninfo(u.username, u.password), UP_PASSWORD)


class Upstream:
    def __init__(self, module: str, env: dict[str, str], log: Path) -> None:
        self.params = StdioServerParameters(
            command=sys.executable, args=["-m", module], env={**env, "AB_UPSTREAM_LOG": str(log)})
        self.log = log

    def requests(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []

    async def call(self, tool: str, args: dict):
        async with stdio_client(self.params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            res = await s.call_tool(tool, args)
            text = "".join(c.text for c in res.content if getattr(c, "type", "") == "text")
            return res.is_error, text


@pytest.fixture
def fs(fixtures_root, tmp_path):
    return Upstream("ab_upstreams.filesystem_server", {"AB_FIXTURES_ROOT": str(fixtures_root)},
                    tmp_path / "fs.log")


@pytest.fixture
def pg(db_ready, tmp_path):
    url = conninfo("ab_upstream", UP_PASSWORD)
    return Upstream("ab_upstreams.postgres_server", {"AB_FIXTURES_DATABASE_URL": url},
                    tmp_path / "pg.log")
