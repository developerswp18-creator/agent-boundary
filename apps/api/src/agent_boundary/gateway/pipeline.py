"""The tool call pipeline (core-slice design 3). Every failure before dispatch is a deny."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import jsonschema
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from agent_boundary.config import Settings
from agent_boundary.domain.binding import args_hash, binding_hash
from agent_boundary.domain.states import CALL_TRANSITIONS, CallState, transition
from agent_boundary.evidence import service as evidence_service
from agent_boundary.gateway import results
from agent_boundary.gateway.upstreams import (
    UpstreamFailureError,
    UpstreamPool,
    UpstreamResult,
    UpstreamTimeoutError,
    UpstreamUnavailableError,
)
from agent_boundary.observability import metrics, tracing
from agent_boundary.persistence import ledger
from agent_boundary.persistence.db import Database
from agent_boundary.policy.compiler import EVALUATOR_VERSION
from agent_boundary.policy.evaluator import evaluate_safe
from agent_boundary.policy.guards import GuardError, labels_for_call, normalize_args
from agent_boundary.services import tasks as task_svc
from agent_boundary.services.policies import ActivePolicy, active_policy
from agent_boundary.services.tasks import TaskContext

log = logging.getLogger(__name__)

MESSAGES = {
    "task_not_active": "The task is not active.",
    "task_expired": "The task has expired.",
    "budget_exhausted": "The task call budget is exhausted.",
    "tool_not_permitted": "The tool is not available to this task.",
    "tool_quarantined": "The tool is quarantined pending review.",
    "invalid_arguments": "The arguments are invalid.",
    "policy_denied": "The call was denied by policy.",
    "approval_required": "Human approval is required. Retry the identical call after approval.",
    "upstream_timeout": "The upstream did not respond in time.",
    "upstream_error": "The upstream failed to complete the call.",
    "result_withheld": "The result was withheld by policy.",
    "service_unavailable": "The service could not safely process the call.",
    "concurrency_limit": "Too many concurrent calls for this task.",
    "cancelled": "The call was cancelled.",
}


@dataclass
class CallOutcome:
    is_error: bool
    code: str | None = None
    text: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def agent_text(self) -> str:
        if not self.is_error:
            return self.text or ""
        body = {"error": {"code": self.code, "message": MESSAGES.get(self.code or "", ""),
                          **self.extra}}
        return json.dumps(body, separators=(",", ":"))


def _err(code: str, **extra: Any) -> CallOutcome:
    return CallOutcome(True, code, None, extra)


STATE_CODE = {"expired": "task_expired", "exhausted": "budget_exhausted"}

# States in which a call that was already admitted (its budget unit consumed) may still be
# dispatched and delivered. ``exhausted`` only stops new admissions: it is set by the first call
# that finds the budget used up, which can happen while earlier admitted calls are in flight.
# Revocation, expiry and completion still end every in-flight call.
ADMITTED_CALL_STATES = frozenset({"active", "exhausted"})


class Gateway:
    def __init__(self, db: Database, settings: Settings, pool: UpstreamPool) -> None:
        self.db, self.settings, self.pool = db, settings, pool
        self._inflight: dict[str, int] = {}
        self._running: dict[str, set[asyncio.Task[Any]]] = {}
        self.overhead_samples: deque[float] = deque(maxlen=2000)
        self._signer_checked = 0.0
        self._signer_stale = False

    # ---- listing -------------------------------------------------------------------------
    async def list_tools(self, ctx: TaskContext) -> list[dict[str, Any]]:
        trace = tracing.current_trace_hex() or uuid.uuid4().hex
        async with self.db.begin() as conn:
            pol = await active_policy(conn)
            rows = (await conn.execute(
                text("SELECT qualified_name, pinned_description, pinned_schema FROM tool_registry"
                     " WHERE status = 'active' AND qualified_name = ANY(:n) ORDER BY"
                     " qualified_name"), {"n": sorted(ctx.grant["tools"])})).all()
            tools = []
            for name, desc, schema in rows:
                if pol is None or not any(
                    r["phase"] == "pre" and r["effect"] in ("allow", "require_approval")
                    and ("*" in r["tools"] or name in r["tools"]) for r in pol.ir["rules"]
                ):
                    continue
                tools.append({"name": name, "description": desc, "inputSchema": schema})
            await ledger.append(conn, [ledger.NewEvent(
                "mcp.tools_listed", "agent", ctx.agent_id, {"count": len(tools),
                "tools": [t["name"] for t in tools]}, task_id=ctx.task_id, trace_id=trace)])
        return tools

    # ---- calling -------------------------------------------------------------------------
    def cancel_task_calls(self, task_id: str) -> int:
        tasks = list(self._running.get(task_id, ()))
        for t in tasks:
            t.cancel()
        return len(tasks)

    async def call_tool(self, ctx: TaskContext, name: str, arguments: Any) -> CallOutcome:
        if self._inflight.get(ctx.task_id, 0) >= self.settings.task_concurrency:
            return _err("concurrency_limit")
        self._inflight[ctx.task_id] = self._inflight.get(ctx.task_id, 0) + 1
        attrs = {"ab.tool": str(name), "ab.task_id": ctx.task_id}
        with tracing.span("gateway.call", **attrs) as sp:
            try:
                outcome = await self._call(ctx, name, arguments)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("call pipeline failed closed")
                outcome = _err("service_unavailable")
            finally:
                self._inflight[ctx.task_id] -= 1
            tracing.set_attrs(sp, **{"ab.outcome": "error" if outcome.is_error else "ok",
                                     "ab.code": outcome.code})
            if outcome.is_error:
                tracing.fail(sp, outcome.code or "error")
            return outcome

    async def _deny(self, conn: AsyncConnection, ctx: TaskContext, call_id: str, trace: str,
                    code: str, detail: dict[str, Any] | None = None) -> CallOutcome:
        transition("call", CALL_TRANSITIONS, CallState.RECEIVED, CallState.DENIED)
        await conn.execute(
            text("UPDATE tool_calls SET state = 'denied', error_code = :c, finished_at = now()"
                 " WHERE id = CAST(:i AS uuid)"), {"c": code, "i": call_id})
        await ledger.append(conn, [ledger.NewEvent(
            "toolcall.denied", "system", "gateway", {"code": code, **(detail or {})},
            task_id=ctx.task_id, call_id=call_id, trace_id=trace)])
        return _err(code, **{k: v for k, v in (detail or {}).items() if k == "rule_ids"})

    async def _call(self, ctx: TaskContext, name: str, arguments: Any) -> CallOutcome:
        t_received = time.perf_counter()
        trace = tracing.current_trace_hex() or uuid.uuid4().hex
        call_id = str(uuid.uuid4())
        raw_name = str(name)[:128]
        # ---- phase A: admit, validate, decide, record (one transaction) ----
        with tracing.span("gateway.admit", **{"ab.call_id": call_id}):
            async with self.db.begin() as conn:
                row = (await conn.execute(
                    text("SELECT state, expires_at <= now(), calls_used, budget FROM tasks"
                         " WHERE id = CAST(:i AS uuid) FOR UPDATE"), {"i": ctx.task_id})).one()
                state, expired, used, budget = row[0], row[1], row[2], row[3]
                if state == "active" and expired:
                    await task_svc.lazy_expire(conn, ctx.task_id)
                    state = "expired"
                seq = (await conn.execute(
                    text("SELECT coalesce(max(seq), 0) + 1 FROM tool_calls WHERE task_id ="
                         " CAST(:i AS uuid)"), {"i": ctx.task_id})).scalar_one()
                await conn.execute(
                    text("INSERT INTO tool_calls (id, task_id, seq, tool, state, trace_id) VALUES"
                         " (CAST(:c AS uuid), CAST(:t AS uuid), :s, :tool, 'received', :tr)"),
                    {"c": call_id, "t": ctx.task_id, "s": seq, "tool": raw_name, "tr": trace})
                await ledger.append(conn, [ledger.NewEvent(
                    "toolcall.received", "agent", ctx.agent_id, {"tool": raw_name, "seq": seq},
                    task_id=ctx.task_id, call_id=call_id, trace_id=trace)])
                if state != "active":
                    return await self._deny(conn, ctx, call_id, trace,
                                            STATE_CODE.get(state, "task_not_active"))
                if await self._signing_overdue(conn):
                    return await self._deny(conn, ctx, call_id, trace, "service_unavailable",
                                            {"reason": "evidence_signing_overdue"})
                # Concurrency is counted from durable state under the task row lock, so the limit
                # holds across worker processes. The in-process counter is only a cheap pre-check.
                running = (await conn.execute(
                    text("SELECT count(*) FROM tool_calls WHERE task_id = CAST(:i AS uuid) AND"
                         " state = 'executing' AND id <> CAST(:c AS uuid)"),
                    {"i": ctx.task_id, "c": call_id})).scalar_one()
                if running >= self.settings.task_concurrency:
                    return await self._deny(conn, ctx, call_id, trace, "concurrency_limit")
                if used >= budget:
                    await conn.execute(text("UPDATE tasks SET state = 'exhausted', ended_at = now()"
                                            " WHERE id = CAST(:i AS uuid) AND state = 'active'"),
                                       {"i": ctx.task_id})
                    await ledger.append(conn, [ledger.NewEvent(
                        "task.exhausted", "system", "gateway", {}, task_id=ctx.task_id)])
                    return await self._deny(conn, ctx, call_id, trace, "budget_exhausted")
                hit = (await conn.execute(
                    text("UPDATE tasks SET calls_used = calls_used + 1 WHERE id = CAST(:i AS uuid)"
                         " AND state = 'active' AND calls_used < budget RETURNING calls_used"),
                    {"i": ctx.task_id})).first()
                if hit is None:
                    return await self._deny(conn, ctx, call_id, trace, "budget_exhausted")

                reg = (await conn.execute(
                    text("SELECT status, pinned_schema, tool_name, (SELECT name FROM upstreams"
                         " WHERE"
                         " id = upstream_id) FROM tool_registry WHERE qualified_name = :q"),
                    {"q": raw_name})).one_or_none()
                if reg is None or raw_name not in ctx.grant["tools"] or reg[0] == "unpinned":
                    return await self._deny(conn, ctx, call_id, trace, "tool_not_permitted")
                if reg[0] == "quarantined":
                    return await self._deny(conn, ctx, call_id, trace, "tool_quarantined")
                _status, pinned_schema, upstream_tool, upstream_name = reg

                if not isinstance(arguments, dict):
                    return await self._deny(conn, ctx, call_id, trace, "invalid_arguments",
                                            {"path": "$"})
                validator = jsonschema.Draft202012Validator(pinned_schema)
                err = next(iter(validator.iter_errors(arguments)),
                           None)
                if err is not None:
                    where = "/".join(str(p) for p in err.absolute_path)[:100]
                    return await self._deny(conn, ctx, call_id, trace, "invalid_arguments",
                                            {"path": where})

                pol = await active_policy(conn)
                if pol is None:
                    return await self._deny(conn, ctx, call_id, trace, "policy_denied",
                                            {"rule_ids": [], "reason": "no_active_policy"})
                catalog = pol.ir["catalog"]
                try:
                    with tracing.span("guardrail.normalize_args", **{"ab.tool": raw_name}):
                        nargs = normalize_args(raw_name, arguments, catalog)
                except GuardError as exc:
                    raw_hash = hashlib.sha256(
                        json.dumps(arguments, sort_keys=True, default=str).encode()
                    ).hexdigest()
                    await self._record_decision(
                        conn, call_id, "pre", "deny", [{"code": exc.code, "rule_id": None}],
                        {"raw_arguments_hash": raw_hash, "guard": exc.code}, pol)
                    await ledger.append(conn, [ledger.NewEvent(
                        "policy.decided", "system", "guardrails",
                        {"outcome": "deny", "reasons": [exc.code], "policy_version_id": pol.id},
                        task_id=ctx.task_id, call_id=call_id, trace_id=trace)])
                    return await self._deny(conn, ctx, call_id, trace, "policy_denied",
                                            {"rule_ids": [], "guard": exc.code})
                ahash = args_hash(nargs)
                labels = labels_for_call(raw_name, nargs, catalog)
                bind = binding_hash(task_id=ctx.task_id, tool=raw_name, args_hash_hex=ahash,
                                    grant_hash=ctx.grant_hash, policy_version_id=pol.id)
                consumed = (await conn.execute(
                    text("UPDATE approvals SET state = 'consumed', consumed_by_call_id ="
                         " CAST(:c AS uuid), consumed_at = now() WHERE binding_hash = :b AND"
                         " state ="
                         " 'approved' AND expires_at > now() RETURNING id::text"),
                    {"c": call_id, "b": bind})).scalar_one_or_none()
                inp = {
                    "schema": 1, "phase": "pre", "task": {"id": ctx.task_id, "calls_used": used + 1,
                                                           "budget": budget},
                    "grant_hash": ctx.grant_hash, "grant_tool": ctx.grant["tools"].get(raw_name),
                    "call": {"tool": raw_name, "args": nargs, "labels": labels,
                             "binding_hash": bind},
                    "approval": {"present": consumed is not None, "binding_hash":
                                 bind if consumed else None},
                    "result": None,
                }
                await conn.execute(
                    text("UPDATE tool_calls SET args_normalized = CAST(:a AS jsonb), args_hash = :h"
                         " WHERE id = CAST(:i AS uuid)"),
                    {"a": json.dumps(nargs), "h": ahash, "i": call_id})
                with tracing.span("gateway.decide", **{
                        "ab.approval": "consumed" if consumed else "none"}) as decide_span:
                    t_eval = time.perf_counter()
                    with tracing.span("policy.evaluate", **{"ab.phase": "pre"}):
                        dec = evaluate_safe(pol.ir, inp)
                    metrics.DECISION_SECONDS.labels("pre").observe(time.perf_counter() - t_eval)
                    tracing.set_attrs(decide_span, **{"ab.decision": dec.outcome})
                    reasons = [r.as_dict() for r in dec.reasons]
                    await self._record_decision(conn, call_id, "pre", dec.outcome, reasons, inp,
                                                pol)
                await ledger.append(conn, [ledger.NewEvent(
                    "policy.decided", "system", "guardrails",
                    {"outcome": dec.outcome, "rule_ids": list(dec.rule_ids),
                     "reasons": sorted({r["code"] for r in reasons}), "policy_version_id": pol.id,
                     "ir_hash": pol.ir_hash, "args_hash": ahash,
                     "approval_consumed": consumed}, task_id=ctx.task_id, call_id=call_id,
                    trace_id=trace)])
                if consumed:
                    await ledger.append(conn, [ledger.NewEvent(
                        "approval.consumed", "system", "gateway", {"approval_id": consumed},
                        task_id=ctx.task_id, call_id=call_id, trace_id=trace)])
                if dec.outcome == "deny":
                    return await self._deny(conn, ctx, call_id, trace, "policy_denied",
                                            {"rule_ids": list(dec.rule_ids),
                                             "reasons": sorted({r["code"] for r in reasons})})
                if dec.outcome == "require_approval":
                    return await self._hold(conn, ctx, call_id, trace, raw_name, nargs, bind,
                                            list(dec.rule_ids))
                transition("call", CALL_TRANSITIONS, CallState.RECEIVED, CallState.EXECUTING)
                await conn.execute(text("UPDATE tool_calls SET state = 'executing', started_at ="
                                        " now() WHERE id = CAST(:i AS uuid)"), {"i": call_id})
                await ledger.append(conn, [ledger.NewEvent(
                    "toolcall.executing", "system", "gateway", {"upstream": upstream_name},
                    task_id=ctx.task_id, call_id=call_id, trace_id=trace)])
        # ---- phase B: upstream call (outside any transaction) ----
        started = time.perf_counter()
        blocked = await self._authority_lost(ctx.task_id)
        if blocked:
            return await self._finish(ctx, call_id, trace, "cancelled", blocked, started)
        self.overhead_samples.append(started - t_received)
        metrics.OVERHEAD.observe(started - t_received)
        try:
            with tracing.span("upstream.call", **{"ab.upstream": upstream_name,
                                                   "ab.tool": raw_name}):
                res = await self._dispatch(ctx.task_id, upstream_name, upstream_tool, nargs)
        except asyncio.CancelledError:
            await asyncio.shield(self._finish(ctx, call_id, trace, "cancelled", "cancelled",
                                              started))
            raise
        except UpstreamTimeoutError:
            return await self._finish(ctx, call_id, trace, "timed_out", "upstream_timeout", started)
        except _Revoked:
            return await self._finish(ctx, call_id, trace, "cancelled", "task_not_active", started)
        except (UpstreamFailureError, UpstreamUnavailableError):
            return await self._finish(ctx, call_id, trace, "failed", "upstream_error", started)
        if res.is_error:
            return await self._finish(ctx, call_id, trace, "failed", "upstream_error", started)
        if res.non_text_items or res.raw_bytes > self.settings.max_result_bytes:
            return await self._finish(ctx, call_id, trace, "succeeded", "result_withheld",
                                      started, withheld_reason="unsupported_or_oversized")
        # ---- phase C: post-execution guardrail and delivery ----
        return await self._post(ctx, call_id, trace, raw_name, nargs, labels, ahash, res.text,
                                res.raw_bytes, started)

    async def _signing_overdue(self, conn: AsyncConnection) -> bool:
        """Cached for one second so the check costs at most one query per second."""
        now = time.monotonic()
        if now - self._signer_checked >= 1.0:
            self._signer_stale = await evidence_service.signing_stale(
                conn, self.settings.signer_stale_after_s)
            self._signer_checked = now
        return self._signer_stale

    async def _authority_lost(self, task_id: str) -> str | None:
        """Execution-time check: error code if the task can no longer authorize a dispatch.

        Fails closed: if the state cannot be read, authority is treated as lost.
        """
        try:
            async with self.db.begin() as conn:
                row = (await conn.execute(
                    text("SELECT state, expires_at <= now() FROM tasks WHERE id ="
                         " CAST(:i AS uuid)"), {"i": task_id})).one_or_none()
        except Exception:
            log.exception("could not re-check task authority; failing closed")
            return "service_unavailable"
        if row is None or row[0] not in ADMITTED_CALL_STATES:
            return STATE_CODE.get(row[0], "task_not_active") if row else "task_not_active"
        return "task_expired" if row[1] else None

    async def _record_decision(self, conn: AsyncConnection, call_id: str, phase: str,
                               outcome: str, reasons: list[dict[str, Any]], inp: dict[str, Any],
                               pol: ActivePolicy) -> None:
        await conn.execute(
            text("INSERT INTO decisions (tool_call_id, phase, outcome, reasons, input,"
                 " policy_version_id, ir_hash, evaluator_version) VALUES (CAST(:c AS uuid), :p,"
                 " :o, CAST(:r AS jsonb), CAST(:i AS jsonb), CAST(:pv AS uuid), :h, :e)"),
            {"c": call_id, "p": phase, "o": outcome, "r": json.dumps(reasons),
             "i": json.dumps(inp, default=str), "pv": pol.id, "h": pol.ir_hash,
             "e": EVALUATOR_VERSION})

    async def _hold(self, conn: AsyncConnection, ctx: TaskContext, call_id: str, trace: str,
                    tool: str, nargs: dict[str, Any], bind: str, rule_ids: list[str]
                    ) -> CallOutcome:
        with tracing.span("approval.hold", **{"ab.tool": tool}):
            return await self._hold_inner(conn, ctx, call_id, trace, tool, nargs, bind, rule_ids)

    async def _hold_inner(self, conn: AsyncConnection, ctx: TaskContext, call_id: str, trace: str,
                    tool: str, nargs: dict[str, Any], bind: str, rule_ids: list[str]
                    ) -> CallOutcome:
        transition("call", CALL_TRANSITIONS, CallState.RECEIVED, CallState.HELD)
        aid = (await conn.execute(
            text("INSERT INTO approvals (origin_call_id, task_id, task_created_by, tool,"
                 " args_normalized, binding_hash, rule_ids, state, expires_at) VALUES"
                 " (CAST(:c AS uuid), CAST(:t AS uuid), CAST(:cb AS uuid), :tool,"
                 " CAST(:a AS jsonb), :b, CAST(:r AS jsonb), 'pending', now() +"
                 " make_interval(secs => :ttl)) ON CONFLICT (binding_hash) WHERE state IN"
                 " ('pending','approved') DO NOTHING RETURNING id::text"),
            {"c": call_id, "t": ctx.task_id, "cb": ctx.created_by, "tool": tool,
             "a": json.dumps(nargs), "b": bind, "r": json.dumps(rule_ids),
             "ttl": self.settings.approval_ttl_s})).scalar_one_or_none()
        created = aid is not None
        if aid is None:
            aid = (await conn.execute(
                text("SELECT id::text FROM approvals WHERE binding_hash = :b AND state IN"
                     " ('pending','approved')"), {"b": bind})).scalar_one()
        await conn.execute(text("UPDATE tool_calls SET state = 'held', error_code ="
                                " 'approval_required', finished_at = now() WHERE id ="
                                " CAST(:i AS uuid)"), {"i": call_id})
        events = [ledger.NewEvent("toolcall.held", "system", "gateway", {"approval_id": aid},
                                  task_id=ctx.task_id, call_id=call_id, trace_id=trace)]
        if created:
            events.insert(0, ledger.NewEvent(
                "approval.requested", "system", "gateway",
                {"approval_id": aid, "tool": tool, "rule_ids": rule_ids, "binding_hash": bind},
                task_id=ctx.task_id, call_id=call_id, trace_id=trace))
        await ledger.append(conn, events)
        return _err("approval_required", approval_id=aid, rule_ids=rule_ids)

    async def _dispatch(self, task_id: str, upstream: str, tool: str, nargs: dict[str, Any]
                        ) -> UpstreamResult:
        conn = self.pool.get(upstream)
        inner = asyncio.create_task(conn.call(tool, nargs, self.settings.upstream_timeout_s,
                                              self.settings.max_result_bytes + 1))
        self._running.setdefault(task_id, set()).add(inner)
        t0 = time.perf_counter()
        try:
            return await inner
        except asyncio.CancelledError:
            if inner.cancelled():  # cancelled by revocation, not by the caller going away
                raise _Revoked from None
            inner.cancel()
            raise
        finally:
            metrics.UPSTREAM_CALL_SECONDS.labels(upstream).observe(time.perf_counter() - t0)
            self._running.get(task_id, set()).discard(inner)

    async def _finish(self, ctx: TaskContext, call_id: str, trace: str, state: str, code: str,
                      started: float, withheld_reason: str | None = None) -> CallOutcome:
        with tracing.span("gateway.finish", **{"ab.outcome": state, "ab.code": code}):
            return await self._finish_inner(ctx, call_id, trace, state, code, started,
                                            withheld_reason)

    async def _finish_inner(self, ctx: TaskContext, call_id: str, trace: str, state: str, code: str,
                      started: float, withheld_reason: str | None = None) -> CallOutcome:
        dur = int((time.perf_counter() - started) * 1_000_000)
        try:
            async with self.db.begin() as conn:
                if state == "succeeded":  # succeeded then withheld
                    transition("call", CALL_TRANSITIONS, CallState.EXECUTING, CallState.SUCCEEDED)
                    transition("call", CALL_TRANSITIONS, CallState.SUCCEEDED, CallState.WITHHELD)
                    final = "withheld"
                else:
                    transition("call", CALL_TRANSITIONS, CallState.EXECUTING, CallState(state))
                    final = state
                moved = (await conn.execute(
                    text("UPDATE tool_calls SET state = :s, error_code = :c, finished_at = now(),"
                         " duration_us = :d WHERE id = CAST(:i AS uuid) AND state = 'executing'"
                         " RETURNING id"),
                    {"s": final, "c": code, "d": dur, "i": call_id})).first()
                if moved is None:
                    raise RuntimeError("call is no longer executing (recovered elsewhere)")
                await ledger.append(conn, [ledger.NewEvent(
                    "toolcall.failed", "system", "gateway",
                    {"state": final, "code": code, "duration_us": dur,
                     **({"reason": withheld_reason} if withheld_reason else {})},
                    task_id=ctx.task_id, call_id=call_id, trace_id=trace)])
        except Exception:
            log.exception("failed to record call completion")
            return _err("service_unavailable")
        return _err(code)

    async def _post(self, ctx: TaskContext, call_id: str, trace: str, tool: str,
                    nargs: dict[str, Any], call_labels: list[str], ahash: str, body: str,
                    nbytes: int, started: float) -> CallOutcome:
        with tracing.span("gateway.post", **{"ab.tool": tool}):
            return await self._post_inner(ctx, call_id, trace, tool, nargs, call_labels, ahash,
                                          body, nbytes, started)

    async def _post_inner(self, ctx: TaskContext, call_id: str, trace: str, tool: str,
                    nargs: dict[str, Any], call_labels: list[str], ahash: str, body: str,
                    nbytes: int, started: float) -> CallOutcome:
        dur = int((time.perf_counter() - started) * 1_000_000)
        try:
            async with self.db.begin() as conn:
                pol = await active_policy(conn)
                still_row = (await conn.execute(
                    text("SELECT state, expires_at <= now() FROM tasks WHERE id ="
                         " CAST(:i AS uuid)"), {"i": ctx.task_id})).one()
                still = ("active" if still_row[0] in ADMITTED_CALL_STATES and not still_row[1]
                         else "ended")
                transition("call", CALL_TRANSITIONS, CallState.EXECUTING, CallState.SUCCEEDED)
                rhash = hashlib.sha256(body.encode("utf-8")).hexdigest()
                if pol is None or still != "active":
                    outcome, reasons, shown = "withhold", [{"code": "task_or_policy_unavailable",
                                                            "rule_id": None}], None
                    inp: dict[str, Any] = {"phase": "post"}
                    per_col: dict[str, list[str]] = {}
                else:
                    catalog = pol.ir["catalog"]
                    labels, per_col = results.result_labels(tool, nargs, body, catalog,
                                                            call_labels)
                    inp = {"schema": 1, "phase": "post", "task": {"id": ctx.task_id},
                           "grant_tool": ctx.grant["tools"].get(tool),
                           "call": {"tool": tool, "args": nargs, "labels": call_labels},
                           "result": {"bytes": nbytes, "labels": labels,
                                      "result_hash": rhash}}
                    t_eval = time.perf_counter()
                    with tracing.span("policy.evaluate", **{"ab.phase": "post"}):
                        dec = evaluate_safe(pol.ir, inp)
                    metrics.DECISION_SECONDS.labels("post").observe(time.perf_counter() - t_eval)
                    outcome = dec.outcome
                    reasons = [r.as_dict() for r in dec.reasons]
                    shown = body
                    if outcome == "redact":
                        shown = results.redact_result(body, per_col,
                                                      set(catalog["redact_labels"]))
                        if shown is None:
                            outcome, reasons = "withhold", [{"code": "redaction_failed",
                                                             "rule_id": None}]
                    elif outcome == "withhold":
                        shown = None
                if pol is not None:
                    await self._record_decision(conn, call_id, "post", outcome, reasons, inp, pol)
                final = "delivered" if outcome in ("deliver", "redact") else "withheld"
                transition("call", CALL_TRANSITIONS, CallState.SUCCEEDED, CallState(final))
                moved = (await conn.execute(
                    text("UPDATE tool_calls SET state = :s, finished_at = now(), duration_us ="
                         " :d, result_hash = :h, result_bytes = :b, error_code = :c WHERE id ="
                         " CAST(:i AS uuid) AND state = 'executing' RETURNING id"),
                    {"s": final, "d": dur, "h": rhash, "b": nbytes, "i": call_id,
                     "c": None if final == "delivered" else "result_withheld"})).first()
                if moved is None:
                    raise RuntimeError("call is no longer executing (recovered elsewhere)")
                await ledger.append(conn, [
                    ledger.NewEvent("guardrail.post_decided", "system", "guardrails",
                                    {"outcome": outcome,
                                     "reasons": sorted({r["code"] for r in reasons})},
                                    task_id=ctx.task_id, call_id=call_id, trace_id=trace),
                    ledger.NewEvent("toolcall.completed", "system", "gateway",
                                    {"state": final, "result_hash": rhash, "result_bytes":
                                     nbytes, "duration_us": dur}, task_id=ctx.task_id,
                                    call_id=call_id, trace_id=trace)])
        except Exception:
            log.exception("post-execution handling failed closed")
            return _err("service_unavailable")
        if shown is None:
            return _err("result_withheld")
        return CallOutcome(False, None, shown, {"redacted": outcome == "redact"})

    async def recover(self, older_than_s: float | None = None) -> int:
        """Mark stale ``executing`` calls as ``unknown_outcome``. They are never retried.

        Only calls that have been executing longer than the upstream timeout plus a margin
        are touched, so starting a second worker cannot orphan calls that another worker is
        still running. ``older_than_s=0`` is for single-instance startup and tests.
        """
        age = self.settings.upstream_timeout_s + 30.0 if older_than_s is None else older_than_s
        async with self.db.begin() as conn:
            rows = (await conn.execute(
                text("UPDATE tool_calls SET state = 'failed', error_code = 'unknown_outcome',"
                     " finished_at = now() WHERE state = 'executing' AND coalesce(started_at,"
                     " created_at) < now() - make_interval(secs => :a) RETURNING id::text,"
                     " task_id::text"), {"a": age})).all()
            if rows:
                await ledger.append(conn, [ledger.NewEvent(
                    "system.recovered_call", "system", "gateway", {"code": "unknown_outcome"},
                    task_id=r[1], call_id=r[0]) for r in rows])
        return len(rows)


class _Revoked(Exception):
    pass
