"""NF-04: ledger append throughput, measured and printed (not a performance claim)."""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from agent_boundary.persistence import ledger

pytestmark = pytest.mark.integration


async def test_ledger_append_throughput(db):
    async def one(i: int) -> None:
        async with db.begin() as conn:
            await ledger.append(conn, [ledger.NewEvent("bench.event", "system", "bench", {"i": i})])

    n = 200
    t = time.perf_counter()
    for i in range(n):
        await one(i)
    seq_rate = n / (time.perf_counter() - t)
    t = time.perf_counter()
    await asyncio.gather(*(one(i) for i in range(n)))
    conc_rate = n / (time.perf_counter() - t)
    print(json.dumps({"BENCH NF-04 ledger appends/s": {"sequential": round(seq_rate, 1),
                                                       "concurrent": round(conc_rate, 1),
                                                       "events": n}}))
    assert seq_rate > 10 and conc_rate > 10
