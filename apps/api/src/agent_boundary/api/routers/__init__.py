"""Feature routers registered next to the core routes (P-1, parallel development).

Each module owns one area and exports ``router``. ``PREFIXES`` lists the URL namespaces an area
may use; ``tests/security/test_router_registry.py`` enforces them so two areas can never claim
the same path, and the existing authorization tests cover every route added here.

Contract for a route in a feature router (see docs/engineering/parallel-development.md):
- full path starting with ``/v1/``, inside the area's namespace;
- ``Depends(authz(...))`` or ``Depends(public())`` exactly like ``api/routes.py``;
- a row in ``docs/operations/permissions/<area>.md``;
- request models with ``extra="forbid"``; errors as ``{"code": ..., "detail": ...}``;
- state changes append ledger events in the same transaction.
"""

from __future__ import annotations

from fastapi import APIRouter

from agent_boundary.api.routers import agent, analyst, evidence_read, operations

# Order is the registration order after api/routes.py. Core routes always win on equal paths,
# which the registry test forbids anyway.
ROUTERS: list[tuple[str, APIRouter]] = [
    ("operations", operations.router),
    ("evidence", evidence_read.router),
    ("agent", agent.router),
    ("analyst", analyst.router),
]

# Namespaces per area. A path belongs to an area if it equals a prefix or starts with prefix + "/"
# (or prefix + "?" style query, which never appears in a route path).
PREFIXES: dict[str, tuple[str, ...]] = {
    "operations": ("/v1/analytics",),
    "evidence": ("/v1/replay", "/v1/lab", "/v1/evidence/checkpoints", "/v1/evidence/events",
                 "/v1/evidence/verifications"),
    "agent": ("/v1/agent-runs",),
    "analyst": ("/v1/investigations",),
}

# Areas whose routes must not change state.
READ_ONLY_PREFIXES: tuple[str, ...] = ("/v1/replay", "/v1/evidence/checkpoints",
                                       "/v1/evidence/events")
