"""Evidence area router (owner: Gulshair, feat/gulshair-evidence).

Namespaces: ``/v1/replay`` and ``/v1/evidence/checkpoints``, ``/v1/evidence/events`` (GET only,
never upstream contact), ``/v1/lab`` and ``/v1/evidence/verifications``. The existing
``/v1/evidence/exports`` and ``/v1/evidence/status`` stay in ``api/routes.py``.

Intentionally empty until the evidence workstream adds real, tested routes.
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()
