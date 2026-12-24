"""Security analyst investigations (analyst design section 3).

An investigation is an analyst run (``agent_runs.kind = 'analyst'``) over one target task,
fixed at a snapshot sequence. Starting one, in a single transaction:

1. checks the requesting operator may read the target (admins, auditors and approvers read
   every task; a task issuer only tasks they issued) and that the target is not itself an
   analyst task (no recursive investigation of analyst activity);
2. records the snapshot: the highest event sequence at this moment;
3. issues a task for the reserved ``ab-security-analyst`` agent whose grant names only the
   evidence tools, limited to the target's task id and the snapshot sequence. The grant is
   checked against the active policy like any grant (the policy must allow the evidence tools);
4. creates the analyst run and the investigation row, and records
   ``analyst.investigation.created``.

The analyst therefore has no authority the gateway does not grant it: it can read evidence of
one task up to one sequence, through the gateway, within a call budget, and nothing else.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from agent_boundary.agent import provider as provider_mod
from agent_boundary.config import Settings
from agent_boundary.observability import metrics
from agent_boundary.persistence import ledger
from agent_boundary.persistence.db import Database
from agent_boundary.policy.guards import EVIDENCE_TOOLS
from agent_boundary.services import agent_runs as runs
from agent_boundary.services.ceiling import GrantInvalidError, check_ceiling, validate_grant
from agent_boundary.services.operators import Operator
from agent_boundary.services.policies import active_policy
from agent_boundary.services.tasks import RESERVED_AGENT, insert_task

READ_ALL = frozenset({"admin", "auditor", "approver"})
LIST_ALL = frozenset({"admin", "auditor"})
ANALYST_BUDGET = 16
ANALYST_TTL_S = 900
MAX_ROWS = 50
MAX_MODEL_REQUESTS = 6
MAX_TOOL_CALLS = 10
RECORDED_LIMIT = 200


class AnalystError(Exception):
    def __init__(self, code: str, detail: str = "", status: int = 409) -> None:
        super().__init__(code)
        self.code, self.detail, self.status = code, detail, status


async def readiness(db: Database, settings: Settings) -> dict[str, Any]:
    """What is needed before an investigation can start. Never includes credentials."""
    st = provider_mod.status(settings)
    async with db.begin() as conn:
        reg = {r[0]: r[1] for r in (await conn.execute(text(
            "SELECT qualified_name, status FROM tool_registry WHERE qualified_name LIKE"
            " 'evidence\\_\\_%'"))).all()}
        pol = await active_policy(conn)
    missing = sorted(t for t in EVIDENCE_TOOLS if reg.get(t) != "active")
    policy_ok = False
    if pol is not None:
        try:
            check_ceiling(_grant("00000000-0000-0000-0000-000000000000", 0), pol.ir)
            policy_ok = True
        except GrantInvalidError:
            policy_ok = False
    reasons = []
    if not st.configured:
        reasons.append(st.reason or "The model provider is not configured.")
    if missing:
        reasons.append("The evidence upstream is not registered or its tools are not pinned: "
                       + ", ".join(missing) + ".")
    if not policy_ok:
        reasons.append("The active policy does not allow the evidence tools (add an allow rule"
                       " for evidence__* tools).")
    return {"ready": not reasons, "provider": st.__dict__, "evidence_tools_missing": missing,
            "policy_allows_evidence": policy_ok, "reasons": reasons,
            "limits": {"max_model_requests": MAX_MODEL_REQUESTS, "max_tool_calls": MAX_TOOL_CALLS,
                       "task_budget": ANALYST_BUDGET, "max_rows": MAX_ROWS}}


def _grant(task_id: str, through_seq: int) -> dict[str, Any]:
    return validate_grant({
        "tools": {t: {"task_ids": [task_id], "through_seq": through_seq, "max_rows": MAX_ROWS}
                  for t in sorted(EVIDENCE_TOOLS)},
        "budget": {"max_calls": ANALYST_BUDGET}, "ttl_seconds": ANALYST_TTL_S},
        ANALYST_TTL_S, allow_evidence=True)


def _may_read_task(op: Operator, created_by: str) -> bool:
    return bool(op.roles & READ_ALL) or created_by == op.id


async def targets(db: Database, op: Operator) -> list[dict[str, Any]]:
    """Tasks (and their agent runs) the operator may investigate, newest first."""
    async with db.begin() as conn:
        rows = (await conn.execute(text(
            "SELECT t.id::text, a.name, t.state, t.objective, t.created_at, t.calls_used,"
            " t.budget, (SELECT count(*) FROM events e WHERE e.task_id = t.id), (SELECT"
            " coalesce(json_agg(json_build_object('id', r.id, 'state', r.state, 'created_at',"
            " r.created_at) ORDER BY r.created_at DESC), '[]') FROM agent_runs r WHERE r.task_id"
            " = t.id AND r.kind = 'agent') FROM tasks t JOIN agents a ON a.id = t.agent_id WHERE"
            " a.name <> :reserved AND (:all OR t.created_by = CAST(:o AS uuid)) ORDER BY"
            " t.created_at DESC LIMIT 50"),
            {"o": op.id, "reserved": RESERVED_AGENT, "all": bool(op.roles & READ_ALL)})).all()
    return [{"task_id": r[0], "agent": r[1], "state": r[2], "objective": r[3][:300],
             "created_at": ledger.iso(r[4]), "calls_used": r[5], "budget": r[6],
             "events": r[7], "agent_runs": r[8]} for r in rows]


async def _analyst_agent(conn: AsyncConnection) -> str:
    await conn.execute(text("INSERT INTO agents (name) VALUES (:n) ON CONFLICT (name) DO NOTHING"),
                       {"n": RESERVED_AGENT})
    return str((await conn.execute(text("SELECT id::text FROM agents WHERE name = :n"),
                                   {"n": RESERVED_AGENT})).scalar_one())


async def create(db: Database, settings: Settings, op: Operator, *, target_kind: str,
                 target_id: str, question: str, idempotency_key: str) -> dict[str, Any]:
    ready = await readiness(db, settings)
    if not ready["ready"]:
        raise AnalystError("analyst_not_configured", " ".join(ready["reasons"]), 409)
    question = question.strip()
    if not 1 <= len(question) <= 1000:
        raise AnalystError("question_invalid", "question must be 1 to 1000 characters", 422)
    if not 8 <= len(idempotency_key) <= 128:
        raise AnalystError("idempotency_key_invalid", "Idempotency-Key must be 8 to 128"
                           " characters", 422)
    async with db.begin() as conn:
        await conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('investigation/'"
                                " || :o, 0))"), {"o": op.id})
        prior = (await conn.execute(text(
            "SELECT i.id::text, r.objective, i.target_id::text FROM investigations i JOIN"
            " agent_runs r ON r.id = i.run_id WHERE r.created_by = CAST(:o AS uuid) AND"
            " r.idempotency_key = :k"), {"o": op.id, "k": idempotency_key})).one_or_none()
        if prior is not None:
            if prior[1] != question or prior[2] != target_id:
                raise AnalystError("idempotency_key_reuse", "key used with a different request",
                                   422)
            return {**(await _get(conn, op, prior[0])), "created": False}
        # Resolve the target without revealing whether an unreadable one exists.
        if target_kind == "agent_run":
            row = (await conn.execute(text(
                "SELECT r.task_id::text FROM agent_runs r WHERE r.id = CAST(:i AS uuid) AND"
                " r.kind = 'agent'"), {"i": target_id})).one_or_none()
            scope_task = row[0] if row else None
        else:
            scope_task = target_id
        task = None if scope_task is None else (await conn.execute(text(
            "SELECT t.created_by::text, a.name FROM tasks t JOIN agents a ON a.id = t.agent_id"
            " WHERE t.id = CAST(:t AS uuid)"), {"t": scope_task})).one_or_none()
        if task is None or not _may_read_task(op, task[0]) or task[1] == RESERVED_AGENT:
            raise AnalystError("target_not_found", status=404)
        assert scope_task is not None
        live = (await conn.execute(text(
            "SELECT i.id::text FROM investigations i JOIN agent_runs r ON r.id = i.run_id WHERE"
            " r.created_by = CAST(:o AS uuid) AND i.scope_task_id = CAST(:t AS uuid) AND r.state"
            " IN ('queued','awaiting_model','awaiting_tool','awaiting_approval')"),
            {"o": op.id, "t": scope_task})).first()
        if live is not None:
            raise AnalystError("investigation_already_running",
                               f"investigation {live[0]} on this task is still running", 409)
        through = int((await conn.execute(text("SELECT coalesce(max(seq), 0) FROM events"))
                       ).scalar_one())
        pol = await active_policy(conn)
        if pol is None:
            raise AnalystError("analyst_not_configured", "no active policy", 409)
        grant = _grant(scope_task, through)
        try:
            check_ceiling(grant, pol.ir)
        except GrantInvalidError as exc:
            raise AnalystError("analyst_not_configured", exc.detail, 409) from exc
        agent_id = await _analyst_agent(conn)
        t = await insert_task(conn, op.id, agent_id, RESERVED_AGENT,
                              f"security analyst investigation of {target_kind} {target_id}",
                              grant, pol.id)
        try:
            run = await runs.create_run_in(
                conn, settings, op, task_id=t["task_id"], objective=question,
                idempotency_key=idempotency_key, kind="analyst",
                max_model_requests=MAX_MODEL_REQUESTS, max_tool_calls=MAX_TOOL_CALLS)
        except runs.AgentRunError as exc:
            raise AnalystError(exc.code, exc.detail, exc.status) from exc
        iid = (await conn.execute(text(
            "INSERT INTO investigations (run_id, requested_by, target_kind, target_id,"
            " scope_task_id, analyst_task_id, through_seq) VALUES (CAST(:r AS uuid), CAST(:o AS"
            " uuid), :k, CAST(:ti AS uuid), CAST(:s AS uuid), CAST(:a AS uuid), :th) RETURNING"
            " id::text"),
            {"r": run["id"], "o": op.id, "k": target_kind, "ti": target_id, "s": scope_task,
             "a": t["task_id"], "th": through})).scalar_one()
        await ledger.append(conn, [ledger.NewEvent(
            "analyst.investigation.created", "operator", op.id,
            {"investigation_id": iid, "run_id": run["id"], "target_kind": target_kind,
             "target_id": target_id, "scope_task_id": scope_task, "through_seq": through,
             "question_sha256": runs.sha256_hex(question), "question_chars": len(question),
             "tools": sorted(EVIDENCE_TOOLS)}, task_id=t["task_id"])])
        metrics.ANALYST_REQUESTS.labels("started").inc()
        return {**(await _get(conn, op, iid)), "created": True}


_COLS = ("i.id::text, i.run_id::text, i.requested_by::text, op.username, i.target_kind,"
         " i.target_id::text, i.scope_task_id::text, i.analyst_task_id::text, i.through_seq,"
         " i.findings, i.validation, i.created_at, i.completed_at, r.state, r.code,"
         " r.objective, r.model, r.provider, r.model_requests, r.max_model_requests,"
         " r.tool_calls, r.max_tool_calls, r.prompt_tokens, r.completion_tokens,"
         " r.cancel_requested, r.final_answer, r.finished_at")
_FROM = (" FROM investigations i JOIN agent_runs r ON r.id = i.run_id JOIN operators op ON"
         " op.id = i.requested_by")
TERMINAL = {"completed", "denied", "cancelled", "expired", "failed", "outcome_unknown"}


def _row(r: Any) -> dict[str, Any]:
    return {
        "id": r[0], "run_id": r[1], "requested_by": r[2], "requested_by_username": r[3],
        "target": {"kind": r[4], "id": r[5]}, "scope_task_id": r[6], "analyst_task_id": r[7],
        "through_seq": int(r[8]), "findings": r[9], "validation": r[10],
        "created_at": ledger.iso(r[11]), "completed_at": None if r[12] is None
        else ledger.iso(r[12]), "state": r[13], "code": r[14], "question": r[15],
        "model": r[16], "provider": r[17],
        "usage": {"model_requests": r[18], "max_model_requests": r[19], "tool_calls": r[20],
                  "max_tool_calls": r[21], "prompt_tokens": r[22], "completion_tokens": r[23]},
        "cancel_requested": r[24], "summary": r[25],
        "finished_at": None if r[26] is None else ledger.iso(r[26]),
        "terminal": r[13] in TERMINAL,
        "label": "AI-generated analysis. Non-authoritative. Review the referenced evidence.",
    }


def _visible(op: Operator, requested_by: str) -> bool:
    return bool(op.roles & LIST_ALL) or requested_by == op.id


async def _get(conn: AsyncConnection, op: Operator, iid: str) -> dict[str, Any]:
    r = (await conn.execute(text(f"SELECT {_COLS}{_FROM} WHERE i.id = CAST(:i AS uuid)"),
                            {"i": iid})).one_or_none()
    if r is None or not _visible(op, r[2]):
        raise AnalystError("investigation_not_found", status=404)
    return _row(r)


async def get(db: Database, op: Operator, iid: str) -> dict[str, Any]:
    async with db.begin() as conn:
        inv = await _get(conn, op, iid)
        rows = (await conn.execute(text(
            "SELECT seq, id::text, type, call_id::text, envelope ->> 'occurred_at',"
            " encode(event_hash, 'hex') FROM events WHERE task_id = CAST(:t AS uuid) AND seq <="
            " :th ORDER BY seq LIMIT :n"),
            {"t": inv["scope_task_id"], "th": inv["through_seq"], "n": RECORDED_LIMIT})).all()
        cp = (await conn.execute(text("SELECT coalesce(max(seq_through), 0) FROM"
                                      " evidence_checkpoints"))).scalar_one()
    # Deterministic record of the scope, straight from the ledger (not model output).
    inv["recorded"] = {
        "events": [{"seq": r[0], "id": r[1], "type": r[2], "call_id": r[3],
                    "occurred_at": r[4], "event_hash": r[5], "signed": r[0] <= cp}
                   for r in rows],
        "limit": RECORDED_LIMIT, "signed_through_seq": int(cp),
    }
    return inv


async def list_all(db: Database, op: Operator, limit: int = 50) -> list[dict[str, Any]]:
    where = "" if op.roles & LIST_ALL else " WHERE i.requested_by = CAST(:o AS uuid)"
    async with db.begin() as conn:
        rows = (await conn.execute(text(
            f"SELECT {_COLS}{_FROM}{where} ORDER BY i.created_at DESC LIMIT :l"),
            {"o": op.id, "l": limit})).all()
    out = []
    for r in rows:
        d = _row(r)
        d.pop("findings")  # list view: summary and counts only
        out.append(d)
    return out


async def steps(db: Database, op: Operator, iid: str) -> list[dict[str, Any]]:
    async with db.begin() as conn:
        inv = await _get(conn, op, iid)  # visibility: requester, admin, auditor
    return await runs.list_steps(db, op, inv["run_id"], kind="analyst")


async def cancel(db: Database, op: Operator, iid: str) -> dict[str, Any]:
    async with db.begin() as conn:
        inv = await _get(conn, op, iid)
    try:  # the requester (who created the analyst run) or an admin
        await runs.request_cancel(db, op, inv["run_id"], kind="analyst")
    except runs.AgentRunError as exc:
        code = "investigation_not_found" if exc.code == "run_not_found" else exc.code
        raise AnalystError(code, exc.detail, exc.status) from exc
    metrics.ANALYST_REQUESTS.labels("cancelled").inc()
    async with db.begin() as conn:
        return await _get(conn, op, iid)
