#!/usr/bin/env python3
"""Fail if a document cites a test function (in backticks) that does not exist.

Keeps verification documents honest: every named test must be a real test in the repository.
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main() -> int:
    cited: dict[str, set[str]] = {}
    for p in (ROOT / "docs").rglob("*.md"):
        for n in re.findall(r"`(test_[a-z0-9_]+)`", p.read_text()):
            cited.setdefault(n, set()).add(str(p.relative_to(ROOT)))
    files = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True,
                           text=True, check=True).stdout.split()
    defined: set[str] = set()
    for f in files:
        if "/tests/" in f or f.startswith("tests/"):
            defined |= set(re.findall(r"def (test_[a-z0-9_]+)", (ROOT / f).read_text()))
    missing = {n: sorted(w) for n, w in cited.items() if n not in defined}
    for n, where in sorted(missing.items()):
        print(f"PROBLEM: {n} cited in {', '.join(where)} but not defined")
    print(f"{len(cited)} cited tests, {len(missing)} missing")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
