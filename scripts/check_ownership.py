#!/usr/bin/env python3
"""Fail when a branch changes files it does not own (P-9, parallel development).

Ownership lives in docs/engineering/file-ownership.json: explicit paths and glob patterns per
owner, everything else belongs to the default owner. A branch maps to an owner by name.

Usage:
  python scripts/check_ownership.py --branch feat/atiya-operations [--base origin/develop]
  python scripts/check_ownership.py --validate          # consistency of the ownership file only
  python scripts/check_ownership.py --owner-of PATH...  # who owns these paths

Exit codes: 0 ok, 1 violations or an inconsistent ownership file, 2 usage error.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OWNERSHIP = ROOT / "docs/engineering/file-ownership.json"
INTEGRATION_BRANCHES = {"develop", "main"}
CHECK_ORDER = ("atiya", "gulshair", "hamza-story")


def load() -> dict:
    return json.loads(OWNERSHIP.read_text())


def _match(path: str, pattern: str) -> bool:
    if pattern.endswith("/**"):
        return path.startswith(pattern[:-2])
    return fnmatch.fnmatchcase(path, pattern)


def explicit_owners(doc: dict, path: str) -> list[str]:
    hits = []
    for name, spec in doc["owners"].items():
        if path in spec.get("paths", []) or any(_match(path, p) for p in spec.get("patterns", [])):
            hits.append(name)
    return hits


def owner_of(doc: dict, path: str) -> str:
    hits = explicit_owners(doc, path)
    return hits[0] if hits else doc["default_owner"]


def branch_owner(doc: dict, branch: str) -> str | None:
    if branch in INTEGRATION_BRANCHES:
        return None
    for name in (*CHECK_ORDER, doc["default_owner"]):
        if any(fnmatch.fnmatchcase(branch, b) for b in doc["owners"][name]["branches"]):
            return name
    return doc["default_owner"]


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True)
    return [line for line in out.stdout.splitlines() if line]


def validate(doc: dict) -> list[str]:
    problems = []
    seen: dict[str, str] = {}
    for name, spec in doc["owners"].items():
        for p in spec.get("paths", []):
            if p in seen:
                problems.append(f"{p} listed for {seen[p]} and {name}")
            seen[p] = name
    for f in tracked_files():
        hits = explicit_owners(doc, f)
        if len(hits) > 1:
            problems.append(f"{f} matches several owners: {hits}")
    for name, files in doc.get("handover", {}).items():
        for f in files:
            if owner_of(doc, f) != name:
                problems.append(f"handover file {f} is not owned by {name}")
    if doc["default_owner"] not in doc["owners"]:
        problems.append("default_owner is not an owner")
    return problems


def changed(base: str, head: str) -> list[tuple[str, str]]:
    mb = subprocess.run(["git", "merge-base", base, head], cwd=ROOT, capture_output=True,
                        text=True, check=True).stdout.strip()
    out = subprocess.run(["git", "diff", "--name-status", "--no-renames", f"{mb}..{head}"],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    rows = []
    for line in out.splitlines():
        status, _, path = line.partition("\t")
        rows.append((status[:1], path))
    return rows


def check_branch(doc: dict, branch: str, base: str, head: str) -> list[str]:
    me = branch_owner(doc, branch)
    if me is None:
        print(f"{branch} is an integration branch; nothing to check")
        return []
    exceptions = {p for e in doc.get("exceptions", [])
                  if fnmatch.fnmatchcase(branch, e["branch"]) for p in e["paths"]}
    frozen = set(doc.get("read_only_everywhere", []))
    problems = []
    rows = changed(base, head)
    for status, path in rows:
        owner = owner_of(doc, path)
        if path in frozen and path not in exceptions:
            problems.append(f"{path}: format-frozen; a change needs an ADR and an exception entry")
            continue
        if owner == me or path in exceptions:
            continue
        # The default owner may create stub files that are handed over to another owner.
        if (me == doc["default_owner"] and status == "A"
                and path in doc.get("handover", {}).get(owner, [])):
            continue
        problems.append(f"{path} ({status}): owned by {owner}, branch {branch} belongs to {me}")
    print(f"branch {branch} -> owner {me}; {len(rows)} changed file(s) checked against {base}")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--branch")
    ap.add_argument("--base", default="origin/develop")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--owner-of", nargs="+")
    args = ap.parse_args(argv)
    doc = load()
    if args.owner_of:
        for p in args.owner_of:
            print(f"{owner_of(doc, p)}\t{p}")
        return 0
    problems = validate(doc)
    if not args.validate:
        if not args.branch:
            ap.error("--branch is required (or use --validate / --owner-of)")
        problems += check_branch(doc, args.branch, args.base, args.head)
    for p in problems:
        print("PROBLEM:", p)
    print(f"ownership: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
