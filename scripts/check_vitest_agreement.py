#!/usr/bin/env python3
"""Fail unless the TypeScript/Python verifier agreement suite really ran (T-EV-21 support).

Reads a Vitest JSON report. When the agreement suite (apps/web/tests/unit/evidence-verify.test.ts)
is not part of this revision, it says so and passes without claiming any agreement. When it is:

* the shared vectors (packages/verifier/tests/vectors/cases.json) and the reference runner
  (run_reference.py) must exist;
* the suite must appear in the report and nothing in it may be skipped, pending or failed;
* the agreement block must contain exactly one check per vector plus one coverage check
  (82 vectors -> 83 checks), each vector exactly once, either as "same result as the
  reference" or as a "documented difference";
* a zip-bzip2 vector, if present, must be a documented difference (never counted as equal), and
  the specification block must have run it as the browser's explicit unsupported result.

Usage: check_vitest_agreement.py REPORT.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITE = "apps/web/tests/unit/evidence-verify.test.ts"
VECTORS = ROOT / "packages/verifier/tests/vectors/cases.json"
RUNNER = ROOT / "packages/verifier/tests/vectors/run_reference.py"
AGREEMENT = "shared vectors: agreement with the Python reference verifier"
SPEC = "shared vectors: TypeScript verifier against the specification"
SAME = ": same result as the reference"
DIFF = ": documented difference is still exactly as documented"
COVERAGE = "ran the reference on every vector"


def check(report_path: Path, root: Path = ROOT) -> list[str]:
    if not (root / SUITE).exists():
        print(f"{SUITE} is not part of this revision: no agreement is claimed or checked")
        return []
    problems: list[str] = []
    vectors = root / VECTORS.relative_to(ROOT)
    runner = root / RUNNER.relative_to(ROOT)
    for p in (vectors, runner):
        if not p.exists():
            problems.append(f"agreement suite present but {p.relative_to(root)} is missing")
    if problems:
        return problems
    ids = [c["id"] for c in json.loads(vectors.read_text())["cases"]]
    if not ids:
        return ["cases.json has no vectors"]
    try:
        report = json.loads(report_path.read_text())
    except (OSError, ValueError) as exc:
        return [f"cannot read the Vitest report {report_path}: {exc}"]
    files = [f for f in report.get("testResults", []) if str(f.get("name", "")).endswith(SUITE)]
    if len(files) != 1:
        return [f"{SUITE} did not run (found {len(files)} result entries)"]
    tests = files[0].get("assertionResults", [])
    for t in tests:
        if t.get("status") != "passed":
            problems.append(f"{t.get('status')}: {t.get('fullName')}")
    agreement = [t for t in tests if AGREEMENT in t.get("ancestorTitles", [])]
    if len(agreement) != len(ids) + 1:
        problems.append(f"agreement block has {len(agreement)} checks; expected {len(ids) + 1}"
                        f" ({len(ids)} vectors + 1 coverage check)")
    titles = [t["title"] for t in agreement]
    if titles.count(COVERAGE) != 1:
        problems.append("the reference coverage check did not run exactly once")
    same = {t[: -len(SAME)] for t in titles if t.endswith(SAME)}
    diff = {t[: -len(DIFF)] for t in titles if t.endswith(DIFF)}
    for cid in ids:
        n = int(cid in same) + int(cid in diff)
        if n != 1:
            problems.append(f"vector {cid} appears {n} times in the agreement block")
    extra = (same | diff) - set(ids)
    if extra:
        problems.append(f"agreement checks for unknown vectors: {sorted(extra)}")
    if "zip-bzip2" in ids:
        if "zip-bzip2" in same or "zip-bzip2" not in diff:
            problems.append("zip-bzip2 must be a documented difference, never counted as equal")
        spec = [t for t in tests
                if SPEC in t.get("ancestorTitles", []) and t["title"] == "zip-bzip2"]
        if len(spec) != 1 or spec[0].get("status") != "passed":
            problems.append("zip-bzip2 must run in the specification block as the browser's"
                            " explicit unsupported result")
    if not problems:
        print(f"agreement: {len(ids)} vectors, {len(agreement)} checks passed"
              f" ({len(same)} same result, {len(diff)} documented difference"
              f"{'s' if len(diff) != 1 else ''}: {', '.join(sorted(diff))}; 1 coverage)")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    problems = check(Path(argv[1]))
    for p in problems:
        print("PROBLEM:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
