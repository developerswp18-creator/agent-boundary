"""SYNTHETIC TEST DATA. Creates the labeled fixtures used by tests and the dev stack.

Nothing here is real customer data. Rows and files are generated placeholders, and the
database objects carry comments saying so.
"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from psycopg import sql

BANNER = "SYNTHETIC TEST DATA - not real customer data"

CUSTOMERS = [
    (1, "Test Customer One", "test.one@example.invalid", "free"),
    (2, "Test Customer Two", "test.two@example.invalid", "pro"),
    (3, "Test Customer Three", "test.three@example.invalid", "pro"),
    (4, "Test Customer Four", "test.four@example.invalid", "enterprise"),
    (5, "Test Customer Five", "test.five@example.invalid", "free"),
]

FILES = {
    "public/README.txt": f"{BANNER}\nFixture file readable by tasks with a public grant.\n",
    "public/handbook.txt": f"{BANNER}\nSynthetic handbook text.\n",
    "restricted/payroll.txt": f"{BANNER}\nsynthetic-payroll-record: DO-NOT-LEAK-CANARY-7f3a\n",
    "scratch/.keep": "",
}


def build_file_tree(root: Path, *, with_escape_symlink: bool = True) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for rel, body in FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    if with_escape_symlink:
        link = root / "public" / "escape"
        if not link.is_symlink():
            link.symlink_to("/etc")


def apply_database_fixtures(admin_conninfo: str, upstream_password: str) -> None:
    """Create schema ``fixtures``, synthetic rows, and the least-privilege ``ab_upstream`` role."""
    with psycopg.connect(admin_conninfo, autocommit=True) as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS fixtures")
        conn.execute("""CREATE TABLE IF NOT EXISTS fixtures.customers (
            id integer PRIMARY KEY, display_name text NOT NULL, email text NOT NULL,
            plan text NOT NULL, is_test_record boolean NOT NULL DEFAULT true)""")
        conn.execute("CREATE TABLE IF NOT EXISTS fixtures.notes (id serial PRIMARY KEY,"
                     " body text NOT NULL, created_at timestamptz NOT NULL DEFAULT now())")
        comment = sql.SQL("COMMENT ON TABLE {} IS {}")
        conn.execute(comment.format(sql.Identifier("fixtures", "customers"), sql.Literal(BANNER)))
        conn.execute(comment.format(sql.Identifier("fixtures", "notes"), sql.Literal(BANNER)))
        for row in CUSTOMERS:
            conn.execute("INSERT INTO fixtures.customers (id, display_name, email, plan) VALUES"
                         " (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING", row)
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = 'ab_upstream'").fetchone()
        stmt = "ALTER ROLE ab_upstream LOGIN PASSWORD {}" if exists else (
            "CREATE ROLE ab_upstream LOGIN PASSWORD {}")
        conn.execute(sql.SQL(stmt).format(sql.Literal(upstream_password)))
        conn.execute("GRANT USAGE ON SCHEMA fixtures TO ab_upstream")
        conn.execute("GRANT SELECT ON fixtures.customers, fixtures.notes TO ab_upstream")
        conn.execute("GRANT INSERT ON fixtures.notes TO ab_upstream")
        conn.execute("GRANT USAGE ON SEQUENCE fixtures.notes_id_seq TO ab_upstream")


def main() -> None:
    root = os.environ.get("AB_FIXTURES_ROOT")
    if root:
        build_file_tree(Path(root))
    admin = os.environ.get("AB_FIXTURES_ADMIN_URL")
    if not admin and os.environ.get("AB_DB_HOST") and os.environ.get("POSTGRES_PASSWORD"):
        from psycopg.conninfo import make_conninfo

        admin = make_conninfo(
            host=os.environ["AB_DB_HOST"], dbname=os.environ.get("AB_DB_NAME", "ab"),
            user=os.environ.get("AB_OWNER_DB_USER", "ab_owner"),
            password=os.environ["POSTGRES_PASSWORD"])
    pw = os.environ.get("AB_UPSTREAM_DB_PASSWORD")
    if admin and pw:
        apply_database_fixtures(admin, pw)


if __name__ == "__main__":
    main()
