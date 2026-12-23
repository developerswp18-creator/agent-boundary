"""Agent runtime router (owner: Hamza, feat/hamza-agent). Namespace ``/v1/agent-runs``.

Starting a run needs the ``task_issuer`` role and ownership of the task (the operator who issued
it). Reading runs: admins, auditors and approvers see every run; a task issuer sees their own.
Live progress: the existing event stream filtered by the run's task
(``GET /v1/events/stream?task_id=``); every ``agent.*`` event carries ``run_id``.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from agent_boundary.agent import provider as provider_mod
from agent_boundary.api.deps import authz
from agent_boundary.services import agent_runs as svc
from agent_boundary.services.operators import Operator

router = APIRouter()
READERS = ("admin", "approver", "auditor", "task_issuer")
UUID_RE = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"

RunState = Literal["queued", "awaiting_model", "awaiting_tool", "awaiting_approval", "completed",
                   "denied", "cancelled", "expired", "failed", "outcome_unknown"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartBody(Strict):
    task_id: str = Field(pattern=UUID_RE)
    objective: str = Field(min_length=1, max_length=2000)


class Limits(BaseModel):
    max_model_requests: int
    max_tool_calls: int


class Usage(BaseModel):
    model_requests: int
    tool_calls: int
    prompt_tokens: int | None = Field(description="Sum reported by the provider; null if none")
    completion_tokens: int | None


class TaskSummary(BaseModel):
    state: str
    budget: int
    calls_used: int
    expires_at: str | None


class RunOut(BaseModel):
    id: str
    task_id: str
    agent_id: str
    agent: str
    created_by: str
    created_by_username: str
    objective: str
    state: RunState
    code: str | None
    provider: str
    model: str
    limits: Limits
    usage: Usage
    cancel_requested: bool
    approval_id: str | None
    final_answer: str | None
    deadline_at: str | None
    created_at: str | None
    updated_at: str | None
    finished_at: str | None
    task: TaskSummary
    recoveries: int
    terminal: bool


class StartOut(RunOut):
    created: bool


class StepOut(BaseModel):
    seq: int
    kind: Literal["objective", "model", "tool", "approval", "final", "error"]
    status: str
    detail: dict[str, Any]
    call_id: str | None
    created_at: str
    updated_at: str


class ToolOut(BaseModel):
    name: str
    available: bool
    status: str
    description: str | None


class TaskChoice(BaseModel):
    task_id: str
    agent: str
    objective: str
    budget: int
    calls_used: int
    remaining: int
    expires_at: str
    tools: list[ToolOut]
    has_live_run: bool


class ConfigOut(BaseModel):
    enabled: bool
    configured: bool
    provider: str
    model: str | None
    endpoint_host: str | None
    reason: str | None
    limits: dict[str, Any]


def _fail(exc: svc.AgentRunError) -> HTTPException:
    return HTTPException(exc.status, {"code": exc.code, "detail": exc.detail})


@router.get("/v1/agent-runs/config", response_model=ConfigOut)
async def agent_config(request: Request, op: Operator = Depends(authz(*READERS))) -> Any:
    """Whether runs can start, and why not. Never includes credentials."""
    return provider_mod.status(request.app.state.settings).__dict__


@router.get("/v1/agent-runs/tasks", response_model=list[TaskChoice])
async def agent_tasks(request: Request, op: Operator = Depends(authz("task_issuer"))) -> Any:
    """Active tasks the caller issued, with the tools an agent would be offered."""
    return await svc.eligible_tasks(request.app.state.db, op)


@router.post("/v1/agent-runs", status_code=201, response_model=StartOut)
async def start_run(body: StartBody, request: Request,
                    idempotency_key: str | None = Header(default=None),
                    op: Operator = Depends(authz("task_issuer"))) -> Any:
    if not idempotency_key:
        raise HTTPException(400, {"code": "idempotency_key_required"})
    try:
        run = await svc.create_run(request.app.state.db, request.app.state.settings, op,
                                   task_id=body.task_id, objective=body.objective,
                                   idempotency_key=idempotency_key)
    except svc.AgentRunError as exc:
        raise _fail(exc) from exc
    request.app.state.agents.kick()
    return run


@router.get("/v1/agent-runs", response_model=list[RunOut])
async def list_runs(request: Request, limit: int = Query(default=50, ge=1, le=200),
                    op: Operator = Depends(authz(*READERS))) -> Any:
    return await svc.list_runs(request.app.state.db, op, limit)


@router.get("/v1/agent-runs/{run_id}", response_model=RunOut)
async def get_run(run_id: str, request: Request,
                  op: Operator = Depends(authz(*READERS))) -> Any:
    try:
        return await svc.get_run(request.app.state.db, op, _uuid(run_id))
    except svc.AgentRunError as exc:
        raise _fail(exc) from exc


@router.get("/v1/agent-runs/{run_id}/steps", response_model=list[StepOut])
async def get_steps(run_id: str, request: Request,
                    op: Operator = Depends(authz(*READERS))) -> Any:
    try:
        return await svc.list_steps(request.app.state.db, op, _uuid(run_id))
    except svc.AgentRunError as exc:
        raise _fail(exc) from exc


@router.post("/v1/agent-runs/{run_id}/cancel", response_model=RunOut)
async def cancel_run(run_id: str, request: Request,
                     op: Operator = Depends(authz("task_issuer", "admin"))) -> Any:
    try:
        run = await svc.request_cancel(request.app.state.db, op, _uuid(run_id))
    except svc.AgentRunError as exc:
        raise _fail(exc) from exc
    request.app.state.agents.cancel_local(run_id)
    request.app.state.agents.kick()
    return run


def _uuid(value: str) -> str:
    import uuid as _u

    try:
        return str(_u.UUID(value))
    except ValueError:
        raise HTTPException(404, {"code": "run_not_found", "detail": ""}) from None
