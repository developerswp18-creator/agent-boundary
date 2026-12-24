from __future__ import annotations

import copy
import hashlib
import json
import sys

import jcs
import pytest
from ab_verifier.cli import main
from ab_verifier.verify import BundleFormatError, verify_bundle
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from helpers import build, pub_hex, write, zip_dir
from hypothesis import given
from hypothesis import strategies as st


def test_valid_bundle_verifies(tmp_path):
    parts = build()
    rep = verify_bundle(write(tmp_path, parts))
    assert rep.ok and rep.events == 12 and rep.checkpoints == 2
    assert rep.chained_unsigned == 2  # events 11 and 12 follow the last checkpoint
    assert rep.key_trust == "bundle_supplied"
    assert any("chained but unsigned" in w for w in rep.warnings)


def test_zip_bundle_and_trusted_key(tmp_path):
    parts = build()
    z = zip_dir(write(tmp_path, parts))
    rep = verify_bundle(z, trusted_key_hex=pub_hex(parts["key"]))
    assert rep.ok and rep.key_trust == "independent"


def test_modified_payload_detected_at_seq(tmp_path):
    parts = build()
    parts["events"][6]["envelope"]["payload"]["n"] = 999
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok and rep.first_failure.seq == 7
    assert "hash mismatch" in rep.first_failure.reason


def test_modified_payload_with_recomputed_event_hash_breaks_next_link(tmp_path):
    parts = build()
    e = parts["events"][6]
    e["envelope"]["payload"]["n"] = 999
    e["event_hash"] = hashlib.sha256(
        bytes.fromhex(e["prev_hash"]) + jcs.canonicalize(e["envelope"])
    ).hexdigest()
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok
    assert rep.first_failure.seq in (8, 10)  # next link or first covering checkpoint


def test_deleted_event_detected(tmp_path):
    parts = build()
    del parts["events"][3]
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok and rep.first_failure.seq == 5
    assert "gap" in rep.first_failure.reason


def test_inserted_forged_event_detected(tmp_path):
    parts = build()
    forged = copy.deepcopy(parts["events"][3])
    forged["envelope"]["payload"]["n"] = -1
    parts["events"].insert(4, forged)
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok


def test_reordered_events_detected(tmp_path):
    parts = build()
    parts["events"][2], parts["events"][3] = parts["events"][3], parts["events"][2]
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok and rep.first_failure.seq == 4


def test_wrong_signing_key_detected_with_trusted_key(tmp_path):
    parts = build()
    attacker = Ed25519PrivateKey.generate()
    forged = build(key=attacker)
    forged["events"] = parts["events"]
    rep = verify_bundle(write(tmp_path, forged), trusted_key_hex=pub_hex(parts["key"]))
    assert not rep.ok and "trusted key" in rep.first_failure.reason


def test_signature_by_other_key_than_declared_detected(tmp_path):
    parts = build()
    parts["keys"]["k1"]["public_key"] = pub_hex(Ed25519PrivateKey.generate())
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok and "signature invalid" in rep.first_failure.reason


def test_truncation_before_last_checkpoint_detected(tmp_path):
    parts = build()
    parts["events"] = parts["events"][:7]  # checkpoint at 10 now covers missing events
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok and "truncated" in rep.first_failure.reason


def test_truncation_after_last_checkpoint_is_documented_limit(tmp_path):
    parts = build()
    parts["events"] = parts["events"][:10]
    rep = verify_bundle(write(tmp_path, parts))
    assert rep.ok and rep.chained_unsigned == 0  # undetectable by design (ADR 0004)


def test_manifest_hash_mismatch_detected(tmp_path):
    d = write(tmp_path, build())
    (d / "events.jsonl").write_bytes((d / "events.jsonl").read_bytes() + b"\n")
    rep = verify_bundle(d)
    assert not rep.ok and "manifest hash mismatch" in rep.first_failure.reason


def test_non_contiguous_reports_limit(tmp_path):
    parts = build()
    parts["events"] = [e for i, e in enumerate(parts["events"]) if i % 2 == 0]
    rep = verify_bundle(write(tmp_path, parts, contiguous=False))
    assert rep.ok is True or rep.first_failure.reason.startswith("checkpoint")
    assert any("non-contiguous" in w for w in rep.warnings)


def test_float_in_envelope_rejected(tmp_path):
    parts = build()
    parts["events"][0]["envelope"]["payload"]["n"] = 1.5
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok and rep.first_failure.seq == 1


def test_malformed_bundle_raises(tmp_path):
    (tmp_path / "x").mkdir()
    with pytest.raises(BundleFormatError):
        verify_bundle(tmp_path / "x")


