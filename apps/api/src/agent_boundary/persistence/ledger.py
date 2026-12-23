"""Evidence ledger appender (ADR 0004, evidence-vault design 2).

``append`` must run inside the caller's transaction, so a state change and its
evidence commit atomically (EV-09). Writers serialize on the ``ledger_state``
row lock, which also guarantees gap-free sequence numbers.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from agent_boundary.evidence.chain import event_hash

Clock = Callable[[], datetime]


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class NewEvent:
    type: str
    actor_kind: str  # agent | operator | system
    actor_id: str
    payload: dict[str, Any] = field(default_factory=dict)
    task_id: str | None = None
    call_id: str | None = None
    trace_id: str | None = None


@dataclass(frozen=True)
class StoredEvent:
    seq: int
    envelope: dict[str, Any]
    event_hash: bytes


class LedgerError(Exception):
    pass


async def append(
    conn: AsyncConnection, events: Sequence[NewEvent], clock: Clock = utcnow
) -> list[StoredEvent]:
    if not events:
        return []
    from agent_boundary.observability import tracing

    with tracing.span("ledger.append", child_only=True,
                      **{"ab.events": len(events), "ab.event_type": events[0].type}):
        return await _append(conn, events, clock)


async def _append(
    conn: AsyncConnection, events: Sequence[NewEvent], clock: Clock
) -> list[StoredEvent]:
    row = (
        await conn.execute(
            text("SELECT ledger_id::text, last_seq, last_hash FROM ledger_state FOR UPDATE")
        )
    ).one_or_none()
    if row is None:
        raise LedgerError("ledger_state missing")
    _ledger_id, seq, prev = row[0], int(row[1]), bytes(row[2])
    stored: list[StoredEvent] = []
    for ev in events:
        seq += 1
        envelope = {
            "id": str(uuid.uuid4()),
            "seq": seq,
            "type": ev.type,
            "occurred_at": iso(clock()),
            "task_id": ev.task_id,
            "call_id": ev.call_id,
            "trace_id": ev.trace_id or uuid.uuid4().hex,
            "actor": {"kind": ev.actor_kind, "id": ev.actor_id},
            "payload": ev.payload,
            "schema": 1,
        }
        digest = event_hash(prev, envelope)
        await conn.execute(
            text(
                "INSERT INTO events (seq, id, type, task_id, call_id, envelope, prev_hash,"
                " event_hash) VALUES (:seq, CAST(:id AS uuid), :type, CAST(:task AS uuid),"
                " CAST(:call AS uuid), CAST(:env AS jsonb), :prev, :hash)"
            ),
            {
                "seq": seq,
                "id": envelope["id"],
                "type": ev.type,
                "task": ev.task_id,
                "call": ev.call_id,
                "env": json.dumps(envelope, ensure_ascii=False),
                "prev": prev,
                "hash": digest,
            },
        )
        stored.append(StoredEvent(seq, envelope, digest))
        prev = digest
    await conn.execute(
        text("UPDATE ledger_state SET last_seq = :s, last_hash = :h"), {"s": seq, "h": prev}
    )
    await conn.execute(text("SELECT pg_notify('ab_events', :s)"), {"s": str(seq)})
    return stored


async def ledger_id(conn: AsyncConnection) -> str:
    return str((await conn.execute(text("SELECT ledger_id::text FROM ledger_state"))).scalar_one())
