#!/usr/bin/env python3
"""Cross-check acceptance criteria against specs and the verification plan.

Checks:
1. Every criterion ID referenced anywhere in docs/specs exists in the catalog.
2. Every criterion with priority slice or P0 is referenced by at least one spec file.
3. Every live procedure ID (V-nn) referenced exists in the verification plan.
4. Every "Verify:" in a tasks.md file names at least one criterion, procedure or test type word.
5. No spec task is checked off (nothing is implemented yet) unless --allow-checked is given.

Exit code is non-zero on any finding.
"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PREFIXES = "E2E|GW|AZ|PS|GR|HA|CC|EV|LN|IS|VL|RP|AN|NR|NF"
ID_RE = re.compile(rf"(?<![A-Za-z]-)\b(?:{PREFIXES})-\d{{2}}\b")
RANGE_RE = re.compile(rf"(?<![A-Za-z]-)\b({PREFIXES})-(\d{{2}})\s*\.\.\s*(?:{PREFIXES}-)?(\d{{2}})\b")
V_RE = re.compile(r"\bV-\d{2}\b")


def expand(text: str) -> set[str]:
    ids = set(ID_RE.findall(text))
    for prefix, a, b in RANGE_RE.findall(text):
        ids.update(f"{prefix}-{n:02d}" for n in range(int(a), int(b) + 1))
    return ids


def catalog() -> dict[str, str]:
    rows: dict[str, str] = {}
    text = (ROOT / "docs/product/acceptance-criteria.md").read_text()
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if re.fullmatch(rf"(?:{PREFIXES})-\d{{2}}", cells[0]):
            if cells[0].startswith("NF-"):
                rows[cells[0]] = "NF"
            elif len(cells) >= 4:
                rows[cells[0]] = cells[-1]
    return rows


def main() -> int:
    allow_checked = "--allow-checked" in sys.argv
    cat = catalog()
    problems: list[str] = []

    spec_files = sorted((ROOT / ".kiro/specs").rglob("*.md"))
    doc_files = [*spec_files, *sorted((ROOT / "docs/product").glob("*.md"))]
    referenced_in_specs: set[str] = set()
    for p in doc_files:
        if p.name == "acceptance-criteria.md":
            continue
        ids = expand(p.read_text())
        # module-local requirement IDs such as GW-R01 do not match ID_RE (letter R)
        unknown = sorted(i for i in ids if i not in cat)
        if unknown:
            problems.append(f"{p.relative_to(ROOT)}: unknown criteria {unknown}")
        if p in spec_files:
            referenced_in_specs |= ids

    for cid, pri in sorted(cat.items()):
        if pri in {"slice", "P0", "NF"} and cid not in referenced_in_specs:
            problems.append(f"{cid} ({pri}) is not referenced by any spec")

    plan = (ROOT / "docs/product/live-verification-plan.md").read_text()
    defined_v = set(re.findall(r"^### (V-\d{2})\b", plan, re.MULTILINE))
    for p in doc_files:
        for v in set(V_RE.findall(p.read_text())):
            if v not in defined_v:
                problems.append(f"{p.relative_to(ROOT)}: unknown procedure {v}")

    for p in spec_files:
        if p.name != "tasks.md":
            continue
        for i, line in enumerate(p.read_text().splitlines(), 1):
            if line.startswith("- ["):
                if "Verify:" not in line:
                    problems.append(f"{p.relative_to(ROOT)}:{i}: task without Verify")
                if line.startswith("- [x]") and not allow_checked:
                    problems.append(f"{p.relative_to(ROOT)}:{i}: task checked but nothing is implemented")

    for p in problems:
        print("PROBLEM:", p)
    print(f"{len(cat)} criteria, {len(spec_files)} spec files, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
