"""Result inspection for post-execution guardrails (labels, redaction)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

REDACTED = "[redacted]"


def result_labels(tool: str, nargs: Mapping[str, Any], text: str, catalog: Mapping[str, Any],
                  call_labels: list[str]) -> tuple[list[str], dict[str, list[str]]]:
    """Labels present in a result, plus the per-column labels used for redaction.

    Labels come from the policy catalog only. There is no content scanning.
    If a database result cannot be parsed, every column label of the table is assumed
    present (conservative).
    """
    if tool.startswith(("filesystem__", "evidence__")):
        return sorted(call_labels), {}
    cols_cat = catalog.get("tables", {}).get(nargs.get("table"), {}).get("columns", {})
    try:
        data = json.loads(text)
        columns = list(data["columns"])
    except (ValueError, KeyError, TypeError):
        columns = list(cols_cat)
    per_col = {c: list(cols_cat.get(c, [])) for c in columns}
    labels = sorted({lbl for lbls in per_col.values() for lbl in lbls})
    return labels, per_col


def redact_result(
    text: str, per_col: Mapping[str, list[str]], redact_labels: set[str]
) -> str | None:
    """Replace labeled columns. Returns None if the result cannot be redacted safely."""
    try:
        data = json.loads(text)
        columns = list(data["columns"])
        rows = data["rows"]
    except (ValueError, KeyError, TypeError):
        return None
    hidden = {i for i, c in enumerate(columns) if redact_labels & set(per_col.get(c, []))}
    data["rows"] = [[REDACTED if i in hidden else v for i, v in enumerate(r)] for r in rows]
    data["redacted_columns"] = [columns[i] for i in sorted(hidden)]
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)
