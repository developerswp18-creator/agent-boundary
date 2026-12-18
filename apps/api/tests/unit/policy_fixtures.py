"""Test inputs: a small policy used across tests. Outcomes come from the real evaluator."""

from __future__ import annotations

import copy

POLICY = {
    "schema": 1,
    "name": "test-policy",
    "catalog": {
        "tables": {"customers": {"columns": {"id": [], "display_name": [], "email": ["pii"],
                                              "plan": []}}},
        "paths": [{"prefix": "/restricted", "labels": ["restricted"]}],
        "redact_labels": ["pii"],
    },
    "limits": {"max_rows": 100},
    "rules": [
        {"id": "R1", "effect": "allow", "tools": ["filesystem__read_file",
                                                   "filesystem__list_directory"],
         "when": {"all": [{"path_under": {"arg": "path", "prefixes": ["/public", "/scratch"]}}]}},
        {"id": "R2", "effect": "allow", "tools": ["postgres__select_rows"],
         "when": {"all": [{"table_in": {"tables": ["customers"]}}]}},
        {"id": "R3", "effect": "require_approval",
         "tools": ["filesystem__write_file", "postgres__insert_row"], "when": {"all": []}},
        {"id": "R4", "effect": "deny", "tools": ["*"],
         "when": {"any": [{"label_in": {"labels": ["restricted"]}}]}},
        {"id": "R5", "effect": "deny", "phase": "post", "tools": ["*"],
         "when": {"any": [{"result_label_in": {"labels": ["secret"]}}]}},
    ],
}


def policy() -> dict:
    return copy.deepcopy(POLICY)


def inp(tool: str, args: dict, *, grant_tool: dict | None = None, labels=(), approval=None,
        binding="b1", calls_used=0, phase="pre", result=None) -> dict:
    return {
        "schema": 1, "phase": phase, "now": "2026-01-01T00:00:00Z",
        "task": {"calls_used": calls_used, "budget": 100},
        "grant_tool": grant_tool if grant_tool is not None else {},
        "call": {"tool": tool, "args": args, "labels": list(labels), "binding_hash": binding},
        "approval": approval or {"present": False, "binding_hash": None},
        "result": result,
    }
