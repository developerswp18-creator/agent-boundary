"""Policy document validation (schema 1). Closed vocabulary, strict, with JSON pointers."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from agent_boundary.policy.guards import GuardError, normalize_prefix

SCHEMA_VERSION = 1
MAX_RULES = 500
MAX_DEPTH = 8
MAX_BYTES = 256 * 1024
EFFECTS = ("allow", "deny", "require_approval")
PHASES = ("pre", "post")
TOOL_RE = re.compile(r"^[a-z0-9_]{1,64}$")
RULE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
LABEL_RE = re.compile(r"^[a-z0-9_.-]{1,32}$")
IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

DEFAULT_LIMITS = {"max_result_bytes": 1_048_576, "max_rows": 100, "max_write_bytes": 8192}
POST_ONLY = frozenset({"result_label_in", "result_bytes_le"})


@dataclass(frozen=True)
class Issue:
    pointer: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"pointer": self.pointer, "message": self.message}


class PolicyInvalidError(Exception):
    def __init__(self, issues: list[Issue]) -> None:
        super().__init__("; ".join(f"{i.pointer}: {i.message}" for i in issues[:5]))
        self.issues = issues


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _str_list(v: Any, ptr: str, issues: list[Issue], rx: re.Pattern[str] | None = None) -> None:
    if not isinstance(v, list):
        issues.append(Issue(ptr, "must be a list"))
        return
    for i, x in enumerate(v):
        if not isinstance(x, str) or (rx and not rx.fullmatch(x)):
            issues.append(Issue(f"{ptr}/{i}", "invalid string"))


def _keys(obj: dict[str, Any], allowed: set[str], required: set[str], ptr: str,
          issues: list[Issue]) -> None:
    for k in obj:
        if k not in allowed:
            issues.append(Issue(f"{ptr}/{k}", "unknown field"))
    for k in required:
        if k not in obj:
            issues.append(Issue(f"{ptr}/{k}", "required"))


def validate_condition(node: Any, ptr: str, phase: str, depth: int, issues: list[Issue]) -> None:
    if depth > MAX_DEPTH:
        issues.append(Issue(ptr, f"nesting deeper than {MAX_DEPTH}"))
        return
    if not isinstance(node, dict) or len(node) != 1:
        issues.append(Issue(ptr, "condition must be an object with exactly one key"))
        return
    (name, body), = node.items()
    here = f"{ptr}/{name}"
    if name in POST_ONLY and phase != "post":
        issues.append(Issue(here, "only allowed in rules with phase 'post'"))
    if name in ("all", "any"):
        if not isinstance(body, list):
            issues.append(Issue(here, "must be a list"))
            return
        for i, child in enumerate(body):
            validate_condition(child, f"{here}/{i}", phase, depth + 1, issues)
    elif name == "not":
        validate_condition(body, here, phase, depth + 1, issues)
    elif name == "path_under":
        if not isinstance(body, dict):
            issues.append(Issue(here, "must be an object"))
            return
        _keys(body, {"arg", "prefixes"}, {"arg", "prefixes"}, here, issues)
        if "arg" in body and not (isinstance(body["arg"], str) and IDENT_RE.fullmatch(body["arg"])):
            issues.append(Issue(f"{here}/arg", "invalid argument name"))
        pf = body.get("prefixes")
        if not isinstance(pf, list) or not pf:
            issues.append(Issue(f"{here}/prefixes", "must be a non-empty list"))
        else:
            for i, p in enumerate(pf):
                try:
                    normalize_prefix(p)
                except GuardError as exc:
                    issues.append(Issue(f"{here}/prefixes/{i}", exc.code))
    elif name in ("arg_eq", "arg_in", "arg_le"):
        field = {"arg_eq": "value", "arg_in": "values", "arg_le": "value"}[name]
        if not isinstance(body, dict):
            issues.append(Issue(here, "must be an object"))
            return
        _keys(body, {"arg", field}, {"arg", field}, here, issues)
        if "arg" in body and not (isinstance(body["arg"], str) and IDENT_RE.fullmatch(body["arg"])):
            issues.append(Issue(f"{here}/arg", "invalid argument name"))
        v = body.get(field)
        scalar = lambda x: isinstance(x, str | bool) or _is_int(x)  # noqa: E731
        if name == "arg_eq" and field in body and not scalar(v):
            issues.append(Issue(f"{here}/value", "must be string, integer or boolean"))
        if name == "arg_le" and field in body and not _is_int(v):
            issues.append(Issue(f"{here}/value", "must be an integer"))
        if name == "arg_in" and field in body and not (
            isinstance(v, list) and v and all(scalar(x) for x in v)
        ):
            issues.append(Issue(f"{here}/values", "must be a non-empty list of scalars"))
    elif name in ("table_in", "columns_subset", "label_in", "result_label_in"):
        field = {"table_in": "tables", "columns_subset": "allowed", "label_in": "labels",
                 "result_label_in": "labels"}[name]
        if not isinstance(body, dict):
            issues.append(Issue(here, "must be an object"))
            return
        _keys(body, {field}, {field}, here, issues)
        if field in body:
            rx = LABEL_RE if "label" in name else IDENT_RE
            _str_list(body[field], f"{here}/{field}", issues, rx)
            if isinstance(body[field], list) and not body[field] and name != "columns_subset":
                issues.append(Issue(f"{here}/{field}", "must not be empty"))
    elif name in ("task_calls_le", "result_bytes_le"):
        if not isinstance(body, dict):
            issues.append(Issue(here, "must be an object"))
            return
        _keys(body, {"value"}, {"value"}, here, issues)
        if "value" in body and not (_is_int(body["value"]) and body["value"] >= 0):
            issues.append(Issue(f"{here}/value", "must be a non-negative integer"))
    else:
        issues.append(Issue(here, "unknown condition"))


def validate_document(doc: Any) -> list[Issue]:
    """Return all validation issues (empty list means valid)."""
    issues: list[Issue] = []
    if not isinstance(doc, dict):
        return [Issue("", "policy must be an object")]
    try:
        if len(json.dumps(doc, ensure_ascii=False)) > MAX_BYTES:
            return [Issue("", f"policy larger than {MAX_BYTES} bytes")]
    except (TypeError, ValueError):
        return [Issue("", "policy must be JSON serializable")]
    _keys(doc, {"schema", "name", "catalog", "limits", "rules"}, {"schema", "name", "rules"},
          "", issues)
    if doc.get("schema") != SCHEMA_VERSION or isinstance(doc.get("schema"), bool):
        issues.append(Issue("/schema", f"must be {SCHEMA_VERSION}"))
    name = doc.get("name")
    if not isinstance(name, str) or not 1 <= len(name) <= 64:
        issues.append(Issue("/name", "must be a string of 1 to 64 characters"))

    cat = doc.get("catalog", {})
    if not isinstance(cat, dict):
        issues.append(Issue("/catalog", "must be an object"))
    else:
        _keys(cat, {"tables", "paths", "redact_labels"}, set(), "/catalog", issues)
        for t, spec in (cat.get("tables", {}) or {}).items() if isinstance(
                cat.get("tables", {}), dict) else []:
            tp = f"/catalog/tables/{t}"
            if not IDENT_RE.fullmatch(str(t)) or not isinstance(spec, dict):
                issues.append(Issue(tp, "invalid table entry"))
                continue
            _keys(spec, {"columns"}, {"columns"}, tp, issues)
            cols = spec.get("columns")
            if not isinstance(cols, dict) or not cols:
                issues.append(Issue(f"{tp}/columns", "must be a non-empty object"))
                continue
            for c, labels in cols.items():
                if not IDENT_RE.fullmatch(str(c)):
                    issues.append(Issue(f"{tp}/columns/{c}", "invalid column name"))
                _str_list(labels, f"{tp}/columns/{c}", issues, LABEL_RE)
        if "tables" in cat and not isinstance(cat["tables"], dict):
            issues.append(Issue("/catalog/tables", "must be an object"))
        paths = cat.get("paths", [])
        if not isinstance(paths, list):
            issues.append(Issue("/catalog/paths", "must be a list"))
        else:
            for i, entry in enumerate(paths):
                pp = f"/catalog/paths/{i}"
                if not isinstance(entry, dict):
                    issues.append(Issue(pp, "must be an object"))
                    continue
                _keys(entry, {"prefix", "labels"}, {"prefix", "labels"}, pp, issues)
                try:
                    normalize_prefix(entry.get("prefix"))
                except GuardError as exc:
                    issues.append(Issue(f"{pp}/prefix", exc.code))
                _str_list(entry.get("labels"), f"{pp}/labels", issues, LABEL_RE)
        if "redact_labels" in cat:
            _str_list(cat["redact_labels"], "/catalog/redact_labels", issues, LABEL_RE)

    limits = doc.get("limits", {})
    if not isinstance(limits, dict):
        issues.append(Issue("/limits", "must be an object"))
    else:
        _keys(limits, set(DEFAULT_LIMITS), set(), "/limits", issues)
        for k, v in limits.items():
            if k in DEFAULT_LIMITS and not (_is_int(v) and v > 0):
                issues.append(Issue(f"/limits/{k}", "must be a positive integer"))

    rules = doc.get("rules")
    if not isinstance(rules, list):
        issues.append(Issue("/rules", "must be a list"))
        return issues
    if len(rules) > MAX_RULES:
        issues.append(Issue("/rules", f"more than {MAX_RULES} rules"))
        return issues
    seen: set[str] = set()
    for i, r in enumerate(rules):
        rp = f"/rules/{i}"
        if not isinstance(r, dict):
            issues.append(Issue(rp, "must be an object"))
            continue
        _keys(r, {"id", "effect", "description", "tools", "when", "phase"},
              {"id", "effect", "tools"}, rp, issues)
        rid = r.get("id")
        if not isinstance(rid, str) or not RULE_ID_RE.fullmatch(rid):
            issues.append(Issue(f"{rp}/id", "invalid rule id"))
        elif rid in seen:
            issues.append(Issue(f"{rp}/id", "duplicate rule id"))
        else:
            seen.add(rid)
        if r.get("effect") not in EFFECTS:
            issues.append(Issue(f"{rp}/effect", f"must be one of {list(EFFECTS)}"))
        phase = r.get("phase", "pre")
        if phase not in PHASES:
            issues.append(Issue(f"{rp}/phase", "must be 'pre' or 'post'"))
            phase = "pre"
        if phase == "post" and r.get("effect") not in ("deny", None):
            if r.get("effect") in EFFECTS:
                issues.append(Issue(f"{rp}/effect", "post rules may only deny"))
        if "description" in r and not (isinstance(r["description"], str)
                                       and len(r["description"]) <= 200):
            issues.append(Issue(f"{rp}/description", "must be a string up to 200 characters"))
        tools = r.get("tools")
        if not isinstance(tools, list) or not tools:
            issues.append(Issue(f"{rp}/tools", "must be a non-empty list"))
        else:
            for j, t in enumerate(tools):
                if t != "*" and not (isinstance(t, str) and TOOL_RE.fullmatch(t)):
                    issues.append(Issue(f"{rp}/tools/{j}", "invalid tool name"))
        if "when" in r:
            w = r["when"]
            if not isinstance(w, dict) or not w:
                issues.append(Issue(f"{rp}/when", "must be a condition object"))
            else:
                validate_condition(w, f"{rp}/when", phase, 1, issues)
    return issues
