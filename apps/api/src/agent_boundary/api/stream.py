"""Server-Sent Events from the persisted ledger with cursor resume (command-center design 1)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import text

from agent_boundary.observability import metrics
from agent_boundary.persistence.db import Database

log = logging.getLogger(__name__)


class EventHub:
    """LISTEN/NOTIFY wake-ups. Correctness never depends on them: readers also poll."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self._cond = asyncio.Condition()
        self._gen = 0
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()

    def start(self) -> None:
        self._task = asyncio.create_task(self._listen(), name="event-hub")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task

    async def poke(self) -> None:
        async with self._cond:
            self._gen += 1
            self._cond.notify_all()

    async def _listen(self) -> None:
        while not self._stop.is_set():
            try:
                async with self.db.engine.connect() as conn:
                    raw = await conn.get_raw_connection()
                    driver = raw.driver_connection
                    if driver is None:
                        raise RuntimeError("no driver connection")
                    loop = asyncio.get_running_loop()

                    def on_notify(*_a: Any, _loop: asyncio.AbstractEventLoop = loop) -> None:
                        _loop.create_task(self.poke())

                    await driver.add_listener("ab_events", on_notify)
                    try:
                        await self._stop.wait()
                    finally:
                        await driver.remove_listener("ab_events", on_notify)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("event hub listener error; polling continues")
                await asyncio.sleep(1)

    async def wait(self, seconds: float) -> None:
        gen = self._gen
        with contextlib.suppress(TimeoutError):
            async with self._cond:
                await asyncio.wait_for(self._cond.wait_for(lambda: self._gen != gen), seconds)


def _frame(row: Any) -> str:
    return f"id: {row[0]}\nevent: ab\ndata: {json.dumps(row[1], separators=(',', ':'))}\n\n"


async def stream_events(db: Database, hub: EventHub, after: int, task_id: str | None = None
                        ) -> AsyncIterator[str]:
    metrics.STREAM_CLIENTS.inc()
    cursor = after
    idle = 0
    try:
        yield "retry: 2000\n\n"
        while True:
            async with db.begin() as conn:
                if task_id:
                    rows = (await conn.execute(
                        text("SELECT seq, envelope FROM events WHERE seq > :c AND task_id ="
                             " CAST(:t AS uuid) ORDER BY seq LIMIT 500"),
                        {"c": cursor, "t": task_id})).all()
                else:
                    rows = (await conn.execute(
                        text("SELECT seq, envelope FROM events WHERE seq > :c ORDER BY seq"
                             " LIMIT 500"), {"c": cursor})).all()
            if rows:
                idle = 0
                for r in rows:
                    cursor = int(r[0])
                    yield _frame(r)
                continue
            await hub.wait(2.0)
            idle += 2
            if idle >= 14:
                idle = 0
                yield ": keep-alive\n\n"
    finally:
        metrics.STREAM_CLIENTS.dec()
