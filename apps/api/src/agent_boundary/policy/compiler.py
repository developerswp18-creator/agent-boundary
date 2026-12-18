"""Deterministic compilation of a policy document to IR plus hash (ADR 0003)."""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from typing import Any

from agent_boundary.policy.document import (
    DEFAULT_LIMITS,
    PolicyInvalidError,
    validate_document,
)
from agent_boundary.policy.guards import normalize_prefix

EVALUATOR_VERSION = "1.0.0"


@dataclass(frozen=True)
class CompiledPolicy:
    ir: dict[str, Any]
    ir_hash: str


def _key(node: Any) -> str:
    return json.dumps(node, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _norm_cond(node: dict[str, Any]) -> dict[str, Any]:
    ((name, body),) = node.items()
    if name in ("all", "any"):
        kids = {_key(c): c for c in (_norm_cond(c) for c in body)}
        return {name: [kids[k] for k in sorted(kids)]}
    if name == "not":
        return {"not": _norm_cond(body)}
    if name == "path_under":
        pf = sorted({normalize_prefix(p) for p in body["prefixes"]})
        return {name: {"arg": body["arg"], "prefixes": pf}}
    if name == "arg_in":
        vals = {_key(v): v for v in body["values"]}
        return {name: {"arg": body["arg"], "values": [vals[k] for k in sorted(vals)]}}
    if name in ("table_in", "columns_subset", "label_in", "result_label_in"):
        field = next(iter(body))
        return {name: {field: sorted(set(body[field]))}}
    return {name: copy.deepcopy(body)}


def compile_policy(doc: Any) -> CompiledPolicy:
    """Validate and compile. Same document in any key or insertion order gives the same IR."""
    from agent_boundary.evidence.canonical import canonical_bytes

    issues = validate_document(doc)
    if issues:
        raise PolicyInvalidError(issues)
    cat_in = doc.get("catalog", {})
    tables = {
        t: {"columns": {c: sorted(set(lbls)) for c, lbls in spec["columns"].items()}}
        for t, spec in cat_in.get("tables", {}).items()
    }
    paths: list[dict[str, Any]] = sorted(
        (
            {"prefix": normalize_prefix(p["prefix"]), "labels": sorted(set(p["labels"]))}
            for p in cat_in.get("paths", [])
        ),
        key=lambda p: str(p["prefix"]),
    )
    rules = []
    for r in sorted(doc["rules"], key=lambda r: r["id"]):
        rules.append(
            {
                "id": r["id"],
                "effect": r["effect"],
                "phase": r.get("phase", "pre"),
                "description": r.get("description", ""),
                "tools": sorted(set(r["tools"])),
                "when": _norm_cond(r["when"]) if r.get("when") else {"all": []},
            }
        )
    ir = {
        "schema": 1,
        "name": doc["name"],
        "catalog": {
            "tables": tables,
            "paths": paths,
            "redact_labels": sorted(set(cat_in.get("redact_labels", []))),
        },
        "limits": {**DEFAULT_LIMITS, **doc.get("limits", {})},
        "rules": rules,
    }
    return CompiledPolicy(ir, hashlib.sha256(canonical_bytes(ir)).hexdigest())
