from __future__ import annotations

import os

import pytest

TEST_DB = os.environ.get("AB_TEST_DATABASE_URL")


def pytest_collection_modifyitems(config, items):
    if TEST_DB:
        return
    skip = pytest.mark.skip(reason="AB_TEST_DATABASE_URL not set (needs PostgreSQL)")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)
