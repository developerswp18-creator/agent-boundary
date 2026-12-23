"""Grant validation and the conservative policy-ceiling check (authorization design 2)."""

from __future__ import annotations

from typing import Any

from agent_boundary.policy.analyzer import Region, region_of
from agent_boundary.policy.guards import (
    DB_TOOLS,
    EVIDENCE_TOOLS,
    FS_TOOLS,
    MAX_EVIDENCE_LIMIT,
    MAX_SEQ,
    UUID_RE,
    GuardError,
    normalize_prefix,
    path_under,
)

MAX_BUDGET = 10_000
CONSTRAINT_KEYS = {
    "filesystem__read_file": {"path_prefixes", "max_bytes"},
    "filesystem__list_directory": {"path_prefixes", "max_bytes"},
    "filesystem__write_file": {"path_prefixes", "max_bytes", "require_approval"},
    "postgres__select_rows": {"tables", "max_rows"},
    "postgres__insert_row": {"tables", "require_approval"},
    **{t: {"task_ids", "through_seq", "max_rows"} for t in EVIDENCE_TOOLS},
}
MAX_EVIDENCE_TASKS = 20


class GrantInvalidError(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def _int(v: Any, lo: int, hi: int, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise GrantInvalidError("grant_invalid", f"{what} must be an integer {lo}..{hi}")
    return v


def validate_grant(doc: Any, max_ttl_s: int, *, allow_evidence: bool = False) -> dict[str, Any]:
    """Return a normalized grant document or raise GrantInvalidError.

    Evidence tools are accepted only when ``allow_evidence`` is set, which only the security
    analyst service does (services/analyst.py) after checking the requesting operator may read
    every task in ``task_ids``. Grants issued through ``POST /v1/tasks`` can never name them, so
    no operator can obtain evidence of tasks they could not read otherwise.
    """
    if not isinstance(doc, dict) or set(doc) != {"tools", "budget", "ttl_seconds"}:
        raise GrantInvalidError("grant_invalid", "grant needs exactly tools, budget, ttl_seconds")
    tools = doc["tools"]
    if not isinstance(tools, dict) or not tools:
        raise GrantInvalidError("grant_invalid", "tools must be a non-empty object")
    out_tools: dict[str, Any] = {}
    for tool, cons in tools.items():
        if tool not in CONSTRAINT_KEYS:
            raise GrantInvalidError("grant_invalid", f"unknown tool {tool}")
        if tool in EVIDENCE_TOOLS and not allow_evidence:
            raise GrantInvalidError("grant_invalid", f"{tool} is reserved for the security analyst")
        if not isinstance(cons, dict) or set(cons) - CONSTRAINT_KEYS[tool]:
            raise GrantInvalidError("grant_invalid", f"bad constraints for {tool}")
        norm: dict[str, Any] = {}
        if tool in FS_TOOLS:
            pf = cons.get("path_prefixes")
            if not isinstance(pf, list) or not pf:
                raise GrantInvalidError("grant_invalid", f"{tool} needs path_prefixes")
            try:
                norm["path_prefixes"] = sorted({normalize_prefix(p) for p in pf})
            except GuardError as exc:
                raise GrantInvalidError("grant_invalid", f"path prefix: {exc.code}") from exc
            if "max_bytes" in cons:
                norm["max_bytes"] = _int(cons["max_bytes"], 1, 10_000_000, "max_bytes")
        if tool in DB_TOOLS:
            tb = cons.get("tables")
            if not isinstance(tb, dict) or not tb:
                raise GrantInvalidError("grant_invalid", f"{tool} needs tables")
            norm["tables"] = {}
            for name, cols in tb.items():
                if not (isinstance(cols, list) and cols and all(isinstance(c, str) for c in cols)):
                    raise GrantInvalidError("grant_invalid", "table columns must be a list")
                norm["tables"][name] = sorted(set(cols))
            if "max_rows" in cons:
                norm["max_rows"] = _int(cons["max_rows"], 1, 1000, "max_rows")
        if tool in EVIDENCE_TOOLS:
            ids = cons.get("task_ids")
            if (not isinstance(ids, list) or not 1 <= len(ids) <= MAX_EVIDENCE_TASKS
                    or not all(isinstance(i, str) and UUID_RE.match(i) for i in ids)):
                raise GrantInvalidError("grant_invalid", f"{tool} needs task_ids (UUIDs)")
            norm["task_ids"] = sorted(set(ids))
            norm["through_seq"] = _int(cons.get("through_seq"), 0, MAX_SEQ, "through_seq")
            if "max_rows" in cons:
                norm["max_rows"] = _int(cons["max_rows"], 1, MAX_EVIDENCE_LIMIT, "max_rows")
        if "require_approval" in cons:
            if not isinstance(cons["require_approval"], bool):
                raise GrantInvalidError("grant_invalid", "require_approval must be boolean")
            norm["require_approval"] = cons["require_approval"]
        out_tools[tool] = norm
    budget = doc["budget"]
    if not isinstance(budget, dict) or set(budget) != {"max_calls"}:
        raise GrantInvalidError("grant_invalid", "budget must be {max_calls}")
    return {
        "schema": 1,
        "tools": out_tools,
        "budget": {"max_calls": _int(budget["max_calls"], 1, MAX_BUDGET, "max_calls")},
        "ttl_seconds": _int(doc["ttl_seconds"], 1, max_ttl_s, "ttl_seconds"),
    }


def _covers(region: Region, prefixes: list[str] | None, tables: set[str] | None) -> bool:
    if region.empty:
        return False
    if region.prefixes is not None:
        if prefixes is None:
            return False
        if not all(any(path_under(p, q) for q in region.prefixes) for p in prefixes):
            return False
    if region.tables is not None:
        if tables is None or not tables <= region.tables:
            return False
    return True


def check_ceiling(grant: dict[str, Any], ir: dict[str, Any]) -> None:
    """Raise GrantInvalidError('grant_exceeds_policy') unless the policy provably permits it.

    Conservative: a grant is accepted only if, for each tool, one analyzable allow or
    approval rule covers all of the grant's path prefixes and tables. Runtime evaluation
    still applies per call (AZ-10), so this check only prevents issuing hopeless grants.
    """
    limits = ir["limits"]
    for tool, cons in grant["tools"].items():
        cands = [r for r in ir["rules"] if r["phase"] == "pre"
                 and r["effect"] in ("allow", "require_approval")
                 and ("*" in r["tools"] or tool in r["tools"])]
        prefixes = cons.get("path_prefixes")
        tables = set(cons["tables"]) if "tables" in cons else None
        ok = False
        for r in cands:
            region = region_of(r)
            # Only exact regions can prove coverage; envelopes over-approximate.
            if region.exact and _covers(region, prefixes, tables):
                ok = True
                break
        if not ok:
            raise GrantInvalidError("grant_exceeds_policy", f"policy does not permit {tool} here")
        if cons.get("max_rows", 0) > limits["max_rows"]:
            raise GrantInvalidError("grant_exceeds_policy", "max_rows above policy limit")
