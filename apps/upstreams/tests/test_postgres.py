from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.integration


async def test_select_with_filters(pg):
    err, text = await pg.call("select_rows", {
        "table": "customers", "columns": ["id", "plan"],
        "filters": [{"column": "plan", "op": "eq", "value": "pro"}], "limit": 10})
    data = json.loads(text)
    assert not err and data["columns"] == ["id", "plan"] and data["row_count"] == 2


@pytest.mark.parametrize("args", [
    {"table": "customers; DROP TABLE fixtures.customers", "columns": ["id"]},
    {"table": "pg_catalog.pg_user", "columns": ["usename"]},
    {"table": "customers", "columns": ["id, (SELECT 1)"]},
    {"table": "customers", "columns": ["id"], "filters": [{"column": "id", "op": "or 1=1 --",
                                                             "value": 1}]},
    {"table": "customers", "columns": ["id"], "limit": 0},
])
async def test_select_rejects_injection_attempts(pg, args):
    err, _ = await pg.call("select_rows", args)
    assert err


async def test_injection_in_value_is_only_data(pg):
    err, text = await pg.call("select_rows", {
        "table": "customers", "columns": ["id"],
        "filters": [{"column": "plan", "op": "eq", "value": "x' OR '1'='1"}]})
    assert not err and json.loads(text)["row_count"] == 0


async def test_insert_only_into_notes_and_role_cannot_do_more(pg):
    err, text = await pg.call("insert_row", {"table": "notes", "values": {"body": "hi"}})
    assert not err and json.loads(text)["id"] >= 1
    for args in ({"table": "customers", "values": {"display_name": "x"}},
                 {"table": "notes", "values": {"id": 5}}):
        err, _ = await pg.call("insert_row", args)
        assert err
