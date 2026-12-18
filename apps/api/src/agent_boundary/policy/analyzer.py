"""Static conflict analysis over the decidable subset (policy-studio design 3).

A rule is analyzable when its condition is a conjunction (``all``) made only of
``path_under`` and ``table_in`` leaves. Other rules are reported as
``not_analyzable``; they are never silently treated as conflict-free.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_boundary.policy.guards import path_under

ANY = None  # unconstrained dimension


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


def _leaves(cond: dict[str, Any]) -> list[dict[str, Any]] | None:
    ((name, body),) = cond.items()
    if name != "all":
        return None
    out: list[dict[str, Any]] = []
    for child in body:
        ((cn, _),) = child.items()
        if cn == "all":
            sub = _leaves(child)
            if sub is None:
                return None
            out.extend(sub)
        elif cn in ("path_under", "table_in"):
            out.append(child)
        else:
            return None
    return out


def _prefix_overlap(a: str, b: str) -> bool:
    return path_under(a, b) or path_under(b, a)


def region_of(rule: dict[str, Any]) -> Region | None:
    leaves = _leaves(rule["when"])
    if leaves is None:
        return None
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
            else:  # intersection of unions of prefixes: keep the deeper prefix of overlapping pairs
                keep = {a if path_under(a, b) else b for a in prefixes for b in new
                        if _prefix_overlap(a, b)}
                prefixes = keep
                empty = empty or not keep
        else:
            new_t = set(body["tables"])
            tables = new_t if tables is None else tables & new_t
            empty = empty or not tables
    return Region(tools, None if prefixes is None else frozenset(prefixes),
                  None if tables is None else frozenset(tables), empty)


def _subset_tools(a: frozenset[str] | None, b: frozenset[str] | None) -> bool:
    return b is None or (a is not None and a <= b)


def contained(a: Region, b: Region) -> bool:
    """True if every call matched by region ``a`` is matched by region ``b``."""
    if a.empty:
        return True
    if not _subset_tools(a.tools, b.tools):
        return False
    if b.prefixes is not None:
        if a.prefixes is None:
            return False
        if not all(any(path_under(p, q) for q in b.prefixes) for p in a.prefixes):
            return False
    if b.tables is not None:
        if a.tables is None or not a.tables <= b.tables:
            return False
    return True


def overlaps(a: Region, b: Region) -> bool:
    if a.empty or b.empty:
        return False
    if a.tools is not None and b.tools is not None and not (a.tools & b.tools):
        return False
    if a.prefixes is not None and b.prefixes is not None and not any(
        _prefix_overlap(p, q) for p in a.prefixes for q in b.prefixes
    ):
        return False
    return not (a.tables is not None and b.tables is not None and not (a.tables & b.tables))


def analyze(ir: dict[str, Any], registry_tools: set[str] | None = None) -> list[Finding]:
    findings: list[Finding] = []
    pre = [r for r in ir["rules"] if r["phase"] == "pre"]
    regions: dict[str, Region | None] = {r["id"]: region_of(r) for r in pre}
    for r in pre:
        if regions[r["id"]] is None:
            findings.append(Finding(
                "not_analyzable", "warning", (r["id"],),
                "rule uses conditions outside the analyzable subset; no conflict claim is made",
            ))
        elif regions[r["id"]].empty:  # type: ignore[union-attr]
            findings.append(Finding("unreachable_rule", "warning", (r["id"],),
                                    "rule conditions can never be satisfied together"))
    for a in pre:
        ra = regions[a["id"]]
        if ra is None or a["effect"] != "allow":
            continue
        for d in pre:
            rd = regions[d["id"]]
            if rd is None or d["effect"] != "deny" or d["id"] == a["id"]:
                continue
            if contained(ra, rd) and not ra.empty:
                findings.append(Finding(
                    "shadowed_allow", "warning", (a["id"], d["id"]),
                    f"allow rule {a['id']} is fully covered by deny rule {d['id']}",
                ))
        for q in pre:
            rq = regions[q["id"]]
            if rq is None or q["effect"] != "require_approval":
                continue
            if overlaps(ra, rq):
                findings.append(Finding(
                    "approval_overlaps_allow", "info", (a["id"], q["id"]),
                    f"allow rule {a['id']} overlaps approval rule {q['id']}; approval wins there",
                ))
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
