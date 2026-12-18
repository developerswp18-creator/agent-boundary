"""Checkpoint creation and bundle export against PostgreSQL."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import zipfile
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from agent_boundary.evidence.checkpoint import checkpoint_body, sign_checkpoint
from agent_boundary.evidence.signer import Signer
from agent_boundary.persistence import ledger
from agent_boundary.persistence.db import Database

log = logging.getLogger(__name__)


async def pending_events(conn: AsyncConnection) -> int:
    """Events newer than the last checkpoint, not counting checkpoint events themselves."""
    return int(
        (
            await conn.execute(
                text(
                    "SELECT count(*) FROM events WHERE type <> 'evidence.checkpoint' AND seq >"
                    " COALESCE((SELECT max(seq_through) FROM evidence_checkpoints), 0)"
                )
            )
        ).scalar_one()
    )


async def create_checkpoint(db: Database, signer: Signer, clock: ledger.Clock = ledger.utcnow
                            ) -> dict[str, Any] | None:
    """Sign the current head. Returns the checkpoint, or None if nothing is pending."""
    async with db.begin() as conn:
        if await pending_events(conn) == 0:
            return None
        row = (
            await conn.execute(
                text("SELECT ledger_id::text, last_seq, last_hash FROM ledger_state")
            )
        ).one()
    lid, seq, head = row[0], int(row[1]), bytes(row[2])
    body = checkpoint_body(lid, seq, head, signer.key_id, ledger.iso(clock()))
    signature = sign_checkpoint(signer.key, body)
    async with db.begin() as conn:
        inserted = (
            await conn.execute(
                text(
                    "INSERT INTO evidence_checkpoints (seq_through, ledger_id, head_hash, key_id,"
                    " body, signature) VALUES (:s, CAST(:l AS uuid), :h, :k, CAST(:b AS jsonb),"
                    " :sig) ON CONFLICT (seq_through) DO NOTHING RETURNING seq_through"
                ),
                {"s": seq, "l": lid, "h": head, "k": signer.key_id,
                 "b": json.dumps(body), "sig": signature},
            )
        ).first()
        if inserted is None:
            return None
        await ledger.append(
            conn,
            [ledger.NewEvent(
                "evidence.checkpoint", "system", "checkpointer",
                {"seq_through": seq, "head_hash": head.hex(), "key_id": signer.key_id},
            )],
            clock,
        )
    return {"body": body, "signature": signature}


async def checkpoint_age_seconds(conn: AsyncConnection) -> float | None:
    row = (
        await conn.execute(
            text("SELECT extract(epoch FROM now() - max(created_at)) FROM evidence_checkpoints")
        )
    ).scalar_one()
    return None if row is None else float(row)


async def signing_stale(conn: AsyncConnection, stale_after_s: float) -> bool:
    """True if events are waiting for a checkpoint that is overdue (signer likely unavailable).

    The ledger keeps chaining without a signer, but unsigned history that grows unbounded
    weakens the evidence, so the gateway refuses new work until signing recovers.
    """
    return bool((await conn.execute(text(
        "SELECT EXISTS (SELECT 1 FROM events WHERE type <> 'evidence.checkpoint' AND seq >"
        " COALESCE((SELECT max(seq_through) FROM evidence_checkpoints), 0) AND created_at <"
        " now() - make_interval(secs => :s))"), {"s": stale_after_s})).scalar_one())


async def idle_seconds(conn: AsyncConnection) -> float:
    row = (
        await conn.execute(
            text("SELECT extract(epoch FROM now() - max(created_at)) FROM events"
                 " WHERE type <> 'evidence.checkpoint'")
        )
    ).scalar_one()
    return float(row) if row is not None else 0.0


async def checkpoint_loop(db: Database, signer: Signer, every: int, idle_s: float,
                          stop: asyncio.Event) -> None:
    """Checkpoint every ``every`` pending events, or after ``idle_s`` quiet seconds."""
    while not stop.is_set():
        try:
            async with db.begin() as conn:
                pending = await pending_events(conn)
                idle = await idle_seconds(conn) if pending else 0.0
            if pending and (pending >= every or idle >= idle_s):
                await create_checkpoint(db, signer)
        except Exception:
            log.exception("checkpoint loop error")
        try:
            await asyncio.wait_for(stop.wait(), timeout=1.0)
        except TimeoutError:
            pass


def _jsonl(rows: list[dict[str, Any]]) -> bytes:
    return b"".join(
        json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
        for r in rows
    )


async def export_bundle(
    db: Database,
    signer: Signer,
    *,
    from_seq: int = 1,
    to_seq: int | None = None,
    task_id: str | None = None,
    operator_id: str = "system",
) -> bytes:
    """Create a checkpoint, then build a zip bundle (ADR 0004). Appends evidence.exported."""
    await create_checkpoint(db, signer)
    async with db.begin() as conn:
        lid = await ledger.ledger_id(conn)
        top = int((await conn.execute(text("SELECT last_seq FROM ledger_state"))).scalar_one())
        hi = min(to_seq, top) if to_seq else top
        if task_id:
            q = ("SELECT envelope, prev_hash, event_hash FROM events WHERE task_id ="
                 " CAST(:t AS uuid) AND seq <= :hi ORDER BY seq")
            params: dict[str, Any] = {"t": task_id, "hi": hi}
        else:
            q = ("SELECT envelope, prev_hash, event_hash FROM events WHERE seq BETWEEN :lo AND"
                 " :hi ORDER BY seq")
            params = {"lo": from_seq, "hi": hi}
        ev_rows = (await conn.execute(text(q), params)).all()
        cp_rows = (
            await conn.execute(
                text("SELECT body, signature FROM evidence_checkpoints WHERE seq_through <= :hi"
                     " ORDER BY seq_through"), {"hi": hi})
        ).all()
        key_rows = (await conn.execute(text("SELECT key_id, public_key, created_at::text,"
                                            " retired_at::text FROM signing_keys"))).all()
    events = [{"envelope": r[0], "prev_hash": bytes(r[1]).hex(), "event_hash": bytes(r[2]).hex()}
              for r in ev_rows]
    cps = [{"body": r[0], "signature": r[1]} for r in cp_rows]
    keys = {r[0]: {"public_key": r[1], "created_at": r[2], "retired_at": r[3]} for r in key_rows}
    files = {
        "events.jsonl": _jsonl(events),
        "checkpoints.jsonl": _jsonl(cps),
        "keys.json": json.dumps(keys, sort_keys=True).encode(),
    }
    manifest = {
        "format": 1,
        "ledger_id": lid,
        "contiguous": task_id is None,
        "scope": {"task_id": task_id} if task_id else {"from_seq": from_seq, "to_seq": hi},
        "files": {n: hashlib.sha256(b).hexdigest() for n, b in files.items()},
        "generator": {"name": "agent-boundary", "version": "0.1.0"},
    }
    files["manifest.json"] = json.dumps(manifest, sort_keys=True).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, files[name])
    async with db.begin() as conn:
        await ledger.append(conn, [ledger.NewEvent(
            "evidence.exported", "operator", operator_id,
            {"from_seq": from_seq, "to_seq": hi, "task_id": task_id, "events": len(events),
             "bundle_sha256": hashlib.sha256(buf.getvalue()).hexdigest()})])
    return buf.getvalue()
