"""Authentication and per-route authorization declarations (open item O2).

Every route must depend on ``authz(...)`` (roles) or ``public()``. A test enumerates
all routes and fails if one lacks a declaration.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

from fastapi import HTTPException, Request
from opentelemetry import trace

from agent_boundary.config import Settings
from agent_boundary.observability import metrics, tracing
from agent_boundary.persistence.db import Database
from agent_boundary.services import operators, security
from agent_boundary.services.operators import Operator

SESSION_COOKIE = "ab_session"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def get_db(request: Request) -> Database:
    db: Database = request.app.state.db
    return db


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def authz(*roles: str, any_operator: bool = False) -> Callable[..., Any]:
    """Dependency factory. Requires an authenticated operator holding one of ``roles``.

    Unsafe methods additionally require a valid CSRF token header.
    """
    if not roles and not any_operator:
        raise ValueError("declare roles or any_operator=True")

    async def dependency(request: Request) -> Operator:
        with tracing.span("authz.operator", **{"ab.method": request.method}) as sp:
            op = await _check(request)
            tracing.set_attrs(sp, **{"ab.outcome": "allowed"})
            return op

    async def _check(request: Request) -> Operator:
        sp = trace.get_current_span()
        db: Database = request.app.state.db
        op = await operators.session_operator(db, request.cookies.get(SESSION_COOKIE))
        if op is None:
            metrics.AUTH_FAILURES.labels("operator_session").inc()
            tracing.fail(sp, "unauthenticated")
            raise HTTPException(401, {"code": "unauthenticated"})
        if request.method in UNSAFE and not security.csrf_valid(
            request.app.state.csrf_secret, op.session_digest, request.headers.get("x-csrf-token")
        ):
            tracing.fail(sp, "csrf_invalid")
            raise HTTPException(403, {"code": "csrf_invalid"})
        if not any_operator and not (op.roles & set(roles)):
            tracing.fail(sp, "forbidden")
            raise HTTPException(403, {"code": "forbidden", "required_any_of": sorted(roles)})
        request.state.operator = op
        return op

    dependency.ab_roles = frozenset(roles)  # type: ignore[attr-defined]
    dependency.ab_any_operator = any_operator  # type: ignore[attr-defined]
    return dependency


def public() -> Callable[..., Any]:
    async def dependency() -> None:
        return None

    dependency.ab_public = True  # type: ignore[attr-defined]
    return dependency


def _iter_routes(routes: Any) -> Any:
    """Yield APIRoute objects, descending into lazily included routers (FastAPI >= 0.16x)."""
    from fastapi.routing import APIRoute

    for route in routes:
        if isinstance(route, APIRoute):
            yield route
            continue
        inner = getattr(route, "routes", None)
        if inner is None:
            for attr in ("router", "original_router"):
                inner = getattr(getattr(route, attr, None), "routes", None)
                if inner is not None:
                    break
        if inner is None:
            raise RuntimeError(
                f"cannot enumerate {type(route).__name__}: "
                f"{[a for a in dir(route) if not a.startswith('_')]}"
            )
        yield from _iter_routes(inner)


def route_declarations(app: Any) -> dict[str, str]:
    """Map 'METHOD path' to its declaration; routes without one map to 'MISSING'."""
    from fastapi.dependencies.utils import get_dependant

    out: dict[str, str] = {}
    for route in _iter_routes(app.routes):
        calls = [d.call for d in get_dependant(path=route.path_format, call=route.endpoint
                                               ).dependencies]
        calls += [d.dependency for d in route.dependencies]
        decl = "MISSING"
        for call in calls:
            call = cast("Any", call)
            if getattr(call, "ab_public", False):
                decl = "public"
            elif hasattr(call, "ab_roles"):
                decl = "any_operator" if call.ab_any_operator else ",".join(sorted(call.ab_roles))
        for m in sorted(route.methods or ()):
            out[f"{m} {route.path}"] = decl
    return out


def access_map(app: Any, roles: frozenset[str]) -> dict[str, bool]:
    """For one operator's roles: which declared routes the server will accept.

    Derived from the same declarations that ``authz`` enforces, so the UI never keeps a second
    copy of the permission model. It is advisory for rendering: the server still checks every
    request.
    """
    decls = getattr(app.state, "route_decls", None)
    if decls is None:
        decls = app.state.route_decls = route_declarations(app)
    out: dict[str, bool] = {}
    for key, decl in decls.items():
        method = key.split(" ", 1)[0]
        if decl in ("public", "MISSING") or method in ("HEAD", "OPTIONS"):
            continue
        out[key] = True if decl == "any_operator" else bool(roles & set(decl.split(",")))
    return out
