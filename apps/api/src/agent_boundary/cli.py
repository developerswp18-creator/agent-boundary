"""Operator CLI: key generation, operator and agent bootstrap. Passwords never go in argv."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import secrets
import sys
from pathlib import Path

from agent_boundary.config import Settings
from agent_boundary.evidence.checkpoint import generate_key_file
from agent_boundary.persistence.db import Database
from agent_boundary.services import operators

DEV_ROLES = {
    "admin": {"admin"}, "author": {"policy_author"}, "publisher": {"policy_publisher"},
    "issuer": {"task_issuer"}, "approver": {"approver"}, "auditor": {"auditor"},
}


def _db() -> Database:
    return Database(os.environ["AB_DATABASE_URL"])


async def _create(username: str, roles: set[str], password: str) -> str:
    db = _db()
    try:
        return await operators.create_operator(db, username, password, roles)
    finally:
        await db.dispose()


async def _bootstrap_dev(out: Path) -> None:
    db = _db()
    lines = []
    try:
        for name, roles in DEV_ROLES.items():
            pw = secrets.token_urlsafe(18)
            await operators.create_operator(db, f"dev-{name}", pw, roles, actor="bootstrap-dev")
            lines.append(f"dev-{name}\t{pw}")
    finally:
        await db.dispose()
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")


async def _init_db() -> None:
    """Give the application role a password. Run once by the owner after migrations."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(os.environ["AB_MIGRATION_DATABASE_URL"])
    password = os.environ["AB_APP_DB_PASSWORD"]
    try:
        async with engine.begin() as conn:
            # ALTER ROLE does not accept bind parameters; the password is quoted by the server.
            quoted = (await conn.execute(text("SELECT quote_literal(:p)"), {"p": password})
                      ).scalar_one()
            await conn.exec_driver_sql(f"ALTER ROLE ab_app LOGIN PASSWORD {quoted}")
    finally:
        await engine.dispose()


async def _rotate(username: str, password: str) -> int:
    db = _db()
    try:
        return await operators.rotate_password(db, username, password)
    finally:
        await db.dispose()


async def _revoke(username: str) -> int:
    db = _db()
    try:
        return await operators.revoke_sessions(db, username)
    finally:
        await db.dispose()


async def _rotate_dev(out: Path) -> list[str]:
    """Rotate every dev-* operator. Writes new credentials to a NEW file (never overwrites)."""
    from sqlalchemy import text

    db = _db()
    lines: list[str] = []
    try:
        async with db.begin() as conn:
            names = [r[0] for r in (await conn.execute(text(
                "SELECT username FROM operators WHERE username LIKE 'dev-%' ORDER BY username"
            ))).all()]
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # refuse to overwrite
        with os.fdopen(fd, "w") as f:
            for name in names:
                pw = secrets.token_urlsafe(18)
                await operators.rotate_password(db, name, pw, actor="rotate-dev-credentials")
                f.write(f"{name}\t{pw}\n")
                lines.append(name)
    finally:
        await db.dispose()
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ab-admin")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen-key", help="create an Ed25519 signing key file (mode 0400)")
    g.add_argument("path", type=Path)
    c = sub.add_parser("create-operator", help="password from AB_ADMIN_PASSWORD or a prompt")
    c.add_argument("username")
    c.add_argument("--roles", required=True, help="comma separated")
    b = sub.add_parser("bootstrap-dev", help="create one dev operator per role (dev only)")
    b.add_argument("--out", type=Path, required=True, help="file to receive credentials (0600)")
    rp = sub.add_parser("rotate-password", help="new password from AB_ADMIN_PASSWORD or a prompt")
    rp.add_argument("username")
    rs = sub.add_parser("revoke-sessions", help="end all sessions of an operator")
    rs.add_argument("username")
    rd = sub.add_parser("rotate-dev-credentials",
                        help="new random passwords for all dev-* operators (dev only)")
    rd.add_argument("--out", type=Path, required=True, help="new file for credentials (0600)")
    sub.add_parser("check-config", help="validate environment configuration")
    sub.add_parser("init-db", help="enable login for the ab_app role (owner connection)")
    args = ap.parse_args(argv)
    if args.cmd == "gen-key":
        generate_key_file(args.path)
        print(f"wrote {args.path}")
    elif args.cmd == "create-operator":
        pw = os.environ.get("AB_ADMIN_PASSWORD") or getpass.getpass("password: ")
        oid = asyncio.run(_create(args.username, set(args.roles.split(",")), pw))
        print(oid)
    elif args.cmd == "rotate-password":
        pw = os.environ.get("AB_ADMIN_PASSWORD") or getpass.getpass("new password: ")
        print(f"rotated; {asyncio.run(_rotate(args.username, pw))} session(s) revoked")
    elif args.cmd == "revoke-sessions":
        print(f"{asyncio.run(_revoke(args.username))} session(s) revoked")
    elif args.cmd == "rotate-dev-credentials":
        names = asyncio.run(_rotate_dev(args.out))
        print(f"rotated {len(names)} operators; new credentials in {args.out} (not printed)")
    elif args.cmd == "bootstrap-dev":
        asyncio.run(_bootstrap_dev(args.out))
        print(f"credentials written to {args.out}")
    elif args.cmd == "init-db":
        asyncio.run(_init_db())
        print("ab_app role enabled")
    else:
        Settings()  # type: ignore[call-arg]
        print("configuration ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
