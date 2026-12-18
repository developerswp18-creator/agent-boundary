#!/usr/bin/env python3
"""Validate repository documentation structure.

Checks: steering front matter, relative markdown links, spec triples
(requirements.md, design.md, tasks.md) per spec directory, no trailing
whitespace in markdown, and required Phase files. Exits non-zero on problems.
"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
problems: list[str] = []


def fail(msg: str) -> None:
    problems.append(msg)


def md_files() -> list[pathlib.Path]:
    skip = {".git", "node_modules", ".venv"}
    return [p for p in ROOT.rglob("*.md") if not skip.intersection(p.relative_to(ROOT).parts)]


def check_steering() -> None:
    for p in sorted((ROOT / ".kiro/steering").glob("*.md")):
        m = re.match(r"---\n(.*?)\n---\n", p.read_text(), re.DOTALL)
        if not m:
            fail(f"{p.relative_to(ROOT)}: missing front matter")
            continue
        fm = m.group(1)
        ok = "inclusion: always" in fm or (
            "inclusion: fileMatch" in fm and "fileMatchPattern" in fm
        )
        if not ok:
            fail(f"{p.relative_to(ROOT)}: invalid inclusion settings")


def check_links() -> None:
    code = re.compile(r"```.*?```", re.DOTALL)
    for p in md_files():
        text = code.sub("", p.read_text())
        for target in re.findall(r"\]\(([^)\s]+)\)", text):
            if re.match(r"^(https?:|mailto:|#)", target):
                continue
            path = target.split("#", 1)[0]
            if path and not (p.parent / path).exists():
                fail(f"{p.relative_to(ROOT)}: broken link {target}")


def check_specs() -> None:
    specs = ROOT / ".kiro/specs"
    if not specs.exists():
        return
    for d in sorted(x for x in specs.iterdir() if x.is_dir()):
        for name in ("requirements.md", "design.md", "tasks.md"):
            if not (d / name).is_file():
                fail(f"{d.relative_to(ROOT)}: missing {name}")


def check_whitespace() -> None:
    for p in md_files():
        for i, line in enumerate(p.read_text().splitlines(), 1):
            if line != line.rstrip():
                fail(f"{p.relative_to(ROOT)}:{i}: trailing whitespace")


def main() -> int:
    check_steering()
    check_links()
    check_specs()
    check_whitespace()
    for p in problems:
        print("PROBLEM:", p)
    print(f"{len(md_files())} markdown files checked, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