def test_cli_exit_codes(tmp_path, capsys):
    good = write(tmp_path, build(), name="good")
    assert main([str(good)]) == 0
    capsys.readouterr()
    bad_parts = build()
    bad_parts["events"][1]["envelope"]["payload"]["n"] = 5
    bad = write(tmp_path, bad_parts, name="bad")
    assert main([str(bad), "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False and report["first_failure"]["seq"] == 2
    assert main([str(tmp_path / "nope")]) == 2


def test_verifier_does_not_import_service_code():
    import pathlib

    src = pathlib.Path(__file__).resolve().parents[1] / "src"
    for p in src.rglob("*.py"):
        text = p.read_text()
        assert "agent_boundary" not in text, p
        assert "sqlalchemy" not in text and "fastapi" not in text, p


def test_task_scoped_export_is_not_flagged_as_truncated(tmp_path):
    parts = build()
    parts["events"] = [e for e in parts["events"] if e["envelope"]["seq"] in (2, 3, 4)]
    rep = verify_bundle(write(tmp_path, parts, contiguous=False))
    assert rep.ok, rep.first_failure


@pytest.mark.parametrize("n", [10_000, 50_000])
def test_verifier_throughput_is_measured_and_reported(tmp_path, n):
    """NF-03: measured and printed, not a claim. Sanity bound only."""
    import time

    parts = build(n=n, cp_at=(n // 2, n))
    d = write(tmp_path, parts)
    t = time.perf_counter()
    rep = verify_bundle(d)
    dt = time.perf_counter() - t
    assert rep.ok and rep.events == n
    print(f"BENCH NF-03 verifier: {n} events in {dt:.2f}s = {n / dt:,.0f} events/s")
    assert n / dt > 1000


# ---- numeric input (integers that RFC 8785 cannot represent exactly) ---------------------------
# Classification: a number the JSON parser cannot read makes the bundle malformed (exit 2). A number
# that parses but is not allowed in an envelope (any float, or an integer that is not exactly an
# IEEE 754 double that canonical JSON reads back unchanged) fails verification (exit 1) at its seq.

NOT_REPRESENTABLE = [2**53 + 1, -(2**53 + 1), 2**63, 10**30]


@pytest.mark.parametrize("value", NOT_REPRESENTABLE)
def test_unrepresentable_integer_is_reported_not_raised(tmp_path, value):
    rep = verify_bundle(write(tmp_path, build(payloads={4: {"n": value}})))
    assert not rep.ok
    assert rep.first_failure.seq == 4
    assert rep.first_failure.reason == "integer not representable in canonical JSON"


def test_cli_reports_unrepresentable_integer_with_exit_1(tmp_path, capsys):
    bundle = write(tmp_path, build(payloads={4: {"n": [1, {"deep": 2**63}]}}))
    assert main([str(bundle), "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False
    assert report["first_failure"] == {"seq": 4,
                                       "reason": "integer not representable in canonical JSON"}


def test_unrepresentable_sequence_number_is_reported_at_that_sequence(tmp_path):
    parts = build()
    parts["events"][2]["envelope"]["seq"] = 2**53 + 1
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok and rep.first_failure.seq == 2**53 + 1
    assert rep.first_failure.reason == "integer not representable in canonical JSON"


@pytest.mark.parametrize("value", [2**53, -(2**53), 2**53 + 2, 10**21, 2**1023])
def test_large_integers_that_canonical_json_represents_still_verify(tmp_path, value):
    rep = verify_bundle(write(tmp_path, build(payloads={4: {"n": value}})))
    assert rep.ok, rep.first_failure


@pytest.mark.parametrize("value", [1.0, 1.5, float("nan"), float("inf")])
def test_floats_are_still_reported_as_floats(tmp_path, value):
    rep = verify_bundle(write(tmp_path, build(payloads={4: {"n": value, "big": 2**63}})))
    assert not rep.ok and rep.first_failure.seq == 4
    assert rep.first_failure.reason == "float in envelope"


def test_integer_too_long_to_parse_makes_the_bundle_malformed(tmp_path, capsys):
    limit = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(0)  # building the input needs more than Python's default 4300 digits
    try:
        bundle = write(tmp_path, build(payloads={4: {"n": 10**4300}}))
    finally:
        sys.set_int_max_str_digits(limit)
    with pytest.raises(BundleFormatError, match=r"events\.jsonl line 4: invalid JSON"):
        verify_bundle(bundle)
    assert main([str(bundle)]) == 2


def test_unrepresentable_checkpoint_field_fails_the_signature_check(tmp_path):
    parts = build()
    parts["cps"][0]["body"]["seq_through"] = 2**53 + 1
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok and rep.first_failure.seq == 2**53 + 1
    assert rep.first_failure.reason == "checkpoint signature invalid"


@given(st.integers(min_value=-(2**53), max_value=2**53))
def test_canonical_json_writes_every_integer_up_to_2_53_exactly(value):
    # The verifier skips the library check for these magnitudes; this pins that assumption.
    assert jcs.canonicalize(value) == str(value).encode()


# ---- cross-language discrepancies (T-EV-21) ------------------------------------------------------
# Inputs a verifier must answer with a report or a clean exit 2, never a traceback.


def test_exporter_line_separators_inside_strings_still_verify(tmp_path):
    # The exporter writes ensure_ascii=False, so these characters appear raw inside strings.
    parts = build(payloads={4: {"s": "a\u2028b\u2029c\u0085d"}})
    rep = verify_bundle(write(tmp_path, parts, ensure_ascii=False))
    assert rep.ok, rep.first_failure


def test_manifest_files_that_is_not_an_object_counts_as_no_hashes(tmp_path):
    d = write(tmp_path, build())
    m = json.loads((d / "manifest.json").read_text())
    m["files"] = []
    (d / "manifest.json").write_text(json.dumps(m))
    rep = verify_bundle(d)
    assert not rep.ok
    assert rep.first_failure.as_dict() == {"seq": None,
                                           "reason": "manifest hash mismatch for events.jsonl"}


def test_key_entry_that_is_not_an_object_is_an_unknown_key(tmp_path):
    parts = build()
    parts["keys"]["k1"] = "not an object"
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok and rep.first_failure.as_dict() == {"seq": 5,
                                                          "reason": "checkpoint key unknown"}


def test_first_envelope_that_is_not_an_object_is_reported(tmp_path):
    parts = build()
    parts["events"][0]["envelope"] = [1, 2]
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok
    assert rep.first_failure.as_dict() == {"seq": None, "reason": "malformed event row"}
    assert any("does not start at genesis" in w for w in rep.warnings)


@pytest.mark.parametrize("payload", [{"s": "\ud800"}, {"\udc00": 1}])
def test_lone_surrogate_in_an_envelope_fails_at_its_sequence(tmp_path, payload):
    rep = verify_bundle(write(tmp_path, build(payloads={4: payload})))
    assert not rep.ok
    assert rep.first_failure.as_dict() == {"seq": 4,
                                           "reason": "string not representable in canonical JSON"}


def test_lone_surrogate_in_the_ledger_id_is_malformed(tmp_path, capsys):
    d = write(tmp_path, build())
    m = json.loads((d / "manifest.json").read_text())
    m["ledger_id"] = "\ud800" + m["ledger_id"]
    (d / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(BundleFormatError, match=r"manifest\.ledger_id is not valid Unicode"):
        verify_bundle(d)
    assert main([str(d)]) == 2


def test_boolean_sequence_number_is_a_malformed_row(tmp_path):
    parts = build()
    parts["events"][0]["envelope"]["seq"] = True
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok
    assert rep.first_failure.as_dict() == {"seq": None, "reason": "malformed event row"}


def test_boolean_checkpoint_sequence_is_an_unknown_key(tmp_path):
    parts = build()
    parts["cps"][0]["body"]["seq_through"] = True
    rep = verify_bundle(write(tmp_path, parts))
    assert not rep.ok
    assert rep.first_failure.as_dict() == {"seq": None, "reason": "checkpoint key unknown"}


def _nested(levels: int) -> list:
    value: list = []
    for _ in range(levels - 1):
        value = [value]
    return value


def test_nesting_up_to_128_levels_verifies(tmp_path):
    # row (1) > envelope (2) > payload (3) > 125 lists = 128 levels
    rep = verify_bundle(write(tmp_path, build(payloads={4: {"d": _nested(125)}})))
    assert rep.ok, rep.first_failure


@pytest.mark.parametrize("levels", [126, 5000])
def test_deeper_nesting_is_malformed_without_a_recursion_error(tmp_path, levels):
    d = write(tmp_path, build(payloads={4: {"d": []}}))
    ev = d / "events.jsonl"
    ev.write_text(ev.read_text().replace('"d": []', '"d": ' + "[" * levels + "]" * levels, 1))
    with pytest.raises(BundleFormatError, match=r"events\.jsonl line 4: nesting deeper than 128"):
        verify_bundle(d)


def test_deeply_nested_manifest_is_malformed(tmp_path):
    d = write(tmp_path, build())
    (d / "manifest.json").write_text('{"x": ' + "[" * 200 + "]" * 200 + "}")
    with pytest.raises(BundleFormatError, match="invalid JSON: nesting deeper than 128"):
        verify_bundle(d)


def test_duplicate_archive_entry_is_rejected(tmp_path):
    import warnings
    import zipfile

    z = zip_dir(write(tmp_path, build()))
    with warnings.catch_warnings(), zipfile.ZipFile(z, "a") as zf:
        warnings.simplefilter("ignore")
        zf.writestr("events.jsonl", b"{}\n")
    with pytest.raises(BundleFormatError, match=r"duplicate entry 'events\.jsonl'"):
        verify_bundle(z)


def test_bzip2_archives_still_verify(tmp_path):
    import zipfile

    d = write(tmp_path, build())
    z = tmp_path / "bzip2.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_BZIP2) as zf:
        for p in sorted(d.iterdir()):
            zf.write(p, p.name)
    assert verify_bundle(z).ok


# ---- archives that zipfile rejects with exceptions other than BadZipFile -----------------------
# Test fixtures: each archive is a valid bundle written by zipfile, then byte-patched by hand to
# carry one unsupported feature or defect in the events.jsonl entry. The CLI runs in a subprocess so
# that its real exit code and stderr are checked: exit 2 with a reason, never a traceback.


def _patched_zip(tmp_path, patch, deflate=False):
    import struct
    import zipfile

    d = write(tmp_path, build())
    z = tmp_path / "patched.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED if deflate else zipfile.ZIP_STORED) as zf:
        for p in sorted(d.iterdir()):
            zf.write(p, p.name)
    data = bytearray(z.read_bytes())
    count, _size, pos = struct.unpack_from("<HII", data, data.rindex(b"PK\x05\x06") + 10)
    entries = {}
    for _ in range(count):  # central directory: offset of each record and of its local header
        n, m, k = struct.unpack_from("<HHH", data, pos + 28)
        (local,) = struct.unpack_from("<I", data, pos + 42)
        entries[bytes(data[pos + 46:pos + 46 + n])] = (pos, local)
        pos += 46 + n + m + k
    patch(data, *entries[b"events.jsonl"])
    z.write_bytes(bytes(data))
    return z


def _assert_clean_exit_2(bundle, reason):
    import subprocess

    res = subprocess.run([sys.executable, "-m", "ab_verifier.cli", str(bundle)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=120, check=False)
    assert res.returncode == 2, res.stderr
    assert "Traceback" not in res.stderr
    assert res.stderr.startswith("error: cannot read bundle: "), res.stderr
    assert reason in res.stderr, res.stderr


def test_encrypted_entry_is_malformed_without_a_traceback(tmp_path):
    def patch(data, cd, _local):
        data[cd + 8] |= 0x01  # general purpose flag bit 0: the entry is encrypted

    _assert_clean_exit_2(_patched_zip(tmp_path, patch), "is encrypted")


def test_unsupported_compression_method_is_malformed_without_a_traceback(tmp_path):
    def patch(data, cd, _local):
        data[cd + 10:cd + 12] = (99).to_bytes(2, "little")  # method 99 (AES)

    _assert_clean_exit_2(_patched_zip(tmp_path, patch), "unsupported archive feature")


def test_unsupported_zip_version_is_malformed_without_a_traceback(tmp_path):
    def patch(data, cd, _local):
        data[cd + 6:cd + 8] = (64).to_bytes(2, "little")  # version needed to extract: 6.4

    _assert_clean_exit_2(_patched_zip(tmp_path, patch), "zip file version 6.4")


def test_corrupt_deflate_data_is_malformed_without_a_traceback(tmp_path):
    def patch(data, _cd, local):
        n = int.from_bytes(data[local + 26:local + 28], "little")
        m = int.from_bytes(data[local + 28:local + 30], "little")
        data[local + 30 + n + m] = 0xFF  # first deflate block has the reserved block type 3

    _assert_clean_exit_2(_patched_zip(tmp_path, patch, deflate=True), "corrupt archive data")


def test_utf8_flagged_name_that_is_not_utf8_is_malformed_without_a_traceback(tmp_path):
    def patch(data, cd, _local):
        data[cd + 9] |= 0x08  # general purpose flag bit 11: the name is UTF-8
        data[cd + 46] = 0xFF  # but 0xFF never occurs in UTF-8

    _assert_clean_exit_2(_patched_zip(tmp_path, patch), "entry name is not valid UTF-8")
