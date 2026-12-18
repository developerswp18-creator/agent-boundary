"""Human authorization: decisions, listing (human-authorization design)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from agent_boundary.config import Settings
from agent_boundary.domain.states import APPROVAL_TRANSITIONS, ApprovalState, transition
from agent_boundary.persistence import ledger
from agent_boundary.persistence.db import Database


class ApprovalError(Exception):
    def __init__(self, code: str, detail: str = "", status: int = 409) -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail, self.status = code, detail, status


_SELECT = (
    "SELECT a.id::text, a.origin_call_id::text, a.task_id::text, a.tool, a.args_normalized,"
    " a.rule_ids, a.state, a.requested_at::text, a.expires_at::text, a.decided_by::text,"
    " a.decided_at::text, a.note, a.consumed_by_call_id::text, a.binding_hash, ag.name, t.state,"
    " op.username, CASE WHEN a.state IN ('pending','approved') THEN"
    " extract(epoch FROM (a.expires_at - now())) END, d.outcome, d.reasons,"
    " d.policy_version_id::text, d.ir_hash, a.consumed_at::text"
    " FROM approvals a JOIN tasks t ON t.id = a.task_id JOIN agents ag ON ag.id = t.agent_id"
    " LEFT JOIN operators op ON op.id = a.decided_by LEFT JOIN decisions d ON d.tool_call_id ="
    " a.origin_call_id AND d.phase = 'pre'"
)


def _row(r: Any) -> dict[str, Any]:
    return {"id": r[0], "origin_call_id": r[1], "task_id": r[2], "tool": r[3], "arguments": r[4],
            "rule_ids": r[5], "state": r[6], "requested_at": r[7], "expires_at": r[8],
            "decided_by": r[9], "decided_at": r[10], "note": r[11], "consumed_by_call_id": r[12],
            "binding_hash": r[13], "agent": r[14], "task_state": r[15],
            "decided_by_username": r[16],
            # Server-side remaining validity (seconds, may be <= 0). Null once the approval ended.
            "seconds_remaining": None if r[17] is None else float(r[17]),
            "policy_decision": None if r[18] is None else {
                "outcome": r[18], "reasons": r[19], "policy_version_id": r[20], "ir_hash": r[21]},
            "consumed_at": r[22]}


async def decide(db: Database, settings: Settings, operator_id: str, approval_id: str,
                 decision: str, note: str) -> dict[str, Any]:
    if decision not in ("approve", "reject"):
        raise ApprovalError("decision_invalid", "decision must be approve or reject", 422)
    if decision == "reject" and not note.strip():
        raise ApprovalError("note_required", "a reason is required to reject", 422)
    target = ApprovalState.APPROVED if decision == "approve" else ApprovalState.REJECTED
    transition("approval", APPROVAL_TRANSITIONS, ApprovalState.PENDING, target)
    async with db.begin() as conn:
        cur = (await conn.execute(
            text("SELECT task_created_by::text, state, expires_at <= now(), task_id::text FROM"
                 " approvals WHERE id = CAST(:i AS uuid) FOR UPDATE"), {"i": approval_id}
        )).one_or_none()
        if cur is None:
            raise ApprovalError("approval_not_found", status=404)
        self_approved = cur[0] == operator_id
        if self_approved and not settings.allow_self_approval:
            raise ApprovalError("self_approval_forbidden",
                                "the task creator cannot decide this approval", 403)
        hit = (await conn.execute(
            text("UPDATE approvals SET state = :s, decided_by = CAST(:o AS uuid), decided_at ="
                 " now(), note = :n WHERE id = CAST(:i AS uuid) AND state = 'pending' AND"
                 " expires_at > now() RETURNING id"),
            {"s": target.value, "o": operator_id, "n": note[:1000], "i": approval_id})).first()
        if hit is None:
            state = "expired" if cur[2] and cur[1] in ("pending", "approved") else cur[1]
            raise ApprovalError("approval_not_pending", f"approval is {state}", 409)
        await ledger.append(conn, [ledger.NewEvent(
            "approval.decided", "operator", operator_id,
            {"approval_id": approval_id, "decision": decision, "self_approved": self_approved,
             "note": note[:1000]}, task_id=cur[3])])
    return await get_approval(db, approval_id)


async def get_approval(db: Database, approval_id: str) -> dict[str, Any]:
    async with db.begin() as conn:
        r = (await conn.execute(text(_SELECT + " WHERE a.id = CAST(:i AS uuid)"),
                                {"i": approval_id})).one_or_none()
    if r is None:
        raise ApprovalError("approval_not_found", status=404)
    return _row(r)


async def list_approvals(db: Database, state: str | None = None, limit: int = 100
                         ) -> list[dict[str, Any]]:
    async with db.begin() as conn:
        if state:
            rows = (await conn.execute(
                text(_SELECT + " WHERE a.state = :s ORDER BY a.requested_at DESC LIMIT :l"),
                {"s": state, "l": limit})).all()
        else:
            rows = (await conn.execute(
                text(_SELECT + " ORDER BY a.requested_at DESC LIMIT :l"), {"l": limit})).all()
    return [_row(r) for r in rows]
