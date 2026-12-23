"""Agent runs as operators see them: create, list, read, cancel (agent-runtime design section 4).

The run is always subordinate to an existing task. Creating a run grants nothing: the task's
grant, the active policy and the approval rules decide every tool call through the gateway.
Only the operator who issued the task may start a run on it.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from agent_boundary.agent import provider as provider_mod
from agent_boundary.config import Settings
from agent_boundary.domain.states import AGENT_RUN_TERMINAL, AgentRunState
from agent_boundary.persistence import ledger
from agent_boundary.persistence.db import Database
from agent_boundary.services.operators import Operator
from agent_boundary.services.tasks import RESERVED_AGENT

LIVE = ("queued", "awaiting_model", "awaiting_tool", "awaiting_approval")
READ_ALL_ROLES = frozenset({"admin", "auditor", "approver"})


class AgentRunError(Exception):
    def __init__(self, code: str, detail: str = "", status: int = 409) -> None:
        super().__init__(code)
        self.code, self.detail, self.status = code, detail, status


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


_RUN_COLS = (
    "r.id::text, r.task_id::text, r.agent_id::text, a.name, r.created_by::text, op.username,"
    " r.objective, r.state, r.code, r.provider, r.model, r.max_model_requests, r.max_tool_calls,"
    " r.model_requests, r.tool_calls, r.prompt_tokens, r.completion_tokens, r.cancel_requested,"
    " r.approval_id::text, r.final_answer, r.deadline_at, r.created_at, r.updated_at,"
    " r.finished_at, t.state, t.budget, t.calls_used, t.expires_at, r.recoveries, r.kind"
)
_RUN_FROM = (" FROM agent_runs r JOIN agents a ON a.id = r.agent_id JOIN operators op ON op.id ="
             " r.created_by JOIN tasks t ON t.id = r.task_id")


def _iso(v: Any) -> str | None:
    return None if v is None else ledger.iso(v)


def _row(r: Any) -> dict[str, Any]:
    return {
        "id": r[0], "task_id": r[1], "agent_id": r[2], "agent": r[3], "created_by": r[4],
        "created_by_username": r[5], "objective": r[6], "state": r[7], "code": r[8],
        "provider": r[9], "model": r[10],
        "limits": {"max_model_requests": r[11], "max_tool_calls": r[12]},
        "usage": {"model_requests": r[13], "tool_calls": r[14], "prompt_tokens": r[15],
                  "completion_tokens": r[16]},
        "cancel_requested": r[17], "approval_id": r[18], "final_answer": r[19],
        "deadline_at": _iso(r[20]), "created_at": _iso(r[21]), "updated_at": _iso(r[22]),
        "finished_at": _iso(r[23]),
        "task": {"state": r[24], "budget": r[25], "calls_used": r[26],
                 "expires_at": _iso(r[27])},
        "recoveries": r[28],
        "kind": r[29],
        "terminal": r[7] in {s.value for s in AGENT_RUN_TERMINAL},
    }


def can_read_all(op: Operator) -> bool:
    return bool(op.roles & READ_ALL_ROLES)


async def eligible_tasks(db: Database, op: Operator) -> list[dict[str, Any]]:
    """Active tasks this operator issued, with the tools the gateway would offer an agent."""
    async with db.begin() as conn:
        rows = (await conn.execute(text(
            "SELECT t.id::text, a.name, t.objective, t.budget, t.calls_used, t.expires_at,"
            " g.grant_doc, EXISTS (SELECT 1 FROM agent_runs r WHERE r.task_id = t.id AND r.state"
            " IN ('queued','awaiting_model','awaiting_tool','awaiting_approval')) FROM tasks t"
            " JOIN agents a ON a.id = t.agent_id JOIN grants g ON g.id = t.grant_id WHERE"
            " t.created_by = CAST(:o AS uuid) AND t.state = 'active' AND t.expires_at > now()"
            " AND a.name <> :reserved ORDER BY t.created_at DESC LIMIT 50"),
            {"o": op.id, "reserved": RESERVED_AGENT})).all()
        reg = {r[0]: (r[1], r[2]) for r in (await conn.execute(text(
            "SELECT qualified_name, status, pinned_description FROM tool_registry"))).all()}
    out = []
    for tid, agent, objective, budget, used, expires, grant, live in rows:
        tools = []
        for name in sorted(grant.get("tools", {})):
            status_, desc = reg.get(name, ("missing", None))
            tools.append({"name": name, "available": status_ == "active",
                          "status": status_, "description": desc})
        out.append({"task_id": tid, "agent": agent, "objective": objective, "budget": budget,
                    "calls_used": used, "remaining": max(0, budget - used),
                    "expires_at": ledger.iso(expires), "tools": tools, "has_live_run": live})
    return out


async def create_run(db: Database, settings: Settings, op: Operator, *, task_id: str,
                     objective: str, idempotency_key: str) -> dict[str, Any]:
    st = provider_mod.status(settings)
    if not st.configured:
        raise AgentRunError("agent_not_configured", st.reason or "", 409)
    async with db.begin() as conn:
        return await create_run_in(conn, settings, op, task_id=task_id, objective=objective,
                                   idempotency_key=idempotency_key)


async def create_run_in(conn: AsyncConnection, settings: Settings, op: Operator, *,
                        task_id: str, objective: str, idempotency_key: str,
                        kind: str = "agent", max_model_requests: int | None = None,
                        max_tool_calls: int | None = None) -> dict[str, Any]:
    """Create a run inside the caller's transaction. ``kind="analyst"`` is used only by
    services/analyst.py, on the analyst task it has just created."""
    if not 8 <= len(idempotency_key) <= 128:
        raise AgentRunError("idempotency_key_invalid",
                            "Idempotency-Key must be 8 to 128 characters", 422)
    objective = objective.strip()
    if not 1 <= len(objective) <= 2000:
        raise AgentRunError("objective_invalid", "objective must be 1 to 2000 characters", 422)
    req_hash = sha256_hex(json.dumps({"task_id": task_id, "objective": objective},
                                     sort_keys=True))
    mm = max_model_requests or settings.agent_max_model_requests
    mt = max_tool_calls or settings.agent_max_tool_calls
    await conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('agent-run/' || :o"
                            " || '/' || :k, 0))"), {"o": op.id, "k": idempotency_key})
    prior = (await conn.execute(text(
        "SELECT id::text, request_hash FROM agent_runs WHERE created_by = CAST(:o AS uuid)"
        " AND idempotency_key = :k"), {"o": op.id, "k": idempotency_key})).one_or_none()
    if prior is not None:
        if prior[1] != req_hash:
            raise AgentRunError("idempotency_key_reuse",
                                "key used with a different request", 422)
        return {**(await _get(conn, prior[0])), "created": False}
    task = (await conn.execute(text(
        "SELECT t.agent_id::text, t.created_by::text, t.state, t.expires_at <= now(),"
        " t.expires_at, a.name FROM tasks t JOIN agents a ON a.id = t.agent_id WHERE t.id ="
        " CAST(:t AS uuid) FOR UPDATE OF t"), {"t": task_id})).one_or_none()
    if task is None:
        raise AgentRunError("task_not_found", status=404)
    if (task[5] == RESERVED_AGENT) != (kind == "analyst"):
        raise AgentRunError("task_not_found", status=404)  # analyst tasks are not agent tasks
    if task[1] != op.id:
        raise AgentRunError("not_task_owner",
                            "only the operator who issued the task may start a run", 403)
    if task[2] != "active" or task[3]:
        raise AgentRunError("task_not_active", status=409)
    live = (await conn.execute(text(
        "SELECT id::text FROM agent_runs WHERE task_id = CAST(:t AS uuid) AND state IN"
        " ('queued','awaiting_model','awaiting_tool','awaiting_approval')"),
        {"t": task_id})).first()
    if live is not None:
        raise AgentRunError("run_already_active", f"run {live[0]} is still running", 409)
    rid = (await conn.execute(text(
        "INSERT INTO agent_runs (task_id, agent_id, created_by, idempotency_key, request_hash,"
        " objective, state, provider, model, max_model_requests, max_tool_calls, deadline_at,"
        " kind) VALUES (CAST(:t AS uuid), CAST(:a AS uuid), CAST(:o AS uuid), :k, :h, :ob,"
        " 'queued', :p, :m, :mm, :mt, least(now() + make_interval(secs => :d), :te), :kind)"
        " RETURNING id::text"),
        {"t": task_id, "a": task[0], "o": op.id, "k": idempotency_key, "h": req_hash,
         "ob": objective, "p": settings.agent_provider, "m": settings.agent_model,
         "mm": mm, "mt": mt, "d": settings.agent_max_duration_s, "te": task[4],
         "kind": kind})).scalar_one()
    await add_step(conn, rid, "objective", "recorded",
                   {"objective": objective}, {"role": "user", "content": objective})
    await ledger.append(conn, [ledger.NewEvent(
        "agent.run.created", "operator", op.id,
        {"run_id": rid, "agent_id": task[0], "provider": settings.agent_provider,
         "model": settings.agent_model, "objective_sha256": sha256_hex(objective),
         "objective_chars": len(objective),
         "kind": kind, "limits": {"max_model_requests": mm, "max_tool_calls": mt}},
        task_id=task_id)])
    return {**(await _get(conn, rid)), "created": True}


async def add_step(conn: AsyncConnection, run_id: str, kind: str, status: str,
                   payload: dict[str, Any], message: dict[str, Any] | None = None,
                   call_id: str | None = None) -> int:
    seq = (await conn.execute(text(
        "SELECT coalesce(max(seq), 0) + 1 FROM agent_run_steps WHERE run_id = CAST(:r AS uuid)"),
        {"r": run_id})).scalar_one()
    await conn.execute(text(
        "INSERT INTO agent_run_steps (run_id, seq, kind, status, payload, message, call_id)"
        " VALUES (CAST(:r AS uuid), :s, :k, :st, CAST(:p AS jsonb), CAST(:m AS jsonb),"
        " CAST(:c AS uuid))"),
        {"r": run_id, "s": seq, "k": kind, "st": status, "p": json.dumps(payload),
         "m": None if message is None else json.dumps(message), "c": call_id})
    return int(seq)


async def _get(conn: AsyncConnection, run_id: str) -> dict[str, Any]:
    r = (await conn.execute(text(f"SELECT {_RUN_COLS}{_RUN_FROM} WHERE r.id = CAST(:i AS uuid)"),
                            {"i": run_id})).one_or_none()
    if r is None:
        raise AgentRunError("run_not_found", status=404)
    return _row(r)


async def get_run(db: Database, op: Operator, run_id: str, kind: str = "agent"
                  ) -> dict[str, Any]:
    async with db.begin() as conn:
        run = await _get(conn, run_id)
    if run["kind"] != kind or (not can_read_all(op) and run["created_by"] != op.id):
        raise AgentRunError("run_not_found", status=404)  # do not reveal other operators' runs
    return run


async def list_runs(db: Database, op: Operator, limit: int = 50) -> list[dict[str, Any]]:
    where = " WHERE r.kind = 'agent'" + (
        "" if can_read_all(op) else " AND r.created_by = CAST(:o AS uuid)")
    async with db.begin() as conn:
        rows = (await conn.execute(text(
            f"SELECT {_RUN_COLS}{_RUN_FROM}{where} ORDER BY r.created_at DESC LIMIT :l"),
            {"o": op.id, "l": limit})).all()
    return [_row(r) for r in rows]


async def list_steps(db: Database, op: Operator, run_id: str, kind: str = "agent"
                     ) -> list[dict[str, Any]]:
    await get_run(db, op, run_id, kind)  # visibility check
    async with db.begin() as conn:
        rows = (await conn.execute(text(
            "SELECT seq, kind, status, payload, call_id::text, created_at, updated_at FROM"
            " agent_run_steps WHERE run_id = CAST(:r AS uuid) ORDER BY seq"),
            {"r": run_id})).all()
    return [{"seq": r[0], "kind": r[1], "status": r[2], "detail": r[3], "call_id": r[4],
             "created_at": ledger.iso(r[5]), "updated_at": ledger.iso(r[6])} for r in rows]


async def request_cancel(db: Database, op: Operator, run_id: str, kind: str = "agent"
                         ) -> dict[str, Any]:
    """Ask a run to stop. A run not held by a worker ends here; otherwise the worker ends it
    before its next step. A tool call already in flight is not interrupted."""
    async with db.begin() as conn:
        run = await _get(conn, run_id)
        if run["kind"] != kind or ("admin" not in op.roles and run["created_by"] != op.id):
            raise AgentRunError("run_not_found", status=404)
        if run["terminal"]:
            raise AgentRunError("run_finished", f"run is {run['state']}", 409)
        await conn.execute(text("UPDATE agent_runs SET cancel_requested = true, updated_at ="
                                " now() WHERE id = CAST(:i AS uuid)"), {"i": run_id})
        ended = (await conn.execute(text(
            "UPDATE agent_runs SET state = 'cancelled', code = 'cancelled_by_operator',"
            " finished_at = now(), updated_at = now(), lease_owner = NULL WHERE id ="
            " CAST(:i AS uuid) AND state IN ('queued','awaiting_approval') AND"
            " (lease_expires_at IS NULL OR lease_expires_at < now()) RETURNING token_id::text"),
            {"i": run_id})).first()
        await ledger.append(conn, [ledger.NewEvent(
            "agent.run.cancel_requested", "operator", op.id, {"run_id": run_id},
            task_id=run["task_id"])])
        if ended is not None:
            await finish_effects(conn, run_id, run["task_id"], AgentRunState.CANCELLED,
                                 "cancelled_by_operator", None, ended[0])
        return await _get(conn, run_id)


async def finish_effects(conn: AsyncConnection, run_id: str, task_id: str,
                         state: AgentRunState, code: str | None, answer: str | None,
                         token_id: str | None) -> None:
    """Revoke the run's token and record the end (called in the finishing transaction)."""
    if token_id:
        await conn.execute(text("UPDATE task_tokens SET revoked_at = now() WHERE id ="
                                " CAST(:i AS uuid) AND revoked_at IS NULL"), {"i": token_id})
    payload: dict[str, Any] = {"run_id": run_id, "state": state.value, "code": code}
    if answer is not None:
        payload |= {"answer_sha256": sha256_hex(answer), "answer_chars": len(answer)}
    await add_step(conn, run_id, "final" if state == AgentRunState.COMPLETED else "error",
                   state.value, {"state": state.value, "code": code})
    await ledger.append(conn, [ledger.NewEvent("agent.run.finished", "system", "agent-runner",
                                               payload, task_id=task_id)])
