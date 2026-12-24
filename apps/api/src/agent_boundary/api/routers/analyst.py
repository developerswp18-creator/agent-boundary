"""Security analyst router (owner: Hamza). Namespace ``/v1/investigations``.

Read-only with respect to operations: these routes start, read and cancel investigations; they
cannot create tasks for other agents, change policies, decide approvals or touch evidence. An
investigation reads evidence only through the gateway, under the analyst task's grant.

Visibility: the requester sees their investigations; admins and auditors see all. Targets: admins,
auditors and approvers may investigate any task; a task issuer only tasks they issued. Live
progress: ``GET /v1/events/stream?task_id=<analyst_task_id>``.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from agent_boundary.api.deps import authz
from agent_boundary.services import agent_runs as runs
from agent_boundary.services import analyst as svc
from agent_boundary.services.operators import Operator

router = APIRouter()
ROLES = ("admin", "approver", "auditor", "task_issuer")
UUID_RE = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
LABEL = "AI-generated analysis. Non-authoritative. Review the referenced evidence."


class StartBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_kind: Literal["task", "agent_run"]
    target_id: str = Field(pattern=UUID_RE)
    question: str = Field(min_length=1, max_length=1000)


class Target(BaseModel):
    kind: str
    id: str


class Usage(BaseModel):
    model_requests: int
    max_model_requests: int
    tool_calls: int
    max_tool_calls: int
    prompt_tokens: int | None
    completion_tokens: int | None


class InvestigationOut(BaseModel):
    id: str
    run_id: str
    requested_by: str
    requested_by_username: str
    target: Target
    scope_task_id: str
    analyst_task_id: str
    through_seq: int
    validation: dict[str, Any] | None
    created_at: str
    completed_at: str | None
    state: str
    code: str | None
    question: str
    model: str
    provider: str
    usage: Usage
    cancel_requested: bool
    summary: str | None
    finished_at: str | None
    terminal: bool
    label: str


class InvestigationDetail(InvestigationOut):
    findings: dict[str, Any] | None
    recorded: dict[str, Any]


class StartOut(InvestigationOut):
    findings: dict[str, Any] | None
    created: bool


class Readiness(BaseModel):
    ready: bool
    provider: dict[str, Any]
    evidence_tools_missing: list[str]
    policy_allows_evidence: bool
    reasons: list[str]
    limits: dict[str, int]
    label: str = LABEL


class TargetChoice(BaseModel):
    task_id: str
    agent: str
    state: str
    objective: str
    created_at: str
    calls_used: int
    budget: int
    events: int
    agent_runs: list[dict[str, Any]]


def _fail(exc: svc.AnalystError) -> HTTPException:
    return HTTPException(exc.status, {"code": exc.code, "detail": exc.detail})


def _uuid(value: str) -> str:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise HTTPException(404, {"code": "investigation_not_found", "detail": ""}) from None


@router.get("/v1/investigations/config", response_model=Readiness)
async def analyst_config(request: Request, op: Operator = Depends(authz(*ROLES))) -> Any:
    """Whether investigations can start, and what is missing. Never includes credentials."""
    return await svc.readiness(request.app.state.db, request.app.state.settings)


@router.get("/v1/investigations/targets", response_model=list[TargetChoice])
async def analyst_targets(request: Request, op: Operator = Depends(authz(*ROLES))) -> Any:
    """Tasks (with their agent runs) the caller may investigate."""
    return await svc.targets(request.app.state.db, op)


@router.post("/v1/investigations", status_code=201, response_model=StartOut)
async def start_investigation(body: StartBody, request: Request,
                              idempotency_key: str | None = Header(default=None),
                              op: Operator = Depends(authz(*ROLES))) -> Any:
    if not idempotency_key:
        raise HTTPException(400, {"code": "idempotency_key_required"})
    try:
        inv = await svc.create(request.app.state.db, request.app.state.settings, op,
                               target_kind=body.target_kind, target_id=body.target_id.lower(),
                               question=body.question, idempotency_key=idempotency_key)
    except svc.AnalystError as exc:
        raise _fail(exc) from exc
    request.app.state.agents.kick()
    return inv


@router.get("/v1/investigations", response_model=list[InvestigationOut])
async def list_investigations(request: Request, limit: int = Query(default=50, ge=1, le=200),
                              op: Operator = Depends(authz(*ROLES))) -> Any:
    return await svc.list_all(request.app.state.db, op, limit)


@router.get("/v1/investigations/{investigation_id}", response_model=InvestigationDetail)
async def get_investigation(investigation_id: str, request: Request,
                            op: Operator = Depends(authz(*ROLES))) -> Any:
    """Findings with validated references, plus the recorded events of the scope (from the
    ledger, not from the model)."""
    try:
        return await svc.get(request.app.state.db, op, _uuid(investigation_id))
    except svc.AnalystError as exc:
        raise _fail(exc) from exc


@router.get("/v1/investigations/{investigation_id}/steps",
            response_model=list[dict[str, Any]])
async def investigation_steps(investigation_id: str, request: Request,
                              op: Operator = Depends(authz(*ROLES))) -> Any:
    """The analyst run's stored steps: tool calls through the gateway and model replies."""
    try:
        return await svc.steps(request.app.state.db, op, _uuid(investigation_id))
    except svc.AnalystError as exc:
        raise _fail(exc) from exc
    except runs.AgentRunError as exc:
        raise HTTPException(exc.status, {"code": "investigation_not_found", "detail": ""}) \
            from exc


@router.post("/v1/investigations/{investigation_id}/cancel", response_model=InvestigationOut)
async def cancel_investigation(investigation_id: str, request: Request,
                               op: Operator = Depends(authz(*ROLES))) -> Any:
    try:
        inv = await svc.cancel(request.app.state.db, op, _uuid(investigation_id))
    except svc.AnalystError as exc:
        raise _fail(exc) from exc
    request.app.state.agents.cancel_local(inv["run_id"])
    request.app.state.agents.kick()
    return inv
