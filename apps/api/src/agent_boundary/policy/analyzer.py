"""Static conflict analysis (policy-studio design 3).

Each rule gets a *region* over three dimensions: tools, path prefixes and tables.

* An **exact** region means the rule's conditions are fully captured by those dimensions.
* An **envelope** region is a sound over-approximation (a superset of the calls the rule can
  match). It is produced when a rule uses conditions outside the model, such as data labels or
  argument values. Those conditions can only narrow the rule, so ignoring them never hides a
  possible overlap, but it also means containment cannot be *proven*.

Findings therefore come in two strengths. Definite findings need exact regions where the proof
requires it. "Possible" findings are reported when only envelopes overlap or nest. A rule that
uses unsupported conditions is always reported (``not_analyzable``) with the condition names,
and is never treated as conflict-free.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_boundary.policy.guards import path_under


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    rule_ids: tuple[str, ...]
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "severity": self.severity,
                "rule_ids": list(self.rule_ids), "message": self.message}


@dataclass(frozen=True)
class Region:
    tools: frozenset[str] | None  # None = all tools
    prefixes: frozenset[str] | None
    tables: frozenset[str] | None
    empty: bool = False
    exact: bool = True
    unsupported: tuple[str, ...] = ()


def _merge_any(children: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Union of same-kind leaves: any[path_under a, path_under b] is path_under(a union b)."""
    kinds = set()
    for c in children:
        ((name, body),) = c.items()
        kinds.add((name, body.get("arg") if name == "path_under" else None))
    if len(kinds) != 1:
        return None
    ((name, arg),) = kinds
    if name == "path_under":
        return {"path_under": {"arg": arg,
                               "prefixes": sorted({p for c in children
                                                   for p in c["path_under"]["prefixes"]})}}
    if name == "table_in":
        return {"table_in": {"tables": sorted({t for c in children
                                               for t in c["table_in"]["tables"]})}}
    return None


def _walk(cond: dict[str, Any], leaves: list[dict[str, Any]], unsupported: list[str]) -> None:
    ((name, body),) = cond.items()
    if name == "all":
        for child in body:
            _walk(child, leaves, unsupported)
    elif name in ("path_under", "table_in"):
        leaves.append(cond)
    elif name == "any" and body and all(
        next(iter(c)) in ("path_under", "table_in") for c in body
    ):
        merged = _merge_any(body)
        if merged is not None:
            leaves.append(merged)
        else:
            unsupported.append("any")
    else:
        unsupported.append(name)


def region_of(rule: dict[str, Any]) -> Region:
    leaves: list[dict[str, Any]] = []
    unsupported: list[str] = []
    _walk(rule["when"], leaves, unsupported)
    tools = None if "*" in rule["tools"] else frozenset(rule["tools"])
    prefixes: set[str] | None = None
    tables: set[str] | None = None
    empty = False
    for leaf in leaves:
        ((name, body),) = leaf.items()
        if name == "path_under":
            new = set(body["prefixes"])
            if prefixes is None:
                prefixes = new
            else:
                prefixes = {a if path_under(a, b) else b for a in prefixes for b in new
                            if path_under(a, b) or path_under(b, a)}
                empty = empty or not prefixes
        else:
            new_t = set(body["tables"])
            tables = new_t if tables is None else tables & new_t
            empty = empty or not tables
    return Region(tools, None if prefixes is None else frozenset(prefixes),
                  None if tables is None else frozenset(tables), empty,
                  exact=not unsupported, unsupported=tuple(sorted(set(unsupported))))


def _subset_tools(a: frozenset[str] | None, b: frozenset[str] | None) -> bool:
    return b is None or (a is not None and a <= b)


def contained(a: Region, b: Region) -> bool:
    """True if the envelope of ``a`` lies inside the envelope of ``b`` (both over-approximate)."""
    if a.empty:
        return True
    if not _subset_tools(a.tools, b.tools):
        return False
    if b.prefixes is not None:
        if a.prefixes is None or not all(any(path_under(p, q) for q in b.prefixes)
                                         for p in a.prefixes):
            return False
    if b.tables is not None and (a.tables is None or not a.tables <= b.tables):
        return False
    return True


def overlaps(a: Region, b: Region) -> bool:
    """True if the envelopes may share a call. Sound: never False when a real overlap exists."""
    if a.empty or b.empty:
        return False
    if a.tools is not None and b.tools is not None and not (a.tools & b.tools):
        return False
    if a.prefixes is not None and b.prefixes is not None and not any(
        path_under(p, q) or path_under(q, p) for p in a.prefixes for q in b.prefixes
    ):
        return False
    return not (a.tables is not None and b.tables is not None and not (a.tables & b.tables))


def _why(r: Region) -> str:
    return ", ".join(r.unsupported)


def analyze(ir: dict[str, Any], registry_tools: set[str] | None = None) -> list[Finding]:
    findings: list[Finding] = []
    pre = [r for r in ir["rules"] if r["phase"] == "pre"]
    reg = {r["id"]: region_of(r) for r in pre}
    for r in pre:
        region = reg[r["id"]]
        if not region.exact:
            findings.append(Finding(
                "not_analyzable", "warning", (r["id"],),
                f"rule {r['id']} uses conditions the analyzer cannot reason about "
                f"({_why(region)}); it was analyzed only by tool, path and table scope, so "
                "findings involving it are marked possible and no conflict-free claim is made"))
        elif region.empty:
            findings.append(Finding("unreachable_rule", "warning", (r["id"],),
                                    "rule conditions can never be satisfied together"))
    for a in pre:
        ra = reg[a["id"]]
        if a["effect"] != "allow" or ra.empty:
            continue
        for d in pre:
            rd = reg[d["id"]]
            if d["effect"] != "deny" or d["id"] == a["id"] or not contained(ra, rd):
                continue
            if rd.exact:
                findings.append(Finding(
                    "shadowed_allow", "warning", (a["id"], d["id"]),
                    f"allow rule {a['id']} is fully covered by deny rule {d['id']}"))
            else:
                findings.append(Finding(
                    "possibly_shadowed_allow", "info", (a["id"], d["id"]),
                    f"deny rule {d['id']} may cover allow rule {a['id']} depending on "
                    f"{_why(rd)}; not provable statically"))
        for q in pre:
            rq = reg[q["id"]]
            if q["effect"] != "require_approval" or not overlaps(ra, rq):
                continue
            if ra.exact and rq.exact:
                findings.append(Finding(
                    "approval_overlaps_allow", "info", (a["id"], q["id"]),
                    f"allow rule {a['id']} overlaps approval rule {q['id']}; approval wins there"))
            else:
                findings.append(Finding(
                    "possible_overlap", "info", (a["id"], q["id"]),
                    f"allow rule {a['id']} may overlap approval rule {q['id']}; at least one "
                    "depends on conditions the analyzer cannot reason about"))
    if registry_tools is not None:
        for tool in sorted(registry_tools):
            if not any(
                r["effect"] in ("allow", "require_approval")
                and ("*" in r["tools"] or tool in r["tools"])
                for r in pre
            ):
                findings.append(Finding("no_default_coverage", "info", (),
                                        f"no rule can allow tool {tool}"))
    return sorted(findings, key=lambda f: (f.code, f.rule_ids))
