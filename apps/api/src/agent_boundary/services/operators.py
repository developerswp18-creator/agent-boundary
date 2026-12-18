"""Operators, roles and server-side sessions."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from sqlalchemy import text

from agent_boundary.persistence import ledger
from agent_boundary.persistence.db import Database
from agent_boundary.services import security

ROLES = frozenset(
    {"admin", "policy_author", "policy_publisher", "task_issuer", "approver", "auditor"}
)


@dataclass(frozen=True)
class Operator:
    id: str
    username: str
    roles: frozenset[str]
    session_digest: bytes = b""


class OperatorError(Exception):
    pass


async def create_operator(db: Database, username: str, password: str, roles: set[str],
                          actor: str = "cli") -> str:
    if not roles or not roles <= ROLES:
        raise OperatorError(f"roles must be a non-empty subset of {sorted(ROLES)}")
    if len(password) < 12:
        raise OperatorError("password must be at least 12 characters")
    pw = await security.hash_password(password)
    async with db.begin() as conn:
        oid = (
            await conn.execute(
                text("INSERT INTO operators (username, password_hash, roles) VALUES (:u, :p, :r)"
                     " RETURNING id::text"),
                {"u": username, "p": pw, "r": sorted(roles)},
            )
        ).scalar_one()
        await ledger.append(conn, [ledger.NewEvent(
            "operator.created", "system", actor, {"operator_id": oid, "roles": sorted(roles)})])
    return str(oid)


async def login(
    db: Database, username: str, password: str, ttl_s: int
) -> tuple[str, Operator] | None:
    async with db.begin() as conn:
        row = (
            await conn.execute(
                text("SELECT id::text, password_hash, roles, disabled FROM operators"
                     " WHERE username = :u"), {"u": username})
        ).one_or_none()
    ok = await security.verify_password(row[1] if row else None, password)
    ok = ok and row is not None and not row[3]
    uhash = hashlib.sha256(username.encode()).hexdigest()[:16]
    if not ok or row is None:
        async with db.begin() as conn:
            await ledger.append(conn, [ledger.NewEvent(
                "operator.login_failed", "system", "auth", {"username_hash": uhash})])
        return None
    token = security.new_token(security.SESSION_PREFIX)
    digest = security.token_digest(token)
    async with db.begin() as conn:
        await conn.execute(
            text("INSERT INTO operator_sessions (operator_id, token_hash, expires_at) VALUES"
                 " (CAST(:o AS uuid), :h, now() + make_interval(secs => :t))"),
            {"o": row[0], "h": digest, "t": ttl_s},
        )
        await ledger.append(conn, [ledger.NewEvent(
            "operator.login", "operator", row[0], {"username_hash": uhash})])
    return token, Operator(row[0], username, frozenset(row[2]), digest)


async def session_operator(db: Database, token: str | None) -> Operator | None:
    if not token or not token.startswith(security.SESSION_PREFIX) or len(token) > 128:
        return None
    digest = security.token_digest(token)
    async with db.begin() as conn:
        row = (
            await conn.execute(
                text("SELECT o.id::text, o.username, o.roles FROM operator_sessions s JOIN"
                     " operators o ON o.id = s.operator_id WHERE s.token_hash = :h AND"
                     " s.revoked_at IS NULL AND s.expires_at > now() AND NOT o.disabled"),
                {"h": digest})
        ).one_or_none()
    return Operator(row[0], row[1], frozenset(row[2]), digest) if row else None


async def logout(db: Database, op: Operator) -> None:
    async with db.begin() as conn:
        await conn.execute(text("UPDATE operator_sessions SET revoked_at = now() WHERE"
                                " token_hash = :h"), {"h": op.session_digest})


async def revoke_sessions(db: Database, username: str, actor: str = "cli") -> int:
    """Invalidate every active session of an operator. Returns how many were revoked."""
    async with db.begin() as conn:
        row = (await conn.execute(text("SELECT id::text FROM operators WHERE username = :u"),
                                  {"u": username})).one_or_none()
        if row is None:
            raise OperatorError("operator not found")
        n = (await conn.execute(
            text("UPDATE operator_sessions SET revoked_at = now() WHERE operator_id ="
                 " CAST(:o AS uuid) AND revoked_at IS NULL RETURNING id"), {"o": row[0]})).all()
        await ledger.append(conn, [ledger.NewEvent(
            "operator.sessions_revoked", "system", actor,
            {"operator_id": row[0], "count": len(n)})])
    return len(n)


async def rotate_password(db: Database, username: str, new_password: str,
                          actor: str = "cli") -> int:
    """Replace an operator's password and invalidate their sessions in one transaction.

    The event records who rotated what and how many sessions ended, never the password.
    """
    if len(new_password) < 12:
        raise OperatorError("password must be at least 12 characters")
    pw = await security.hash_password(new_password)
    async with db.begin() as conn:
        row = (await conn.execute(
            text("UPDATE operators SET password_hash = :p WHERE username = :u RETURNING"
                 " id::text"), {"p": pw, "u": username})).one_or_none()
        if row is None:
            raise OperatorError("operator not found")
        ended = (await conn.execute(
            text("UPDATE operator_sessions SET revoked_at = now() WHERE operator_id ="
                 " CAST(:o AS uuid) AND revoked_at IS NULL RETURNING id"), {"o": row[0]})).all()
        await ledger.append(conn, [ledger.NewEvent(
            "operator.password_rotated", "system", actor,
            {"operator_id": row[0], "sessions_revoked": len(ended)})])
    return len(ended)
