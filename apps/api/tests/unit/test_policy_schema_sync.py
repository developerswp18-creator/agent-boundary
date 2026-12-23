"""The checked-in policy reference and schema must follow the server."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from agent_boundary.policy.document import validate_document
from agent_boundary.policy.schema import policy_schema

ROOT = Path(__file__).resolve().parents[4]
PRODUCT = ROOT / "docs/product"


def test_policy_reference_matches_generator() -> None:
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/gen_policy_reference.py"), "--check"],
        cwd=ROOT,
        check=True,
    )


def test_schema_matches_server_and_example_is_valid() -> None:
    schema = policy_schema()
    assert json.loads((PRODUCT / "policy-schema.v1.json").read_text(encoding="utf-8")) == schema
    guide = (PRODUCT / "policy-reference.md").read_text(encoding="utf-8")
    assert schema["x-agent-boundary"]["authoritative_validation"] in guide
    for item in schema["x-agent-boundary"]["semantic_only"]:
        assert item in guide
    for phase in ("preCondition", "postCondition"):
        for name in schema["definitions"][phase]["propertyNames"]["enum"]:
            assert f"\n| `{name}` |" in guide
    example = json.loads(guide.split("```json\n", 1)[1].split("\n```", 1)[0])
    assert validate_document(example) == []
