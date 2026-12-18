"""Controlled PostgreSQL MCP upstream over the synthetic ``fixtures`` schema.

No raw SQL is exposed. Identifiers come from this module's own allow-list and are quoted
with psycopg.sql; values are bound parameters. The database role has SELECT on two tables
and INSERT on one, so even a bug here cannot reach the application schema.
"""

from __future__ import annotations

import json
import os
from typing import Any

import psycopg
from mcp.server.mcpserver import MCPServer
from psycopg import sql

from ab_upstreams._common import log_request

mcp = MCPServer("postgres")

READABLE: dict[str, set[str]] = {
    "customers": {"id", "display_name", "email", "plan", "is_test_record"},
    "notes": {"id", "body", "created_at"},
}
INSERTABLE: dict[str, set[str]] = {"notes": {"body"}}
OPS = {"eq": "=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
MAX_ROWS = 1000


def _connect(read_only: bool) -> psycopg.Connection[Any]:
    url = os.environ.get("AB_FIXTURES_DATABASE_URL")
    if not url:
        raise RuntimeError("AB_FIXTURES_DATABASE_URL is not set")
    options = "-c statement_timeout=5000"
    if read_only:
        options += " -c default_transaction_read_only=on"
    return psycopg.connect(url, connect_timeout=5, options=options)


@mcp.tool()
def select_rows(table: str, columns: list[str], filters: list[dict[str, Any]] | None = None,
                limit: int = 50) -> str:
    """Select rows from an allow-listed fixtures table. Returns JSON columns and rows."""
    log_request("select_rows", table=table)
    if table not in READABLE:
        raise ValueError("table not allowed")
    if not columns or any(c not in READABLE[table] for c in columns):
        raise ValueError("column not allowed")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_ROWS:
        raise ValueError("limit out of range")
    where, params = [], []
    for f in filters or []:
        if f.get("column") not in READABLE[table] or f.get("op") not in OPS:
            raise ValueError("filter not allowed")
        where.append(sql.SQL("{} {} %s").format(sql.Identifier(f["column"]),
                                                sql.SQL(OPS[f["op"]])))
        params.append(f["value"])
    query = sql.SQL("SELECT {cols} FROM {tbl}{where} ORDER BY 1 LIMIT %s").format(
        cols=sql.SQL(", ").join(sql.Identifier(c) for c in columns),
        tbl=sql.Identifier("fixtures", table),
        where=(sql.SQL(" WHERE ") + sql.SQL(" AND ").join(where)) if where else sql.SQL(""),
    )
    with _connect(read_only=True) as conn:
        rows = conn.execute(query, [*params, limit]).fetchall()
    return json.dumps({"columns": columns, "rows": [list(r) for r in rows],
                       "row_count": len(rows)}, default=str, separators=(",", ":"))


@mcp.tool()
def insert_row(table: str, values: dict[str, Any]) -> str:
    """Insert one row into an allow-listed fixtures table. Returns the new id."""
    log_request("insert_row", table=table)
    if table not in INSERTABLE:
        raise ValueError("table not insertable")
    if not values or any(c not in INSERTABLE[table] for c in values):
        raise ValueError("column not allowed")
    cols = sorted(values)
    query = sql.SQL("INSERT INTO {tbl} ({cols}) VALUES ({ph}) RETURNING id").format(
        tbl=sql.Identifier("fixtures", table),
        cols=sql.SQL(", ").join(sql.Identifier(c) for c in cols),
        ph=sql.SQL(", ").join(sql.Placeholder() for _ in cols),
    )
    with _connect(read_only=False) as conn:
        new_id = conn.execute(query, [values[c] for c in cols]).fetchone()
        conn.commit()
    return json.dumps({"id": new_id[0] if new_id else None})


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
