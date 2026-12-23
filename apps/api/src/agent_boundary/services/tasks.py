"""Task-bound authority: issuance, authentication, expiry, revocation (authorization design)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from agent_boundary.config import Settings
from agent_boundary.domain.states import TASK_TRANSITIONS, TaskState, transition
from agent_boundary.evidence.canonical import canonical_bytes
from agent_boundary.persistence import ledger
from agent_boundary.persistence.db import Database
from agent_boundary.services import security
from agent_boundary.services.ceiling import GrantInvalidError, check_ceiling, validate_grant
from agent_boundary.services.policies import active_policy


class TaskError(Exception):
    def __init__(self, code: str, detail: str = "", status: int = 409) -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail, self.status = code, detail, status


@dataclass(frozen=True)
class TaskContext:
    """What the gateway knows about an authenticated task token."""

    task_id: str
    agent_id: str
    grant: dict[str, Any]
    grant_hash: str
    created_by: str
    budget: int
    state: str
    expired: bool


async def create_task(
    db: Database, settings: Settings, operator_id: str, *, agent_id: str, objective: str,
    grant_doc: Any, idempotency_key: str,
) -> dict[str, Any]:
    if not 8 <= len(idempotency_key) <= 128:
        raise TaskError("idempotency_key_invalid", "Idempotency-Key must be 8 to 128 characters",
                        422)
    try:
        grant = validate_grant(grant_doc, settings.max_task_ttl_s)
    except GrantInvalidError as exc:
        raise TaskError(exc.code, exc.detail, 422) from exc
    req_hash = hashlib.sha256(canonical_bytes(
        {"agent_id": agent_id, "objective": objective, "grant": grant})).hexdigest()
    async with db.begin() as conn:
        # Serialize requests that share (operator, key), across workers, for this transaction.
        # Without it two concurrent requests both miss the prior response, and the second fails
        # on the idempotency_keys primary key (HTTP 500) instead of returning the first result.
        await conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:o || '/' || :k,"
                                " 0))"), {"o": operator_id, "k": idempotency_key})
        prior = (await conn.execute(
            text("SELECT request_hash, response FROM idempotency_keys WHERE operator_id ="
                 " CAST(:o AS uuid) AND key = :k"), {"o": operator_id, "k": idempotency_key}
        )).one_or_none()
        if prior is not None:
            if prior[0] != req_hash:
                raise TaskError("idempotency_key_reuse", "key used with a different request", 422)
            return {**prior[1], "token": None, "token_already_issued": True}
        pol = await active_policy(conn)
        if pol is None:
            raise TaskError("no_active_policy", "activate a policy before issuing tasks", 409)
        try:
            check_ceiling(grant, pol.ir)
        except GrantInvalidError as exc:
            raise TaskError(exc.code, exc.detail, 422) from exc
        agent = (await conn.execute(
            text("SELECT name FROM agents WHERE id = CAST(:a AS uuid) AND NOT disabled"),
            {"a": agent_id})).scalar_one_or_none()
        if agent is None:
            raise TaskError("agent_not_found", status=404)
        if agent == RESERVED_AGENT:
            raise TaskError("agent_reserved", "this agent identity is used by the security"
                            " analyst only", 422)
        resp = await insert_task(conn, operator_id, agent_id, agent, objective, grant, pol.id)
        token = security.new_token(security.TASK_TOKEN_PREFIX)
        await conn.execute(
            text("INSERT INTO task_tokens (task_id, token_hash, expires_at) VALUES"
                 " (CAST(:t AS uuid), :h, CAST(:e AS timestamptz) + interval '1 day')"),
            {"t": resp["task_id"], "h": security.token_digest(token), "e": resp["expires_at"]})
        await conn.execute(
            text("INSERT INTO idempotency_keys (operator_id, key, request_hash, response)"
                 " VALUES (CAST(:o AS uuid), :k, :r, CAST(:resp AS jsonb))"),
            {"o": operator_id, "k": idempotency_key, "r": req_hash, "resp": json.dumps(resp)})
    return {**resp, "token": token, "token_already_issued": False}


# The security analyst's agent identity (services/analyst.py). Ordinary task issuance refuses it.
RESERVED_AGENT = "ab-security-analyst"


async def insert_task(conn: AsyncConnection, operator_id: str, agent_id: str, agent: str,
                      objective: str, grant: dict[str, Any], policy_version_id: str
                      ) -> dict[str, Any]:
    """Insert a validated, ceiling-checked grant and its task, and record ``task.created``.
    No token is minted here."""
    ghash = hashlib.sha256(canonical_bytes(grant)).hexdigest()
    gid = (await conn.execute(
        text("INSERT INTO grants (grant_doc, grant_hash) VALUES (CAST(:g AS jsonb), :h)"
             " RETURNING id::text"), {"g": json.dumps(grant), "h": ghash})).scalar_one()
    row = (await conn.execute(
        text("INSERT INTO tasks (agent_id, objective, state, grant_id, budget, created_by,"
             " expires_at) VALUES (CAST(:a AS uuid), :ob, 'active', CAST(:g AS uuid), :b,"
             " CAST(:o AS uuid), now() + make_interval(secs => :ttl)) RETURNING id::text,"
             " expires_at"),
        {"a": agent_id, "ob": objective[:2000], "g": gid, "b": grant["budget"]["max_calls"],
         "o": operator_id, "ttl": grant["ttl_seconds"]})).one()
    expires_iso = ledger.iso(row[1])
    await ledger.append(conn, [ledger.NewEvent(
        "task.created", "operator", operator_id,
        {"agent_id": agent_id, "agent": agent, "grant_hash": ghash, "budget":
         grant["budget"]["max_calls"], "expires_at": expires_iso,
         "policy_version_id": policy_version_id, "tools": sorted(grant["tools"])},
        task_id=row[0])])
    return {"task_id": row[0], "expires_at": expires_iso, "grant_hash": ghash,
            "policy_version_id": policy_version_id}


async def authenticate_token(db: Database, token: str | None) -> TaskContext | None:
    """Resolve a bearer token to its task. None for any unknown, expired or revoked token."""
    if not token or not token.startswith(security.TASK_TOKEN_PREFIX) or len(token) > 128:
        return None
    async with db.begin() as conn:
        row = (await conn.execute(
            text("SELECT t.id::text, t.agent_id::text, g.grant_doc, g.grant_hash,"
                 " t.created_by::text, t.budget, t.state, (t.expires_at <= now()),"
                 " (tt.expires_at <= now() OR tt.revoked_at IS NOT NULL) FROM task_tokens tt"
                 " JOIN tasks t ON t.id = tt.task_id JOIN grants g ON g.id = t.grant_id"
                 " WHERE tt.token_hash = :h"), {"h": security.token_digest(token)})).one_or_none()
    if row is None or row[8]:
        return None
    return TaskContext(row[0], row[1], row[2], row[3], row[4], row[5], row[6], bool(row[7]))


async def _end_task(conn: AsyncConnection, task_id: str, new_state: TaskState,
                    reason: str | None) -> dict[str, int] | None:
    """Move an active task to a terminal state and cancel its approvals. None if not active."""
    transition("task", TASK_TRANSITIONS, TaskState.ACTIVE, new_state)
    hit = (await conn.execute(
        text("UPDATE tasks SET state = :s, ended_at = now(), revoke_reason = :r WHERE id ="
             " CAST(:i AS uuid) AND state = 'active' RETURNING id"),
        {"s": new_state.value, "r": reason, "i": task_id})).first()
    if hit is None:
        return None
    cancelled = (await conn.execute(
        text("UPDATE approvals SET state = 'cancelled' WHERE task_id = CAST(:i AS uuid) AND"
             " state IN ('pending','approved') RETURNING id"), {"i": task_id})).all()
    return {"approvals_cancelled": len(cancelled)}


async def lazy_expire(conn: AsyncConnection, task_id: str) -> bool:
    due = (await conn.execute(
        text("SELECT 1 FROM tasks WHERE id = CAST(:i AS uuid) AND state = 'active' AND"
             " expires_at <= now() FOR UPDATE"), {"i": task_id})).first()
    if due is None:
        return False
    info = await _end_task(conn, task_id, TaskState.EXPIRED, "ttl elapsed")
    if info is None:
        return False
    await ledger.append(conn, [ledger.NewEvent("task.expired", "system", "sweeper", info,
                                               task_id=task_id)])
    return True


async def revoke_task(db: Database, operator_id: str, task_id: str, reason: str) -> dict[str, Any]:
    async with db.begin() as conn:
        exists = (await conn.execute(text("SELECT state FROM tasks WHERE id = CAST(:i AS uuid)"
                                          " FOR UPDATE"), {"i": task_id})).scalar_one_or_none()
        if exists is None:
            raise TaskError("task_not_found", status=404)
        info = await _end_task(conn, task_id, TaskState.REVOKED, reason[:500])
        if info is None:
            raise TaskError("task_not_active", f"task is {exists}", 409)
        await ledger.append(conn, [ledger.NewEvent(
            "task.revoked", "operator", operator_id, {**info, "reason": reason[:500]},
            task_id=task_id)])
    return {"task_id": task_id, "state": "revoked", **info}


async def sweep_expired(db: Database) -> list[str]:
    """Expire all due tasks; also expire stale approvals. Returns expired task ids."""
    async with db.begin() as conn:
        ids = [r[0] for r in (await conn.execute(
            text("SELECT id::text FROM tasks WHERE state = 'active' AND expires_at <= now()"
                 " LIMIT 100"))).all()]
    done = []
    for tid in ids:
        async with db.begin() as conn:
            if await lazy_expire(conn, tid):
                done.append(tid)
    async with db.begin() as conn:
        expired = (await conn.execute(
            text("UPDATE approvals SET state = 'expired' WHERE state IN ('pending','approved')"
                 " AND expires_at <= now() RETURNING id::text, task_id::text"))).all()
        if expired:
            await ledger.append(conn, [ledger.NewEvent(
                "approval.expired", "system", "sweeper", {"approval_id": r[0]}, task_id=r[1])
                for r in expired])
    return done


async def list_tasks(db: Database, limit: int = 100) -> list[dict[str, Any]]:
    async with db.begin() as conn:
        rows = (await conn.execute(
            text("SELECT t.id::text, a.name, t.state, t.budget, t.calls_used,"
                 " t.created_at::text, t.expires_at::text, t.objective FROM tasks t JOIN agents"
                 " a ON a.id = t.agent_id ORDER BY t.created_at DESC LIMIT :l"), {"l": limit}
        )).all()
    return [{"id": r[0], "agent": r[1], "state": r[2], "budget": r[3], "calls_used": r[4],
             "created_at": r[5], "expires_at": r[6], "objective": r[7]} for r in rows]


async def get_task(db: Database, task_id: str) -> dict[str, Any]:
    async with db.begin() as conn:
        r = (await conn.execute(
            text("SELECT t.id::text, a.name, t.state, t.budget, t.calls_used, t.created_at::text,"
                 " t.expires_at::text, t.objective, g.grant_doc, g.grant_hash, t.revoke_reason"
                 " FROM tasks t JOIN agents a ON a.id = t.agent_id JOIN grants g ON g.id ="
                 " t.grant_id WHERE t.id = CAST(:i AS uuid)"), {"i": task_id})).one_or_none()
    if r is None:
        raise TaskError("task_not_found", status=404)
    return {"id": r[0], "agent": r[1], "state": r[2], "budget": r[3], "calls_used": r[4],
            "created_at": r[5], "expires_at": r[6], "objective": r[7], "grant": r[8],
            "grant_hash": r[9], "revoke_reason": r[10]}
