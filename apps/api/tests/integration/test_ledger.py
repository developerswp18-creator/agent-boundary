from __future__ import annotations

import asyncio
import json
import zipfile

import pytest
from ab_verifier.verify import verify_bundle
from agent_boundary.evidence import service
from agent_boundary.persistence import ledger
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.integration


def ev(n: int) -> ledger.NewEvent:
    return ledger.NewEvent("test.event", "system", "pytest", {"n": n})


async def export(db, signer, tmp_path, **kw):
    data = await service.export_bundle(db, signer, **kw)
    p = tmp_path / "bundle.zip"
    p.write_bytes(data)
    return p


async def test_append_is_gap_free_under_concurrency_and_verifies(db, signer, tmp_path):
    async def one(i: int):
        async with db.begin() as conn:
            await ledger.append(conn, [ev(i), ev(i + 1000)])

    await asyncio.gather(*(one(i) for i in range(25)))
    bundle = await export(db, signer, tmp_path)
    rep = verify_bundle(bundle)  # the shared test DB holds checkpoints from several keys
    assert rep.ok, rep.first_failure
    assert rep.contiguous
    seqs = [json.loads(line)["envelope"]["seq"] for line in
            zipfile.ZipFile(bundle).read("events.jsonl").decode().splitlines()]
    assert seqs == list(range(1, len(seqs) + 1))  # EV-05: gap-free and monotonic
    assert len(seqs) >= 50


async def test_state_change_and_event_commit_atomically(db):
    async with db.begin() as conn:
        before = (await conn.execute(text("SELECT last_seq FROM ledger_state"))).scalar_one()
    with pytest.raises(RuntimeError):
        async with db.begin() as conn:
            await conn.execute(text("INSERT INTO agents (name) VALUES ('atomic-agent')"))
            await ledger.append(conn, [ev(1)])
            raise RuntimeError("simulated failure after append")
    async with db.begin() as conn:
        after = (await conn.execute(text("SELECT last_seq FROM ledger_state"))).scalar_one()
        n = (await conn.execute(text("SELECT count(*) FROM agents WHERE name='atomic-agent'"))
             ).scalar_one()
    assert before == after and n == 0  # EV-09: nothing survives a failed operation


async def test_append_failure_rolls_back_state_change(db):
    bad = ledger.NewEvent("test.bad", "system", "pytest", {"f": 1.5})  # floats rejected
    with pytest.raises(ValueError):
        async with db.begin() as conn:
            await conn.execute(text("INSERT INTO agents (name) VALUES ('atomic-agent-2')"))
            await ledger.append(conn, [bad])
    async with db.begin() as conn:
        n = (await conn.execute(text("SELECT count(*) FROM agents WHERE name='atomic-agent-2'"))
             ).scalar_one()
    assert n == 0


@pytest.mark.parametrize("sql", [
    "UPDATE events SET type = 'x' WHERE seq = 1",
    "DELETE FROM events WHERE seq = 1",
    "UPDATE evidence_checkpoints SET key_id = 'x'",
    "DELETE FROM evidence_checkpoints",
    "TRUNCATE events",
])
async def test_evidence_tables_reject_mutation_even_for_owner(db, signer, sql):
    async with db.begin() as conn:
        await ledger.append(conn, [ev(1)])
    await service.create_checkpoint(db, signer)
    with pytest.raises(DBAPIError):
        async with db.begin() as conn:
            await conn.execute(text(sql))


@pytest.mark.parametrize("sql", [
    "UPDATE events SET type = 'x'",
    "DELETE FROM events",
    "UPDATE decisions SET outcome = 'x'",
    "UPDATE grants SET grant_hash = 'x'",
])
async def test_app_role_lacks_privileges(db, sql):
    async with db.engine.connect() as conn:
        try:
            await conn.exec_driver_sql("SET ROLE ab_app")
            with pytest.raises(DBAPIError) as exc:
                await conn.execute(text(sql))
            assert "permission denied" in str(exc.value) or "not permitted" in str(exc.value)
        finally:
            await conn.rollback()
            await conn.exec_driver_sql("RESET ROLE")
            await conn.commit()


async def test_app_role_can_append_through_ledger(db):
    async with db.engine.connect() as conn:
        try:
            await conn.exec_driver_sql("SET ROLE ab_app")
            await ledger.append(conn, [ev(7)])
            await conn.commit()
        finally:
            await conn.rollback()
            await conn.exec_driver_sql("RESET ROLE")
            await conn.commit()


