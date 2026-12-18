"""Backend alert rules over persisted state (command-center design 3)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text

from agent_boundary.config import Settings
from agent_boundary.persistence import ledger
from agent_boundary.persistence.db import Database

log = logging.getLogger(__name__)


async def _raise(db: Database, rule: str, severity: str, message: str, dedupe: str,
                 seq: int | None) -> bool:
    async with db.begin() as conn:
        hit = (await conn.execute(
            text("INSERT INTO alerts (rule, severity, message, dedupe_key, first_event_seq) VALUES"
                 " (:r, :s, :m, :d, :q) ON CONFLICT (dedupe_key) DO NOTHING RETURNING id::text"),
            {"r": rule, "s": severity, "m": message, "d": dedupe, "q": seq})).first()
        if hit is None:
            return False
        await ledger.append(conn, [ledger.NewEvent(
            "alert.raised", "system", "alerts", {"alert_id": hit[0], "rule": rule,
                                                 "severity": severity})])
    return True


async def run_rules(db: Database, settings: Settings,
                    upstream_health: dict[str, dict[str, Any]] | None = None) -> list[str]:
    """Evaluate all rules once. Returns the rules that raised a new alert."""
    raised: list[str] = []
    async with db.begin() as conn:
        denials = (await conn.execute(text(
            "SELECT task_id::text, count(*), min(seq) FROM events WHERE type = 'toolcall.denied'"
            " AND created_at > now() - make_interval(secs => :w) AND task_id IS NOT NULL"
            " GROUP BY task_id HAVING count(*) >= :n"),
            {"w": settings.alert_denial_window_s, "n": settings.alert_denial_threshold})).all()
        backlog = (await conn.execute(text(
            "SELECT id::text FROM approvals WHERE state = 'pending' AND requested_at < now() -"
            " make_interval(secs => :b)"), {"b": settings.alert_approval_backlog_s})).all()
    for task_id, n, first in denials:
        if await _raise(db, "repeated_denials", "warning",
                        f"{n} denied calls for task {task_id} within "
                        f"{settings.alert_denial_window_s}s",
                        f"repeated_denials:{task_id}", int(first)):
            raised.append("repeated_denials")
    for (aid,) in backlog:
        if await _raise(db, "approval_backlog", "warning",
                        f"approval {aid} pending longer than {settings.alert_approval_backlog_s}s",
                        f"approval_backlog:{aid}", None):
            raised.append("approval_backlog")
    for name, h in (upstream_health or {}).items():
        if h["state"] != "ready" and await _raise(
                db, "upstream_down", "critical", f"upstream {name} is {h['state']}",
                f"upstream_down:{name}:{h['state']}", None):
            raised.append("upstream_down")
    return raised


async def chain_self_check(db: Database, tail: int = 500) -> dict[str, Any]:
    """Recompute hashes for the most recent ``tail`` events and verify their linkage."""
    from agent_boundary.evidence.chain import event_hash

    async with db.begin() as conn:
        fetched = (await conn.execute(text(
            "SELECT seq, envelope, prev_hash, event_hash FROM events ORDER BY seq DESC LIMIT :n"),
            {"n": tail})).all()
    rows = list(reversed(fetched))
    prev: bytes | None = None
    for seq, env, ph, eh in rows:
        if event_hash(bytes(ph), env) != bytes(eh):
            return await _chain_failed(db, int(seq), "event hash mismatch")
        if prev is not None and bytes(ph) != prev:
            return await _chain_failed(db, int(seq), "prev_hash does not match previous event")
        prev = bytes(eh)
    return {"ok": True, "checked": len(rows)}


async def _chain_failed(db: Database, seq: int, reason: str) -> dict[str, Any]:
    await _raise(db, "chain_check_failed", "critical",
                 f"ledger self-check failed at seq {seq}: {reason}", f"chain_check_failed:{seq}",
                 seq)
    return {"ok": False, "seq": seq, "reason": reason}
