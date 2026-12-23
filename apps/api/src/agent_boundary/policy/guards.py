"""Pure argument guards: canonical paths and database argument validation.

Guards run before policy evaluation. They normalize arguments (so hashing and
approval binding see one canonical form) and reject anything malformed.
Symlink escapes cannot be seen by pure code; the upstream filesystem server
enforces containment with realpath as a second layer (guardrails design 4).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Any

MAX_PATH = 1024
MAX_SEGMENT = 255
IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
FILTER_OPS = frozenset({"eq", "lt", "le", "gt", "ge"})
MAX_COLUMNS = 50
MAX_FILTERS = 10
MAX_STR = 256
MAX_LIMIT = 1000
DEFAULT_LIMIT = 50

FS_TOOLS = frozenset(
    {"filesystem__read_file", "filesystem__list_directory", "filesystem__write_file"}
)
DB_TOOLS = frozenset({"postgres__select_rows", "postgres__insert_row"})
# Read-only investigation tools served by the evidence upstream (security analyst, AN-01).
# Every one is scoped by ``task_id`` and by ``through_seq`` (the investigation's snapshot); the
# grant lists the allowed task ids and the highest sequence (policy/evaluator.grant_violations).
EVIDENCE_TOOLS = frozenset({
    "evidence__task_overview", "evidence__list_events", "evidence__list_calls",
    "evidence__get_call", "evidence__policy_rules", "evidence__checkpoint_coverage",
})
KNOWN_TOOLS = FS_TOOLS | DB_TOOLS | EVIDENCE_TOOLS
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
EVENT_TYPE_RE = re.compile(r"^[a-z][a-z_.]{0,63}$")
MAX_EVIDENCE_LIMIT = 100
MAX_SEQ = 2**62


class GuardError(Exception):
    """Argument rejected by a guard. ``code`` is a stable reason code."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def canonical_path(raw: Any) -> str:
    """Return the canonical virtual path or raise GuardError."""
    if not isinstance(raw, str) or not raw:
        raise GuardError("path_invalid", "path must be a non-empty string")
    if len(raw) > MAX_PATH:
        raise GuardError("path_invalid", "path too long")
    if "\\" in raw:
        raise GuardError("path_invalid", "backslash not allowed")
    for ch in raw:
        if ord(ch) < 0x20 or ord(ch) == 0x7F:
            raise GuardError("path_invalid", "control character")
    nfc = unicodedata.normalize("NFC", raw)
    if unicodedata.normalize("NFKC", nfc) != nfc:
        raise GuardError("path_invalid", "compatibility characters not allowed")
    if not nfc.startswith("/"):
        raise GuardError("path_invalid", "path must start with /")
    body = nfc[1:]
    if body.endswith("/"):
        body = body[:-1]
    if body == "":
        return "/"
    segments = body.split("/")
    for seg in segments:
        if seg in ("", ".", ".."):
            raise GuardError("path_traversal", "empty, dot or dot-dot segment")
        if len(seg) > MAX_SEGMENT:
            raise GuardError("path_invalid", "segment too long")
    return "/" + "/".join(segments)


def normalize_prefix(prefix: Any) -> str:
    """Canonical prefix with a trailing slash (root stays "/")."""
    p = canonical_path(prefix)
    return p if p == "/" else p + "/"


def path_under(path: str, prefix: str) -> bool:
    """Component-wise containment. ``prefix`` must come from normalize_prefix."""
    if prefix == "/":
        return path.startswith("/")
    return path == prefix[:-1] or path.startswith(prefix)


def _ident(value: Any, what: str) -> str:
    if not isinstance(value, str) or not IDENT_RE.fullmatch(value):
        raise GuardError("identifier_invalid", what)
    return value


def _scalar(value: Any) -> str | int | bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        if abs(value) > 2**53:
            raise GuardError("value_invalid", "integer out of range")
        return value
    if isinstance(value, str):
        if len(value) > MAX_STR or "\x00" in value:
            raise GuardError("value_invalid", "string too long or contains NUL")
        return unicodedata.normalize("NFC", value)
    raise GuardError("value_invalid", "values must be string, integer or boolean")


def _catalog_table(catalog: Mapping[str, Any], table: str) -> Mapping[str, Any]:
    tables = catalog.get("tables", {})
    if table not in tables:
        raise GuardError("table_not_in_catalog", table)
    return tables[table]["columns"]


def _only_keys(args: Mapping[str, Any], allowed: set[str]) -> None:
    extra = set(args) - allowed
    if extra:
        raise GuardError("arguments_invalid", f"unexpected keys {sorted(extra)}")


def _uuid(value: Any, what: str) -> str:
    if not isinstance(value, str) or not UUID_RE.match(value.lower()):
        raise GuardError("arguments_invalid", f"{what} must be a UUID")
    return value.lower()


