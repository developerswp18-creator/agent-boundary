#!/usr/bin/env python3
"""Run the Python reference verifier (``ab_verifier.cli.main``) on every shared vector.

Each bundle is written byte for byte from ``cases.json`` to a temporary directory and passed to
the real CLI entry point with ``--json`` (and ``--trusted-key`` when the case has one). Prints a
JSON list of results: exit code, the parsed report (exit 0 or 1), stderr, and the name of an
uncaught exception, if any (the interpreter would report that as exit code 1).

    python run_reference.py [cases.json] > results.json

Python's int-string limit is pinned to its default (4300 digits) so results do not depend on the
environment. Used by test_vectors.py and by the TypeScript agreement test.
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from ab_verifier.cli import main as cli_main

HERE = Path(__file__).resolve().parent
DEFAULT_INT_MAX_STR_DIGITS = 4300


def content(spec: dict[str, str]) -> bytes:
    return spec["text"].encode("utf-8") if "text" in spec else base64.b64decode(spec["base64"])


def materialize(bundle: dict[str, Any], root: Path) -> Path:
    if bundle["kind"] == "zip":
        path = root / "bundle.zip"
        path.write_bytes(base64.b64decode(bundle["base64"]))
        return path
    path = root / "bundle"
    path.mkdir()
    for name, spec in bundle["files"].items():
        (path / name).write_bytes(content(spec))
    return path


def run_case(case: dict[str, Any]) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="ab-vector-") as tmp:
        path = materialize(case["bundle"], Path(tmp))
        args = [str(path), "--json"]
        if case["trusted_key"] is not None:
            args += ["--trusted-key", case["trusted_key"]]
        out, err = io.StringIO(), io.StringIO()
        exception = None
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli_main(args)
            except Exception as exc:  # an uncaught error is a finding, recorded rather than hidden
                code, exception = 1, type(exc).__name__
        text = out.getvalue().strip()
        report = json.loads(text) if exception is None and code in (0, 1) and text else None
        stderr = err.getvalue().strip().replace(str(path), "<bundle>")
        return {"id": case["id"], "exit_code": code, "report": report, "stderr": stderr,
                "exception": exception}


def run_all(cases_path: Path = HERE / "cases.json") -> list[dict[str, Any]]:
    sys.set_int_max_str_digits(DEFAULT_INT_MAX_STR_DIGITS)
    doc = json.loads(cases_path.read_text(encoding="utf-8"))
    return [run_case(c) for c in doc["cases"]]


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "cases.json"
    print(json.dumps(run_all(target), indent=1))