async def test_checkpoint_and_unsigned_tail(db, signer, tmp_path):
    async with db.begin() as conn:
        await ledger.append(conn, [ev(1)])
    cp = await service.create_checkpoint(db, signer)
    assert cp is not None and cp["body"]["key_id"] == signer.key_id
    assert await service.create_checkpoint(db, signer) is None  # nothing pending
    async with db.begin() as conn:
        await ledger.append(conn, [ev(2), ev(3)])
        # an export would checkpoint; build bundle contents without it using a range
        top = (await conn.execute(text("SELECT last_seq FROM ledger_state"))).scalar_one()
    p = await export(db, signer, tmp_path, to_seq=top)
    rep = verify_bundle(p)
    assert rep.ok


async def test_task_scoped_export_and_tamper_detection(db, signer, tmp_path):
    async with db.begin() as conn:
        agent = (await conn.execute(text(
            "INSERT INTO agents (name) VALUES ('export-agent') ON CONFLICT (name) DO UPDATE SET"
            " name = EXCLUDED.name RETURNING id::text"))).scalar_one()
        op_id = (await conn.execute(text(
            "INSERT INTO operators (username, password_hash, roles) VALUES ('exp-op', 'x',"
            " ARRAY['admin']) ON CONFLICT (username) DO UPDATE SET username = EXCLUDED.username"
            " RETURNING id::text"))).scalar_one()
        grant = (await conn.execute(text(
            "INSERT INTO grants (grant_doc, grant_hash) VALUES ('{}', 'h') RETURNING id::text"
        ))).scalar_one()
        task = (await conn.execute(text(
            "INSERT INTO tasks (agent_id, objective, state, grant_id, budget, created_by,"
            " expires_at) VALUES (CAST(:a AS uuid), 'o', 'active', CAST(:g AS uuid), 5,"
            " CAST(:o AS uuid), now() + interval '1 hour') RETURNING id::text"),
            {"a": agent, "g": grant, "o": op_id})).scalar_one()
        await ledger.append(conn, [ledger.NewEvent("task.created", "operator", op_id,
                                                    {"x": 1}, task_id=task)])
    p = await export(db, signer, tmp_path, task_id=task)
    rep = verify_bundle(p)
    assert rep.ok and rep.contiguous is False and rep.events == 1

    # E2E-04 at library level: change one byte of one event after export
    tampered = tmp_path / "tampered"
    tampered.mkdir()
    with zipfile.ZipFile(p) as zf:
        zf.extractall(tampered)
    ev_file = tampered / "events.jsonl"
    ev_file.write_text(ev_file.read_text().replace('"x":1', '"x":2'))
    bad = verify_bundle(tampered)
    assert not bad.ok and bad.first_failure.reason == "manifest hash mismatch for events.jsonl"
    # an attacker who also fixes the manifest is still caught by the hash chain
    import hashlib

    manifest = json.loads((tampered / "manifest.json").read_text())
    manifest["files"]["events.jsonl"] = hashlib.sha256(ev_file.read_bytes()).hexdigest()
    (tampered / "manifest.json").write_text(json.dumps(manifest))
    bad2 = verify_bundle(tampered)
    assert not bad2.ok and bad2.first_failure.reason == "event hash mismatch"


async def test_export_is_recorded_as_evidence(db, signer, tmp_path):
    await export(db, signer, tmp_path)
    async with db.begin() as conn:
        n = (await conn.execute(text("SELECT count(*) FROM events WHERE type='evidence.exported'"
                                     ))).scalar_one()
    assert n >= 1


async def test_checkpoint_loop_signs_pending_events_without_an_export(db, signer):
    stop = asyncio.Event()
    loop = asyncio.create_task(service.checkpoint_loop(db, signer, every=10_000, idle_s=1.0,
                                                       stop=stop))
    try:
        async with db.begin() as conn:
            await ledger.append(conn, [ev(99)])
            top = (await conn.execute(text("SELECT last_seq FROM ledger_state"))).scalar_one()
        for _ in range(40):
            await asyncio.sleep(0.5)
            async with db.begin() as conn:
                covered = (await conn.execute(text(
                    "SELECT coalesce(max(seq_through), 0) FROM evidence_checkpoints"))).scalar_one()
            if covered >= top:
                break
        assert covered >= top  # signed by the idle rule, not by an export
    finally:
        stop.set()
        await asyncio.wait_for(loop, 10)
