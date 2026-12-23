"""scripts/check_ownership.py: ownership resolution and branch mapping (P-9)."""

from __future__ import annotations

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_ownership", ROOT / "scripts/check_ownership.py")
co = importlib.util.module_from_spec(spec)
spec.loader.exec_module(co)
DOC = co.load()


def test_ownership_file_is_consistent():
    assert co.validate(DOC) == []


def test_branches_map_to_one_owner():
    assert co.branch_owner(DOC, "feat/atiya-operations") == "atiya"
    assert co.branch_owner(DOC, "feat/gulshair-evidence") == "gulshair"
    assert co.branch_owner(DOC, "feat/hamza-story") == "hamza-story"
    assert co.branch_owner(DOC, "feat/hamza-agent") == "hamza-agent"
    assert co.branch_owner(DOC, "infra/anything") == "hamza-agent"
    assert co.branch_owner(DOC, "develop") is None


def test_owner_resolution_for_shared_and_area_files():
    o = co.owner_of
    assert o(DOC, "apps/web/src/app/globals.css") == "hamza-agent"
    assert o(DOC, "pnpm-lock.yaml") == "hamza-agent"
    assert o(DOC, "apps/api/src/agent_boundary/api/routes.py") == "hamza-agent"
    assert o(DOC, "apps/web/src/app/app/policies/page.tsx") == "atiya"
    assert o(DOC, "apps/web/src/features/policy/PolicyMonaco.tsx") == "atiya"
    assert o(DOC, "apps/api/src/agent_boundary/api/routers/operations.py") == "atiya"
    assert o(DOC, "apps/web/src/app/app/evidence/page.tsx") == "gulshair"
    assert o(DOC, "apps/web/src/app/app/replay/compare/page.tsx") == "gulshair"
    assert o(DOC, "apps/api/src/agent_boundary/api/routers/evidence_read.py") == "gulshair"
    assert o(DOC, "packages/verifier/src/ab_verifier/verify.py") == "gulshair"
    assert o(DOC, "packages/verifier/pyproject.toml") == "hamza-agent"
    assert o(DOC, "apps/web/src/components/scene/Scene.tsx") == "hamza-story"


def test_frozen_evidence_formats_are_listed():
    assert "apps/api/src/agent_boundary/evidence/canonical.py" in DOC["read_only_everywhere"]
    assert "apps/api/src/agent_boundary/evidence/chain.py" in DOC["read_only_everywhere"]
