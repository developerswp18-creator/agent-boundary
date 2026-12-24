"""Shared vectors: reproducibility, and the reference verifier against the specification.

The expectations are derived from ADR 0004 and the evidence-vault design (section 6: checks,
failure reasons, exit codes, attack matrix), not copied from a run. The one known difference
from the TypeScript verifier (bzip2 archives) is explained in vectors/README.md.
The TypeScript verifier is checked against the same vectors in
apps/web/tests/unit/evidence-verify.test.ts.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "vectors"))
import generate
import run_reference

INDEPENDENT, BUNDLE = "independent", "bundle_supplied"
NOT_REPRESENTABLE = "integer not representable in canonical JSON"


def ok(trust: str = INDEPENDENT, unsigned: int = 0, contiguous: bool = True) -> tuple:
    return ("ok", trust, unsigned, contiguous)


def fail(seq: int | None, reason: str) -> tuple:
    return ("fail", seq, reason)


def malformed(message: str) -> tuple:
    return ("malformed", message)



EXPECTED: dict[str, tuple] = {
    "valid-full-trusted": ok(),
    "valid-full-untrusted": ok(BUNDLE),
    "valid-full-zip-deflated": ok(),
    "valid-unsigned-tail": ok(unsigned=2),
    "valid-trusted-key-uppercase": ok(),
    "no-checkpoints-trusted": ok(unsigned=3),
    "trusted-key-mismatch": fail(4, "checkpoint key differs from trusted key"),
    "resigned-by-other-key": fail(4, "checkpoint key differs from trusted key"),
    "declared-key-swapped": fail(4, "checkpoint signature invalid"),
    "signature-altered": fail(4, "checkpoint signature invalid"),
    "signature-not-hex": fail(4, "checkpoint signature invalid"),
    "tamper-payload": fail(5, "event hash mismatch"),
    "tamper-payload-rehashed": fail(6, "prev_hash does not match previous event"),
    "tamper-manifest-updated": fail(5, "event hash mismatch"),
    "deleted-event": fail(5, "sequence gap after 3"),
    "inserted-forged-event": fail(4, "event hash mismatch"),
    "reordered-events": fail(4, "sequence gap after 2"),
    "truncated-before-checkpoint": fail(8, "checkpoint covers events missing from bundle (truncated)"),
    "truncated-after-checkpoint": ok(),  # documented limit: undetectable
    "first-event-not-genesis": fail(1, "first event does not link to genesis"),
    "range-export-from-seq-3": ok(),
    "duplicate-sequence": fail(3, "duplicate sequence number"),
    "non-contiguous-export": ok(contiguous=False),
    "non-contiguous-with-matching-checkpoint": ok(contiguous=False),
    "manifest-hash-mismatch": fail(None, "manifest hash mismatch for events.jsonl"),
    "manifest-missing-keys-hash": fail(None, "manifest hash mismatch for keys.json"),
    "manifest-hash-uppercase": fail(None, "manifest hash mismatch for events.jsonl"),
    "manifest-files-not-object": fail(None, "manifest hash mismatch for events.jsonl"),
    "manifest-with-bom": ok(),
    "missing-events-file": malformed("missing events.jsonl"),
    "missing-manifest": malformed("missing manifest.json"),
    "manifest-not-object": malformed("manifest and keys must be objects"),
    "manifest-ledger-id-missing": malformed("manifest.ledger_id missing"),
    "contiguous-flag-truthy-string": ok(),
    "contiguous-flag-empty-list": ok(contiguous=False),
    "events-invalid-json": malformed("events.jsonl line 3: invalid JSON"),
    "events-line-not-object": malformed("events.jsonl line 2: not an object"),
    "events-invalid-utf8": malformed("bundle is not valid UTF-8"),
    "events-with-bom": malformed("events.jsonl line 1: invalid JSON"),
    "events-crlf-and-blank-lines": ok(),
    "event-row-missing-hash": fail(5, "malformed event row"),
    "event-prev-hash-short": fail(5, "malformed event row"),
    "checkpoint-missing-signature": fail(None, "malformed checkpoint"),
    "checkpoint-unknown-key-id": fail(4, "checkpoint key unknown"),
    "checkpoint-ledger-mismatch": fail(4, "checkpoint ledger mismatch"),
    "checkpoint-head-mismatch": fail(4, "checkpoint head does not match event hash"),
    "float-fraction": fail(4, "float in envelope"),
    "float-integer-valued": fail(4, "float in envelope"),
    "float-nan-token": fail(4, "float in envelope"),
    "float-exponent": fail(4, "float in envelope"),
    "int-2-pow-53": ok(),
    "int-2-pow-53-plus-1": fail(4, NOT_REPRESENTABLE),
    "int-2-pow-53-plus-2": ok(),
    "int-minus-2-pow-53-minus-1": fail(4, NOT_REPRESENTABLE),
    "int-2-pow-63": fail(4, NOT_REPRESENTABLE),
    "int-10-pow-21": ok(),
    "int-10-pow-30": fail(4, NOT_REPRESENTABLE),
    "int-4301-digits": malformed("events.jsonl line 4: invalid JSON"),
    "int-negative-zero": ok(),
    "checkpoint-seq-through-not-representable": fail(2**53 + 1, "checkpoint signature invalid"),
    "checkpoint-body-floats": ok(),
    "unicode-and-key-order": ok(),
    "unicode-line-separator": ok(),
    "lone-surrogate": fail(4, "string not representable in canonical JSON"),
    "duplicate-json-keys": ok(),
    "bool-as-seq": fail(None, "malformed event row"),
    "nesting-50": ok(),
    "nesting-5000": malformed("events.jsonl line 4: nesting deeper than 128 levels"),
    "nesting-128-levels": ok(),
    "nesting-129-levels": malformed("events.jsonl line 4: nesting deeper than 128 levels"),
    "ledger-id-lone-surrogate": malformed("manifest.ledger_id is not valid Unicode"),
    "checkpoint-seq-through-bool": fail(None, "checkpoint key unknown"),
    "keys-entry-not-object": fail(4, "checkpoint key unknown"),
    "first-envelope-not-object": fail(None, "malformed event row"),
    "zip-stored": ok(),
    "zip-extra-entry": ok(),
    "zip-nested-path": malformed("unexpected entry 'dir/events.jsonl'"),
    "zip-directory-entry": malformed("unexpected entry 'sub/'"),
    "zip-duplicate-entry": malformed("duplicate entry 'events.jsonl'"),
    "zip-bad-crc": malformed("cannot read bundle: Bad CRC-32 for file 'events.jsonl'"),
    "zip-not-an-archive": malformed("cannot read bundle: File is not a zip file"),
    "zip-bzip2": ok(),  # the browser verifier reports this one as unsupported (README)
}


@pytest.fixture(scope="module")
def results() -> dict[str, dict]:
    return {r["id"]: r for r in run_reference.run_all()}


def test_cases_json_is_reproducible_from_the_generator():
    committed = json.loads(generate.OUT.read_text(encoding="utf-8"))
    assert generate.differences(committed, json.loads(generate.render(generate.document()))) == []


def test_vectors_store_inputs_only():
    doc = json.loads(generate.OUT.read_text(encoding="utf-8"))
    assert "SYNTHETIC TEST INPUTS" in doc["description"]
    for c in doc["cases"]:
        assert set(c) == {"id", "description", "trusted_key", "bundle"}, c["id"]


def test_every_vector_has_an_expectation(results):
    assert set(results) == set(EXPECTED)


@pytest.mark.parametrize("cid", sorted(EXPECTED))
def test_reference_result_matches_the_specification(results, cid):
    got, want = results[cid], EXPECTED[cid]
    kind = want[0]
    assert got["exception"] is None, got["exception"]  # the reference never crashes on a vector
    if kind == "malformed":
        assert got["exit_code"] == 2 and got["report"] is None
        assert got["stderr"] == f"error: {want[1]}"
        return
    report = got["report"]
    if kind == "fail":
        assert got["exit_code"] == 1 and report["ok"] is False
        assert report["first_failure"] == {"seq": want[1], "reason": want[2]}
        return
    _, trust, unsigned, contiguous = want
    assert got["exit_code"] == 0 and report["ok"] is True and report["first_failure"] is None
    assert (report["key_trust"], report["chained_unsigned"], report["contiguous"]) == \
        (trust, unsigned, contiguous)
