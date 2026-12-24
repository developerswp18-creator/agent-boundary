"""scripts/check_vitest_agreement.py: the agreement suite must run completely when present."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("cva", ROOT / "scripts/check_vitest_agreement.py")
cva = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(cva)

IDS = ["a", "b", "zip-bzip2"]


def tree(tmp: Path, *, suite=True, vectors=True, runner=True) -> Path:
    if suite:
        (tmp / cva.SUITE).parent.mkdir(parents=True, exist_ok=True)
        (tmp / cva.SUITE).write_text("// suite")
    v = tmp / "packages/verifier/tests/vectors"
    v.mkdir(parents=True, exist_ok=True)
    if vectors:
        (v / "cases.json").write_text(json.dumps({"cases": [{"id": i} for i in IDS]}))
    if runner:
        (v / "run_reference.py").write_text("")
    return tmp


def t(title: str, block: str, status: str = "passed") -> dict:
    return {"title": title, "fullName": f"{block} {title}", "ancestorTitles": [block],
            "status": status}


def report(tmp: Path, tests: list[dict]) -> Path:
    p = tmp / "report.json"
    p.write_text(json.dumps({"testResults": [{"name": str(tmp / cva.SUITE),
                                              "assertionResults": tests}]}))
    return p


def good() -> list[dict]:
    return ([t(i, cva.SPEC) for i in IDS] + [t(cva.COVERAGE, cva.AGREEMENT)]
            + [t(i + cva.SAME, cva.AGREEMENT) for i in ("a", "b")]
            + [t("zip-bzip2" + cva.DIFF, cva.AGREEMENT)])


def test_complete_run_passes(tmp_path):
    root = tree(tmp_path)
    assert cva.check(report(root, good()), root) == []


def test_absent_suite_claims_nothing(tmp_path, capsys):
    root = tree(tmp_path, suite=False)
    assert cva.check(root / "missing.json", root) == []
    assert "no agreement is claimed" in capsys.readouterr().out


@pytest.mark.parametrize("kw", [{"vectors": False}, {"runner": False}])
def test_missing_vectors_or_runner_fail(tmp_path, kw):
    root = tree(tmp_path, **kw)
    assert cva.check(report(root, good()), root)


def test_skipped_agreement_fails(tmp_path):
    root = tree(tmp_path)
    tests = [x if cva.AGREEMENT not in x["ancestorTitles"] else {**x, "status": "skipped"}
             for x in good()]
    problems = cva.check(report(root, tests), root)
    assert any(p.startswith("skipped") for p in problems)


def test_suite_not_in_report_fails(tmp_path):
    root = tree(tmp_path)
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"testResults": []}))
    assert "did not run" in cva.check(p, root)[0]


def test_missing_vector_check_fails(tmp_path):
    root = tree(tmp_path)
    tests = [x for x in good() if x["title"] != "b" + cva.SAME]
    problems = cva.check(report(root, tests), root)
    assert any("expected 4" in p for p in problems) and any("vector b" in p for p in problems)


def test_bzip2_counted_as_equal_fails(tmp_path):
    root = tree(tmp_path)
    tests = [x for x in good() if "zip-bzip2" + cva.DIFF != x["title"]]
    tests.append(t("zip-bzip2" + cva.SAME, cva.AGREEMENT))
    assert any("documented difference" in p for p in cva.check(report(root, tests), root))


def test_bzip2_must_run_as_unsupported_in_the_spec_block(tmp_path):
    root = tree(tmp_path)
    tests = [x for x in good() if not (x["title"] == "zip-bzip2" and cva.SPEC in
                                       x["ancestorTitles"])]
    assert any("unsupported" in p for p in cva.check(report(root, tests), root))
