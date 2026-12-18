"""GR-09 and NF-04: measured, reported, never claimed beyond the measurement.

Numbers are printed so CI logs carry them. Assertions are generous sanity bounds, not claims.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import time

import pytest

pytest.importorskip("jcs")
from agent_boundary.policy.compiler import compile_policy
from agent_boundary.policy.evaluator import evaluate


def policy_with(n: int) -> dict:
    rules = []
    for i in range(n):
        rules.append({"id": f"r{i:03d}", "effect": "allow" if i % 5 else "deny",
                      "tools": ["filesystem__read_file"],
                      "when": {"all": [{"path_under": {"arg": "path",
                                                       "prefixes": [f"/zone{i}", f"/zone{i}/sub"]}},
                                       {"not": {"label_in": {"labels": ["restricted"]}}}]}})
    return {"schema": 1, "name": "bench", "rules": rules}


def test_evaluator_latency_for_200_rules():
    ir = compile_policy(policy_with(200)).ir
    inp = {"phase": "pre", "task": {"calls_used": 1}, "grant_tool": {"path_prefixes": ["/"]},
           "call": {"tool": "filesystem__read_file", "args": {"path": "/zone199/sub/file"},
                    "labels": [], "binding_hash": "b"}}
    for _ in range(50):
        evaluate(ir, inp)
    samples = []
    for _ in range(2000):
        t = time.perf_counter()
        evaluate(ir, inp)
        samples.append((time.perf_counter() - t) * 1000)
    samples.sort()
    p50, p95, p99 = (samples[int(len(samples) * q)] for q in (0.5, 0.95, 0.99))
    print(f"BENCH GR-09 evaluator 200 rules: p50={p50:.3f}ms p95={p95:.3f}ms p99={p99:.3f}ms"
          f" mean={statistics.mean(samples):.3f}ms n={len(samples)}")
    assert p95 < 5.0, f"GR-09 target missed: p95={p95:.3f}ms (target < 5ms)"


@pytest.mark.integration
async def test_ledger_append_throughput(db):
    from agent_boundary.persistence import ledger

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
