"""Operator REST API. Every route declares its authorization (deps.authz or deps.public)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from agent_boundary.api import deps
from agent_boundary.api.deps import authz, public
from agent_boundary.api.stream import stream_events
from agent_boundary.evidence import service as evidence
from agent_boundary.gateway import registry
from agent_boundary.observability import metrics
from agent_boundary.services import approvals as approval_svc
from agent_boundary.services import operators, security, throttle
from agent_boundary.services import policies as policy_svc
from agent_boundary.services import tasks as task_svc
from agent_boundary.services.operators import Operator

router = APIRouter()
ALL = ("admin", "policy_author", "policy_publisher", "task_issuer", "approver", "auditor")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _fail(exc: Exception) -> HTTPException:
    code = getattr(exc, "code", "error")
    return HTTPException(getattr(exc, "status", 400), {"code": code,
                                                         "detail": getattr(exc, "detail", "")})


# ---- auth ---------------------------------------------------------------------------------
class LoginBody(Strict):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=256)


@router.post("/v1/auth/login", dependencies=[Depends(public())])
async def login(body: LoginBody, request: Request, response: Response) -> Any:
    s = request.app.state.settings
    db = request.app.state.db
    addr = throttle.client_address(request.client.host if request.client else None,
                                   request.headers.get("x-forwarded-for"), s.trusted_proxies)
    ukey = throttle.user_key(body.username)
    akey = throttle.addr_key(addr)
    # Count the attempt before checking the password, in its own committed transaction, so the
    # limit holds across workers and concurrent attempts; throttled attempts never hash.
    async with db.begin() as conn:
        verdict = await throttle.count_attempt(
            conn, [(ukey, s.login_max_attempts),
                   (akey, s.login_address_max_attempts)],
            s.login_window_s, s.login_lockout_s)
        if verdict.newly_locked:
            from agent_boundary.persistence import ledger
            await ledger.append(conn, [ledger.NewEvent(
                "operator.login_throttled", "system", "auth",
                {"scopes": throttle.kinds(verdict.newly_locked),
                 "username_hash": hashlib.sha256(body.username.encode()).hexdigest()[:16],
                 "retry_after_s": verdict.retry_after_s})])
    if not verdict.allowed:
        metrics.AUTH_FAILURES.labels("operator_login_throttled").inc()
        return JSONResponse(
            {"detail": {"code": "too_many_attempts",
                        "detail": "Too many sign-in attempts. Try again later."}},
            status_code=429, headers={"Retry-After": str(verdict.retry_after_s)})
    res = await operators.login(db, body.username, body.password, s.session_ttl_s)
    if res is None:
        metrics.AUTH_FAILURES.labels("operator_login").inc()
        raise HTTPException(401, {"code": "invalid_credentials"})
    async with db.begin() as conn:
        await throttle.reset(conn, ukey)
        await throttle.refund(conn, akey)
    token, op = res
    response.set_cookie(deps.SESSION_COOKIE, token, httponly=True, secure=s.secure_cookies,
                        samesite="lax", max_age=s.session_ttl_s, path="/",
                        domain=s.cookie_domain)
    return {"username": op.username, "roles": sorted(op.roles),
            "csrf_token": security.csrf_token(request.app.state.csrf_secret, op.session_digest)}


@router.post("/v1/auth/logout")
async def logout(request: Request, response: Response,
                 op: Operator = Depends(authz(any_operator=True))) -> dict[str, bool]:
    await operators.logout(request.app.state.db, op)
    response.delete_cookie(deps.SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/v1/auth/me")
async def me(request: Request, op: Operator = Depends(authz(any_operator=True))
             ) -> dict[str, Any]:
    return {"id": op.id, "username": op.username, "roles": sorted(op.roles),
            "csrf_token": security.csrf_token(request.app.state.csrf_secret, op.session_digest),
            "access": deps.access_map(request.app, op.roles)}


# ---- agents -------------------------------------------------------------------------------
class AgentBody(Strict):
    name: str = Field(pattern=r"^[a-z0-9_.-]{1,64}$")


@router.post("/v1/agents", status_code=201)
async def create_agent(body: AgentBody, request: Request,
                       op: Operator = Depends(authz("task_issuer", "admin"))) -> dict[str, str]:
    db = request.app.state.db
    async with db.begin() as conn:
        row = (await conn.execute(
            text("INSERT INTO agents (name, created_by) VALUES (:n, CAST(:o AS uuid)) ON CONFLICT"
                 " (name) DO NOTHING RETURNING id::text"), {"n": body.name, "o": op.id})).first()
        if row is None:
            raise HTTPException(409, {"code": "agent_exists"})
        from agent_boundary.persistence import ledger
        await ledger.append(conn, [ledger.NewEvent("agent.registered", "operator", op.id,
                                                   {"agent_id": row[0], "name": body.name})])
    return {"id": row[0], "name": body.name}


@router.get("/v1/agents")
async def list_agents(
    request: Request, op: Operator = Depends(authz(*ALL))
) -> list[dict[str, Any]]:
    async with request.app.state.db.begin() as conn:
        rows = (await conn.execute(text("SELECT id::text, name, disabled FROM agents ORDER BY"
                                        " name"))).all()
    return [{"id": r[0], "name": r[1], "disabled": r[2]} for r in rows]


# ---- upstreams and registry ---------------------------------------------------------------
class UpstreamBody(Strict):
    name: str = Field(pattern=r"^[a-z0-9]{1,32}$")
    command: str = Field(min_length=1, max_length=256)
    args: list[str] = Field(default_factory=list, max_length=32)
    env_names: list[str] = Field(default_factory=list, max_length=32)
    confirm_change: bool = False


@router.post("/v1/upstreams", status_code=201)
async def register_upstream(body: UpstreamBody, request: Request,
                            op: Operator = Depends(authz("admin"))) -> dict[str, Any]:
    try:
        res = await registry.register_upstream(
            request.app.state.db, op.id, body.name, body.command, body.args, body.env_names,
            body.confirm_change)
    except registry.RegistryError as exc:
        raise _fail(exc) from exc
    pool = request.app.state.pool
    if res["changed"] or body.name not in pool.conns:
        await request.app.state.start_upstream(body.name, body.command, body.args,
                                               body.env_names)
    return {**res, "name": body.name}


@router.get("/v1/upstreams")
async def list_upstreams(request: Request, op: Operator = Depends(authz("admin", "auditor",
                                                                         "task_issuer"))
                         ) -> dict[str, Any]:
    return {"health": request.app.state.pool.health(),
            "tools": await registry.list_registry(request.app.state.db)}


class PinBody(Strict):
    description: str = Field(min_length=1, max_length=1000)
    schema_hash: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    acknowledge_change: bool = False


@router.post("/v1/upstreams/tools/{qualified}/pin")
async def pin_tool(qualified: str, body: PinBody, request: Request,
                   op: Operator = Depends(authz("admin"))) -> dict[str, Any]:
    try:
        return await registry.pin_tool(request.app.state.db, op.id, qualified, body.description,
                                       body.schema_hash, body.acknowledge_change)
    except registry.RegistryError as exc:
        raise _fail(exc) from exc


# ---- tasks --------------------------------------------------------------------------------
class TaskBody(Strict):
    agent_id: str
    objective: str = Field(min_length=1, max_length=2000)
    grant: dict[str, Any]


@router.post("/v1/tasks", status_code=201)
async def create_task(body: TaskBody, request: Request,
                      idempotency_key: str | None = Header(default=None),
                      op: Operator = Depends(authz("task_issuer"))) -> dict[str, Any]:
    if not idempotency_key:
        raise HTTPException(400, {"code": "idempotency_key_required"})
    try:
        return await task_svc.create_task(
            request.app.state.db, request.app.state.settings, op.id, agent_id=body.agent_id,
            objective=body.objective, grant_doc=body.grant, idempotency_key=idempotency_key)
    except task_svc.TaskError as exc:
        raise _fail(exc) from exc


@router.get("/v1/tasks")
async def list_tasks(request: Request, op: Operator = Depends(authz(*ALL))
                     ) -> list[dict[str, Any]]:
    return await task_svc.list_tasks(request.app.state.db)


@router.get("/v1/tasks/{task_id}")
async def get_task(task_id: str, request: Request, op: Operator = Depends(authz(*ALL))
                   ) -> dict[str, Any]:
    try:
        return await task_svc.get_task(request.app.state.db, task_id)
    except task_svc.TaskError as exc:
        raise _fail(exc) from exc


@router.get("/v1/tasks/{task_id}/calls")
async def task_calls(task_id: str, request: Request, op: Operator = Depends(authz(*ALL))
                     ) -> list[dict[str, Any]]:
    async with request.app.state.db.begin() as conn:
        rows = (await conn.execute(
            text("SELECT id::text, seq, tool, state, error_code, duration_us, created_at::text,"
                 " args_hash FROM tool_calls WHERE task_id = CAST(:t AS uuid) ORDER BY seq"),
            {"t": task_id})).all()
    return [{"id": r[0], "seq": r[1], "tool": r[2], "state": r[3], "error_code": r[4],
             "duration_us": r[5], "created_at": r[6], "args_hash": r[7]} for r in rows]


class RevokeBody(Strict):
    reason: str = Field(min_length=1, max_length=500)


@router.post("/v1/tasks/{task_id}/revoke")
async def revoke_task(task_id: str, body: RevokeBody, request: Request,
                      op: Operator = Depends(authz("task_issuer"))) -> dict[str, Any]:
    try:
        res = await task_svc.revoke_task(request.app.state.db, op.id, task_id, body.reason)
    except task_svc.TaskError as exc:
        raise _fail(exc) from exc
    res["in_flight_cancelled"] = request.app.state.gateway.cancel_task_calls(task_id)
    return res


@router.get("/v1/calls/{call_id}")
async def get_call(call_id: str, request: Request, op: Operator = Depends(authz(*ALL))
                   ) -> dict[str, Any]:
    async with request.app.state.db.begin() as conn:
        c = (await conn.execute(
            text("SELECT id::text, task_id::text, seq, tool, args_normalized, args_hash, state,"
                 " error_code, result_hash, result_bytes, duration_us, created_at::text,"
                 " trace_id FROM tool_calls WHERE id = CAST(:i AS uuid)"), {"i": call_id}
        )).one_or_none()
        if c is None:
            raise HTTPException(404, {"code": "call_not_found"})
        decs = (await conn.execute(
            text("SELECT phase, outcome, reasons, input, policy_version_id::text, ir_hash,"
                 " evaluator_version FROM decisions WHERE tool_call_id = CAST(:i AS uuid)"
                 " ORDER BY phase DESC"), {"i": call_id})).all()
        ev = (await conn.execute(
            text("SELECT min(seq), max(seq) FROM events WHERE call_id = CAST(:i AS uuid)"),
            {"i": call_id})).one()
    return {"id": c[0], "task_id": c[1], "seq": c[2], "tool": c[3], "arguments": c[4],
            "args_hash": c[5], "state": c[6], "error_code": c[7], "result_hash": c[8],
            "result_bytes": c[9], "duration_us": c[10], "created_at": c[11], "trace_id": c[12],
            "decisions": [{"phase": d[0], "outcome": d[1], "reasons": d[2], "input": d[3],
                           "policy_version_id": d[4], "ir_hash": d[5], "evaluator_version": d[6]}
                          for d in decs],
            "evidence": {"first_seq": ev[0], "last_seq": ev[1]}}


# ---- approvals ----------------------------------------------------------------------------
class DecisionBody(Strict):
    decision: str
    note: str = Field(default="", max_length=1000)


@router.get("/v1/approvals")
async def list_approvals(request: Request, state: str | None = Query(default=None),
                         op: Operator = Depends(authz("approver", "auditor", "admin",
                                                      "task_issuer"))) -> list[dict[str, Any]]:
    return await approval_svc.list_approvals(request.app.state.db, state)


@router.get("/v1/approvals/{approval_id}")
async def get_approval(approval_id: str, request: Request,
                       op: Operator = Depends(authz("approver", "auditor", "admin",
                                                    "task_issuer"))) -> dict[str, Any]:
    try:
        return await approval_svc.get_approval(request.app.state.db, approval_id)
    except approval_svc.ApprovalError as exc:
        raise _fail(exc) from exc


@router.post("/v1/approvals/{approval_id}/decision")
async def decide_approval(approval_id: str, body: DecisionBody, request: Request,
                          op: Operator = Depends(authz("approver"))) -> dict[str, Any]:
    try:
        return await approval_svc.decide(request.app.state.db, request.app.state.settings,
                                         op.id, approval_id, body.decision, body.note)
    except approval_svc.ApprovalError as exc:
        raise _fail(exc) from exc


# ---- policies -----------------------------------------------------------------------------
class PolicyBody(Strict):
    key: str = Field(pattern=r"^[a-z0-9_.-]{1,64}$")
    document: dict[str, Any]


class PolicyUpdate(Strict):
    document: dict[str, Any]


class PolicyTest(Strict):
    name: str = Field(min_length=1, max_length=100)
    input: dict[str, Any]
    expected_outcome: str


class PublishBody(Strict):
    require_tests_pass: bool = False


def _pol(fn: Any) -> Any:
    async def run(*a: Any, **k: Any) -> Any:
        try:
            return await fn(*a, **k)
        except policy_svc.PolicyError as exc:
            raise _fail(exc) from exc
    return run


@router.post("/v1/policies", status_code=201)
async def create_policy(body: PolicyBody, request: Request,
                        op: Operator = Depends(authz("policy_author"))) -> dict[str, Any]:
    return await policy_svc.create_draft(request.app.state.db, op.id, body.key, body.document)


@router.get("/v1/policies")
async def list_policies(request: Request, op: Operator = Depends(authz(*ALL))
                        ) -> list[dict[str, Any]]:
    return await policy_svc.list_versions(request.app.state.db)


@router.get("/v1/policies/schema")
async def get_policy_schema(op: Operator = Depends(authz(*ALL))) -> JSONResponse:
    """Structural JSON Schema (draft-07) of policy documents, derived from the validator.

    Declared before ``/v1/policies/{pid}`` so the literal path is never read as a policy id.
    The server's validation (``POST /v1/policies/{pid}/validate``) stays authoritative.
    """
    from agent_boundary.policy.schema import policy_schema

    return JSONResponse(policy_schema(), media_type="application/schema+json")


@router.get("/v1/policies/{pid}")
async def get_policy(pid: str, request: Request, op: Operator = Depends(authz(*ALL))
                     ) -> dict[str, Any]:
    return await _pol(policy_svc.get_version)(request.app.state.db, pid)


@router.put("/v1/policies/{pid}")
async def update_policy(pid: str, body: PolicyUpdate, request: Request,
                        op: Operator = Depends(authz("policy_author"))) -> dict[str, Any]:
    issues = await _pol(policy_svc.update_draft)(request.app.state.db, op.id, pid, body.document)
    return {"issues": issues}


@router.post("/v1/policies/{pid}/validate")
async def validate_policy(pid: str, request: Request,
                          op: Operator = Depends(authz("policy_author", "policy_publisher"))
                          ) -> dict[str, Any]:
    return await _pol(policy_svc.validate)(request.app.state.db, pid)


@router.post("/v1/policies/{pid}/tests", status_code=201)
async def add_policy_test(pid: str, body: PolicyTest, request: Request,
                          op: Operator = Depends(authz("policy_author"))) -> dict[str, bool]:
    await _pol(policy_svc.add_test)(request.app.state.db, pid, body.name, body.input,
                                    body.expected_outcome)
    return {"ok": True}


@router.post("/v1/policies/{pid}/run-tests")
async def run_policy_tests(pid: str, request: Request,
                           op: Operator = Depends(authz("policy_author", "policy_publisher"))
                           ) -> dict[str, Any]:
    return await _pol(policy_svc.run_tests)(request.app.state.db, pid)


@router.post("/v1/policies/{pid}/publish")
async def publish_policy(pid: str, body: PublishBody, request: Request,
                         op: Operator = Depends(authz("policy_publisher"))) -> dict[str, Any]:
    return await _pol(policy_svc.publish)(request.app.state.db, op.id, pid,
                                          body.require_tests_pass)


class ActivateBody(Strict):
    policy_version_id: str


@router.post("/v1/policy-activations")
async def activate_policy(body: ActivateBody, request: Request,
                          op: Operator = Depends(authz("policy_publisher"))) -> dict[str, Any]:
    return await _pol(policy_svc.activate)(request.app.state.db, op.id,
                                           body.policy_version_id)


# ---- events, metrics, health, evidence, alerts --------------------------------------------
@router.get("/v1/events")
async def list_events(request: Request, after: int = Query(default=0, ge=0),
                      limit: int = Query(default=100, ge=1, le=500),
                      task_id: str | None = None, type: str | None = None,
                      op: Operator = Depends(authz(*ALL))) -> list[dict[str, Any]]:
    clauses = ["seq > :after"]
    params: dict[str, Any] = {"after": after, "limit": limit}
    if task_id:
        clauses.append("task_id = CAST(:task AS uuid)")
        params["task"] = task_id
    if type:
        clauses.append("type = :type")
        params["type"] = type
    where = " AND ".join(clauses)
    sql = f"SELECT envelope FROM events WHERE {where} ORDER BY seq LIMIT :limit"  # noqa: S608
    async with request.app.state.db.begin() as conn:
        rows = (await conn.execute(text(sql), params)).all()
    return [r[0] for r in rows]


@router.get("/v1/events/stream")
async def events_stream(request: Request, after: int = Query(default=0, ge=0),
                        task_id: str | None = None,
                        last_event_id: str | None = Header(default=None),
                        op: Operator = Depends(authz(*ALL))) -> StreamingResponse:
    cursor = after
    if last_event_id and last_event_id.isdigit():
        cursor = max(cursor, int(last_event_id))
    return StreamingResponse(
        stream_events(request.app.state.db, request.app.state.hub, cursor, task_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


RANGES = {"15m": 15, "1h": 60, "6h": 360, "24h": 1440, "7d": 10080}


@router.get("/v1/metrics/summary")
async def metrics_summary(request: Request, range: str | None = Query(default=None),
                          window_minutes: int | None = Query(default=None, ge=1, le=10080),
                          op: Operator = Depends(authz(*ALL))) -> dict[str, Any]:
    """Operational summary over a supported time range, from persisted records.

    ``range`` is one of 15m, 1h, 6h, 24h, 7d. ``window_minutes`` is kept for older clients.
    Historical figures cover the range; ``current`` figures describe now, whatever the range.
    """
    if range is not None and range not in RANGES:
        raise HTTPException(422, {"code": "invalid_range", "detail":
                                  f"range must be one of {', '.join(RANGES)}"})
    key = range or ("custom" if window_minutes else "15m")
    minutes = RANGES[range] if range else (window_minutes or 15)
    async with request.app.state.db.begin() as conn:
        t0, t1 = (await conn.execute(text(
            "SELECT now() - make_interval(mins => :m), now()"), {"m": minutes})).one()
        w = {"a": t0, "b": t1}
        outcomes = (await conn.execute(text(
            "SELECT state, count(*) FROM tool_calls WHERE created_at >= :a AND created_at <= :b"
            " GROUP BY state"), w)).all()
        lat = (await conn.execute(text(
            "SELECT count(duration_us), percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_us),"
            " percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_us), percentile_cont(0.99)"
            " WITHIN GROUP (ORDER BY duration_us) FROM tool_calls WHERE duration_us IS NOT NULL"
            " AND created_at >= :a AND created_at <= :b"), w)).one()
        last_call = (await conn.execute(text("SELECT max(created_at) FROM tool_calls"))
                     ).scalar_one()
        active = (await conn.execute(text("SELECT count(*) FROM tasks WHERE state = 'active'"
                                          " AND expires_at > now()"))).scalar_one()
        pending = (await conn.execute(text("SELECT count(*) FROM approvals WHERE state ="
                                           " 'pending' AND expires_at > now()"))).scalar_one()
        head = (await conn.execute(text("SELECT last_seq FROM ledger_state"))).scalar_one()

    def us(v: Any) -> float | None:
        return None if v is None else float(v)

    by_state = {r[0]: r[1] for r in outcomes}
    samples = sorted(request.app.state.gateway.overhead_samples)
    overhead = {"scope": "this API process since it started (not persisted)",
                "samples": len(samples),
                "p50_us": samples[len(samples) // 2] * 1e6 if samples else None,
                "p95_us": samples[max(0, int(len(samples) * 0.95) - 1)] * 1e6 if samples else None}
    iso = lambda d: d.isoformat().replace("+00:00", "Z")  # noqa: E731
    return {
        "range": {"key": key, "minutes": minutes, "from": iso(t0), "to": iso(t1), "tz": "UTC"},
        "window_minutes": minutes, "calls_by_state": by_state,
        "calls_total": sum(by_state.values()),
        "latency_us": {
            "samples": lat[0], "p50": us(lat[1]), "p95": us(lat[2]), "p99": us(lat[3]),
            "basis": "persisted call duration: dispatch to completion, includes upstream time"},
        "gateway_overhead": overhead,
        "last_call_at": None if last_call is None else iso(last_call),
        "current": {"active_tasks": active, "pending_approvals": pending, "ledger_head": head},
        "active_tasks": active, "pending_approvals": pending, "ledger_head": head,
    }


@router.get("/v1/health/live", dependencies=[Depends(public())])
async def live() -> dict[str, bool]:
    return {"ok": True}


@router.get("/v1/health/ready", dependencies=[Depends(public())])
async def ready(request: Request) -> JSONResponse:
    st = request.app.state
    checks: dict[str, dict[str, Any]] = {}
    db_ok = await st.db.ping()
    checks["database"] = {"ok": db_ok}
    age = None
    if db_ok:
        try:
            async with st.db.begin() as conn:
                await conn.execute(text("SELECT 1 FROM ledger_state"))
                age = await evidence.checkpoint_age_seconds(conn)
                pend = await evidence.pending_events(conn)
                stale = await evidence.signing_stale(conn, st.settings.signer_stale_after_s)
            checks["ledger"] = {"ok": True}
            checks["signer"] = {"ok": st.signer is not None and not stale,
                                "key_id": st.signer.key_id, "checkpoint_age_s": age,
                                "pending_events": pend}
        except Exception:
            checks["ledger"] = {"ok": False}
    for name, h in st.pool.health().items():
        checks[f"upstream:{name}"] = {"ok": h["state"] == "ready", **h}
    ok = all(c["ok"] for c in checks.values())
    return JSONResponse({"ok": ok, "checks": checks}, status_code=200 if ok else 503)


@router.get("/v1/alerts")
async def alerts(request: Request, op: Operator = Depends(authz(*ALL))) -> list[dict[str, Any]]:
    async with request.app.state.db.begin() as conn:
        rows = (await conn.execute(text(
            "SELECT id::text, rule, severity, message, state, first_event_seq, created_at::text"
            " FROM alerts ORDER BY created_at DESC LIMIT 200"))).all()
    return [{"id": r[0], "rule": r[1], "severity": r[2], "message": r[3], "state": r[4],
             "first_event_seq": r[5], "created_at": r[6]} for r in rows]


@router.post("/v1/alerts/{alert_id}/ack")
async def ack_alert(alert_id: str, request: Request,
                    op: Operator = Depends(authz("admin", "approver", "task_issuer"))
                    ) -> dict[str, bool]:
    async with request.app.state.db.begin() as conn:
        hit = (await conn.execute(
            text("UPDATE alerts SET state = 'acknowledged', acked_by = CAST(:o AS uuid),"
                 " acked_at = now() WHERE id = CAST(:i AS uuid) AND state = 'open' RETURNING id"),
            {"o": op.id, "i": alert_id})).first()
    if hit is None:
        raise HTTPException(409, {"code": "alert_not_open"})
    return {"ok": True}


class ExportBody(Strict):
    task_id: str | None = None
    from_seq: int = Field(default=1, ge=1)
    to_seq: int | None = Field(default=None, ge=1)


@router.post("/v1/evidence/exports")
async def export_evidence(body: ExportBody, request: Request,
                          op: Operator = Depends(authz("auditor", "admin"))) -> Response:
    data = await evidence.export_bundle(request.app.state.db, request.app.state.signer,
                                        from_seq=body.from_seq, to_seq=body.to_seq,
                                        task_id=body.task_id, operator_id=op.id)
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="evidence-bundle.zip"'})


@router.get("/v1/evidence/status")
async def evidence_status(request: Request, op: Operator = Depends(authz(*ALL))
                          ) -> dict[str, Any]:
    async with request.app.state.db.begin() as conn:
        row = (await conn.execute(text("SELECT ledger_id::text, last_seq, encode(last_hash,"
                                       " 'hex') FROM ledger_state"))).one()
        cp = (await conn.execute(text("SELECT seq_through, key_id, created_at::text FROM"
                                      " evidence_checkpoints ORDER BY seq_through DESC LIMIT 1"
                                      ))).one_or_none()
        pending = await evidence.pending_events(conn)
    return {"ledger_id": row[0], "length": row[1], "head_hash": row[2],
            "last_checkpoint": None if cp is None else {"seq_through": cp[0], "key_id": cp[1],
                                                        "created_at": cp[2]},
            "pending_unsigned_events": pending,
            "public_key": request.app.state.signer.public_hex,
            "key_id": request.app.state.signer.key_id,
            "limits": "Tamper-evident, not immutable. Truncation after the last checkpoint and "
                      "a compromised signing key are not detectable. See ADR 0004."}


@router.get("/metrics", dependencies=[Depends(public())])
async def prometheus(request: Request, authorization: str | None = Header(default=None)
                     ) -> Response:
    from prometheus_client import generate_latest

    token = request.app.state.metrics_token
    if not token or authorization != f"Bearer {token}":
        raise HTTPException(404)
    async with request.app.state.db.begin() as conn:
        metrics.LEDGER_LENGTH.set((await conn.execute(text("SELECT last_seq FROM ledger_state"
                                                           ))).scalar_one())
    for n, h in request.app.state.pool.health().items():
        metrics.UPSTREAM_UP.labels(n).set(1 if h["state"] == "ready" else 0)
        for state in ("connecting", "ready", "degraded", "down", "stopped"):
            metrics.UPSTREAM_STATE.labels(n, state).set(1 if h["state"] == state else 0)
    async with request.app.state.db.begin() as conn:
        for tool, status in (await conn.execute(text(
                "SELECT qualified_name, status FROM tool_registry"))).all():
            metrics.TOOL_QUARANTINED.labels(tool).set(1 if status == "quarantined" else 0)
    return Response(generate_latest(metrics.REGISTRY), media_type="text/plain; version=0.0.4")


_ = json  # json is used by dependents importing from this module


OUTCOME_CLASS = {"delivered": "delivered", "denied": "denied", "held": "held",
                 "withheld": "withheld", "failed": "failed", "timed_out": "failed",
                 "cancelled": "failed"}


@router.get("/v1/topology")
async def topology(request: Request, op: Operator = Depends(authz(*ALL))) -> dict[str, Any]:
    """Agents, tasks, registered upstreams and tools, and recorded calls. Nothing is inferred.

    Calls to names that are not in the registry appear as ``requested_tool`` nodes so a denied
    request for an unavailable tool is never drawn as a registered, executable tool.
    Edges between tasks and tools are history; ``active`` marks tasks that hold authority now.
    """
    limit = 50
    async with request.app.state.db.begin() as conn:
        ups = (await conn.execute(text("SELECT name FROM upstreams ORDER BY name"))).all()
        tools = (await conn.execute(text(
            "SELECT r.qualified_name, r.status, u.name FROM tool_registry r JOIN upstreams u ON"
            " u.id = r.upstream_id ORDER BY 1"))).all()
        tasks_ = (await conn.execute(text(
            "SELECT t.id::text, a.name, t.state, (t.state = 'active' AND t.expires_at > now()),"
            " t.created_at::text, t.expires_at::text, t.budget, t.calls_used FROM tasks t JOIN"
            " agents a ON a.id = t.agent_id ORDER BY t.created_at DESC LIMIT :l"),
            {"l": limit})).all()
        total_tasks = (await conn.execute(text("SELECT count(*) FROM tasks"))).scalar_one()
        edges = (await conn.execute(text(
            "SELECT c.task_id::text, c.tool, c.state, count(*) FROM tool_calls c WHERE c.task_id"
            " = ANY(CAST(:ids AS uuid[])) GROUP BY 1, 2, 3"), {"ids": [t[0] for t in tasks_]})
                 ).all()
    registered = {t[0] for t in tools}
    nodes: list[dict[str, Any]] = [
        {"id": f"upstream:{u[0]}", "kind": "upstream", "label": u[0], "registered": True}
        for u in ups]
    nodes += [{"id": f"tool:{t[0]}", "kind": "tool", "label": t[0], "status": t[1],
               "upstream": t[2], "registered": True} for t in tools]
    agents = sorted({t[1] for t in tasks_})
    nodes += [{"id": f"agent:{a}", "kind": "agent", "label": a} for a in agents]
    nodes += [{"id": f"task:{t[0]}", "kind": "task", "label": t[1], "task_id": t[0],
               "short_id": t[0][:8], "state": t[2], "active": bool(t[3]), "created_at": t[4],
               "expires_at": t[5], "budget": t[6], "calls_used": t[7], "agent": t[1]}
              for t in tasks_]
    requested = sorted({e[1] for e in edges if e[1] not in registered})
    nodes += [{"id": f"requested:{n}", "kind": "requested_tool", "label": n, "registered": False}
              for n in requested]
    links: list[dict[str, Any]] = [
        {"source": f"upstream:{t[2]}", "target": f"tool:{t[0]}", "kind": "exposes"} for t in tools]
    links += [{"source": f"agent:{t[1]}", "target": f"task:{t[0]}", "kind": "issued"}
              for t in tasks_]
    agg: dict[tuple[str, str], dict[str, int]] = {}
    for task_id, tool, state, n in edges:
        agg.setdefault((task_id, tool), {}).setdefault(OUTCOME_CLASS.get(state, "in_progress"), 0)
        agg[(task_id, tool)][OUTCOME_CLASS.get(state, "in_progress")] += n
    for (task_id, tool), outcomes in sorted(agg.items()):
        target = f"tool:{tool}" if tool in registered else f"requested:{tool}"
        links.append({"source": f"task:{task_id}", "target": target, "kind": "calls",
                      "outcomes": outcomes, "count": sum(outcomes.values())})
    return {"nodes": nodes, "edges": links,
            "task_limit": limit, "tasks_shown": len(tasks_), "tasks_total": total_tasks,
            "truncated": total_tasks > len(tasks_)}


@router.post("/v1/calls/{call_id}/re-evaluate")
async def re_evaluate(call_id: str, request: Request, op: Operator = Depends(authz(*ALL))
                      ) -> dict[str, Any]:
    """Re-run the stored decision input through the evaluator and compare (GR-08)."""
    from agent_boundary.policy.compiler import EVALUATOR_VERSION
    from agent_boundary.policy.evaluator import evaluate_safe

    async with request.app.state.db.begin() as conn:
        rows = (await conn.execute(text(
            "SELECT d.phase, d.outcome, d.input, d.evaluator_version, pv.ir, pv.ir_hash FROM"
            " decisions d JOIN policy_versions pv ON pv.id = d.policy_version_id WHERE"
            " d.tool_call_id = CAST(:c AS uuid) ORDER BY d.phase DESC"), {"c": call_id})).all()
    if not rows:
        raise HTTPException(404, {"code": "decision_not_found"})
    out = []
    for phase, outcome, inp, ev_version, ir, ir_hash in rows:
        if "guard" in inp:  # guard rejections never reached the evaluator
            out.append({"phase": phase, "recorded": outcome, "recomputed": None,
                        "reproduced": None, "note": "rejected by an argument guard"})
            continue
        again = evaluate_safe(ir, inp)
        out.append({"phase": phase, "recorded": outcome, "recomputed": again.outcome,
                    "reproduced": again.outcome == outcome, "ir_hash": ir_hash,
                    "evaluator_version_recorded": ev_version,
                    "evaluator_version_now": EVALUATOR_VERSION})
    return {"call_id": call_id, "decisions": out}