def _seq(value: Any, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_SEQ:
        raise GuardError("arguments_invalid", f"{what} must be a non-negative integer")
    return value


def _evidence_args(tool: str, args: Mapping[str, Any]) -> dict[str, Any]:
    """Evidence tools: every call names a task and the snapshot sequence; nothing else is free."""
    extra = {
        "evidence__task_overview": set(),
        "evidence__list_events": {"after_seq", "types", "limit"},
        "evidence__list_calls": {"limit"},
        "evidence__get_call": {"call_id"},
        "evidence__policy_rules": {"policy_version_id", "rule_ids"},
        "evidence__checkpoint_coverage": set(),
    }[tool]
    _only_keys(args, {"task_id", "through_seq"} | extra)
    out: dict[str, Any] = {"task_id": _uuid(args.get("task_id"), "task_id"),
                           "through_seq": _seq(args.get("through_seq"), "through_seq")}
    if "limit" in extra:
        limit = args.get("limit", DEFAULT_LIMIT)
        if isinstance(limit, bool) or not isinstance(limit, int) or not (
                1 <= limit <= MAX_EVIDENCE_LIMIT):
            raise GuardError("arguments_invalid", "limit out of range")
        out["limit"] = limit
    if "after_seq" in extra:
        out["after_seq"] = _seq(args.get("after_seq", 0), "after_seq")
        types = args.get("types", [])
        if not isinstance(types, list) or len(types) > 10 or not all(
                isinstance(t, str) and EVENT_TYPE_RE.match(t) for t in types):
            raise GuardError("arguments_invalid", "types must be up to 10 event type prefixes")
        out["types"] = sorted(set(types))
    if "call_id" in extra:
        out["call_id"] = _uuid(args.get("call_id"), "call_id")
    if "policy_version_id" in extra:
        out["policy_version_id"] = _uuid(args.get("policy_version_id"), "policy_version_id")
        rule_ids = args.get("rule_ids", [])
        if not isinstance(rule_ids, list) or len(rule_ids) > 50 or not all(
                isinstance(r, str) and 0 < len(r) <= 64 for r in rule_ids):
            raise GuardError("arguments_invalid", "rule_ids must be up to 50 short strings")
        out["rule_ids"] = sorted(set(rule_ids))
    return out


def normalize_args(tool: str, args: Any, catalog: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and canonicalize tool arguments against the policy catalog."""
    if tool not in KNOWN_TOOLS:
        raise GuardError("unknown_tool", tool)
    if not isinstance(args, Mapping):
        raise GuardError("arguments_invalid", "arguments must be an object")
    if tool in EVIDENCE_TOOLS:
        return _evidence_args(tool, args)
    if tool in ("filesystem__read_file", "filesystem__list_directory"):
        _only_keys(args, {"path"})
        return {"path": canonical_path(args.get("path"))}
    if tool == "filesystem__write_file":
        _only_keys(args, {"path", "content"})
        content = args.get("content")
        if not isinstance(content, str) or "\x00" in content:
            raise GuardError("arguments_invalid", "content must be a string without NUL")
        path = canonical_path(args.get("path"))
        if path == "/":
            raise GuardError("path_invalid", "cannot write to root")
        return {"path": path, "content": unicodedata.normalize("NFC", content)}
    if tool == "postgres__select_rows":
        _only_keys(args, {"table", "columns", "filters", "limit"})
        table = _ident(args.get("table"), "table")
        cols_cat = _catalog_table(catalog, table)
        cols = args.get("columns")
        if not isinstance(cols, list) or not cols or len(cols) > MAX_COLUMNS:
            raise GuardError("arguments_invalid", "columns must be a non-empty list")
        seen: list[str] = []
        for c in cols:
            name = _ident(c, "column")
            if name not in cols_cat:
                raise GuardError("column_not_in_catalog", name)
            if name in seen:
                raise GuardError("arguments_invalid", "duplicate column")
            seen.append(name)
        filters_in = args.get("filters", [])
        if not isinstance(filters_in, list) or len(filters_in) > MAX_FILTERS:
            raise GuardError("arguments_invalid", "filters must be a short list")
        filters = []
        for f in filters_in:
            if not isinstance(f, Mapping):
                raise GuardError("arguments_invalid", "filter must be an object")
            _only_keys(f, {"column", "op", "value"})
            fc = _ident(f.get("column"), "filter column")
            if fc not in cols_cat:
                raise GuardError("column_not_in_catalog", fc)
            if f.get("op") not in FILTER_OPS:
                raise GuardError("arguments_invalid", "operator not allowed")
            filters.append({"column": fc, "op": f["op"], "value": _scalar(f.get("value"))})
        limit = args.get("limit", DEFAULT_LIMIT)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
            raise GuardError("arguments_invalid", "limit out of range")
        return {"table": table, "columns": seen, "filters": filters, "limit": limit}
    # postgres__insert_row
    _only_keys(args, {"table", "values"})
    table = _ident(args.get("table"), "table")
    cols_cat = _catalog_table(catalog, table)
    values = args.get("values")
    if not isinstance(values, Mapping) or not values or len(values) > MAX_COLUMNS:
        raise GuardError("arguments_invalid", "values must be a non-empty object")
    out: dict[str, Any] = {}
    for k in sorted(values):
        name = _ident(k, "column")
        if name not in cols_cat:
            raise GuardError("column_not_in_catalog", name)
        out[name] = _scalar(values[k])
    return {"table": table, "values": out}


def labels_for_call(tool: str, nargs: Mapping[str, Any], catalog: Mapping[str, Any]) -> list[str]:
    """Data labels implied by normalized arguments, from the policy catalog."""
    labels: set[str] = set()
    if tool in EVIDENCE_TOOLS:
        return []  # evidence is scoped by task and sequence in the grant, not by data labels
    if tool in FS_TOOLS:
        for entry in catalog.get("paths", []):
            if path_under(nargs["path"], entry["prefix"]):
                labels.update(entry["labels"])
    else:
        table = nargs["table"]
        cols_cat = catalog.get("tables", {}).get(table, {}).get("columns", {})
        used = list(nargs.get("columns", [])) + [f["column"] for f in nargs.get("filters", [])]
        used += list(nargs.get("values", {}))
        for c in used:
            labels.update(cols_cat.get(c, []))
    return sorted(labels)
