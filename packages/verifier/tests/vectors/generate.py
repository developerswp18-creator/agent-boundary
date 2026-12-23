#!/usr/bin/env python3
"""Deterministic generator for the shared evidence-verifier vectors (SYNTHETIC TEST INPUTS).

Writes ``cases.json``: one bundle per case (named files, or a ZIP) and the trusted key to pass,
if any. It stores inputs only. What each case must produce is asserted by the tests
(``test_vectors.py`` and ``apps/web/tests/unit/evidence-verify.test.ts``), never stored here.

Keys are derived from fixed public labels and Ed25519 signatures are deterministic, so every byte
is reproducible. The keys exist only for these vectors.

    python generate.py           # rewrite cases.json
    python generate.py --check   # exit 1 if cases.json differs from what this script produces
"""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import sys
import warnings
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jcs
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

HERE = Path(__file__).resolve().parent
OUT = HERE / "cases.json"
LEDGER = "00000000-0000-0000-0000-0000000000a1"
GENESIS = hashlib.sha256(b"agent-boundary/ledger/v1/" + LEDGER.encode()).digest()
STAMP = "2026-01-01T00:00:00.000000Z"


def _key(label: str) -> Ed25519PrivateKey:
    seed = hashlib.sha256(f"agent-boundary synthetic test vector key {label}".encode()).digest()
    return Ed25519PrivateKey.from_private_bytes(seed)


KEY_A, KEY_B = _key("A"), _key("B")


def pub(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canon(value: Any) -> bytes:
    """JCS bytes; for values jcs refuses, the escaped JSON a non-conforming producer would hash."""
    try:
        return jcs.canonicalize(value)
    except ValueError:
        return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def envelope(seq: Any, payload: Any = None) -> dict[str, Any]:
    n = seq if isinstance(seq, int) else 0
    return {"id": f"00000000-0000-4000-8000-{n:012d}", "seq": seq, "type": "test.synthetic",
            "occurred_at": STAMP, "task_id": None, "call_id": None, "trace_id": f"{n:032x}",
            "actor": {"kind": "system", "id": "vector-generator"},
            "payload": {"n": seq} if payload is None else payload, "schema": 1}


def chain(envs: list[dict[str, Any]], prev: bytes = GENESIS) -> tuple[list[dict[str, Any]], list[bytes]]:
    rows, hashes = [], []
    for env in envs:
        h = hashlib.sha256(prev + canon(env)).digest()
        rows.append({"envelope": env, "prev_hash": prev.hex(), "event_hash": h.hex()})
        hashes.append(h)
        prev = h
    return rows, hashes


def checkpoint(through: Any, head: str, key: Ed25519PrivateKey = KEY_A, key_id: str = "k1",
               ledger: str = LEDGER, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    body = {"v": 1, "ledger_id": ledger, "seq_through": through, "head_hash": head,
            "key_id": key_id, "created_at": STAMP, **(extra or {})}
    return {"body": body, "signature": key.sign(hashlib.sha256(canon(body)).digest()).hex()}


@dataclass
class Parts:
    rows: list[dict[str, Any]]
    cps: list[dict[str, Any]]
    keys: dict[str, Any]
    hashes: dict[int, str]
    contiguous: Any = True
    manifest_extra: dict[str, Any] = field(default_factory=dict)


def standard(n: int = 8, cps: tuple[int, ...] = (4, 8), key: Ed25519PrivateKey = KEY_A,
             payloads: dict[int, Any] | None = None, first: int = 1, prev: bytes = GENESIS) -> Parts:
    envs = [envelope(s, (payloads or {}).get(s)) for s in range(first, first + n)]
    rows, hashes = chain(envs, prev)
    by_seq = {first + i: h.hex() for i, h in enumerate(hashes)}
    return Parts(rows, [checkpoint(t, by_seq[t], key) for t in cps],
                 {"k1": {"public_key": pub(key)}}, by_seq)


def jsonl(rows: list[dict[str, Any]], ensure_ascii: bool = False) -> bytes:
    """One record per line, written like the exporter (sorted keys, compact, ensure_ascii=False)."""
    return "".join(json.dumps(r, sort_keys=True, ensure_ascii=ensure_ascii, separators=(",", ":"))
                   + "\n" for r in rows).encode()


def files(p: Parts, events: bytes | None = None, checkpoints: bytes | None = None,
          keys: bytes | None = None, manifest: Callable[[dict[str, Any]], Any] | None = None
          ) -> dict[str, bytes]:
    ev = jsonl(p.rows) if events is None else events
    cp = jsonl(p.cps) if checkpoints is None else checkpoints
    ks = json.dumps(p.keys, sort_keys=True).encode() if keys is None else keys
    m: dict[str, Any] = {"format": 1, "ledger_id": LEDGER, "contiguous": p.contiguous,
                         "files": {"events.jsonl": sha(ev), "checkpoints.jsonl": sha(cp),
                                   "keys.json": sha(ks)},
                         "generator": {"name": "synthetic test vectors", "version": "1"},
                         **p.manifest_extra}
    doc = manifest(m) if manifest else m
    return {"events.jsonl": ev, "checkpoints.jsonl": cp, "keys.json": ks,
            "manifest.json": json.dumps(doc, sort_keys=True).encode()}


def zipped(fs: dict[str, bytes], method: int = zipfile.ZIP_STORED,
           extra: tuple[tuple[str, bytes], ...] = ()) -> bytes:
    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # duplicate names are wanted in one case
        with zipfile.ZipFile(buf, "w") as zf:
            for name, data in [*sorted(fs.items()), *extra]:
                info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = method
                info.create_system = 3
                info.external_attr = 0o644 << 16
                zf.writestr(info, data)
    return buf.getvalue()


def resign(p: Parts, key: Ed25519PrivateKey = KEY_A) -> None:
    for cp in p.cps:
        cp["signature"] = key.sign(hashlib.sha256(canon(cp["body"])).digest()).hex()


def rehash(p: Parts) -> None:
    """Recompute the chain after editing envelopes and re-sign checkpoints (a key holder's forgery)."""
    first_prev = bytes.fromhex(p.rows[0]["prev_hash"])
    rows, hashes = chain([r["envelope"] for r in p.rows], first_prev)
    p.rows = rows
    p.hashes = {r["envelope"]["seq"]: h.hex() for r, h in zip(rows, hashes, strict=True)}
    for cp in p.cps:
        cp["body"]["head_hash"] = p.hashes.get(cp["body"]["seq_through"], cp["body"]["head_hash"])
    resign(p)


def line_replace(data: bytes, old: str, new: str, line: int | None = None) -> bytes:
    """Replace ``old`` once: anywhere, or only on the 1-based ``line``."""
    lines = data.decode().split("\n")
    targets = range(len(lines)) if line is None else [line - 1]
    hits = [i for i in targets if old in lines[i]]
    if len(hits) != 1 or lines[hits[0]].count(old) != 1:
        raise AssertionError(f"expected one {old!r}")
    lines[hits[0]] = lines[hits[0]].replace(old, new)
    return "\n".join(lines).encode()


CASES: list[dict[str, Any]] = []


def case(cid: str, description: str, bundle: dict[str, bytes] | bytes,
         trusted: str | None = None) -> None:
    CASES.append({"id": cid, "description": description, "trusted_key": trusted, "bundle": bundle})


def build_cases() -> None:
    CASES.clear()
    a, b = pub(KEY_A), pub(KEY_B)

    # ---- valid evidence and trust ------------------------------------------------------------
    full = files(standard())
    case("valid-full-trusted", "8 events, checkpoints at 4 and 8, genuine key supplied", full, a)
    case("valid-full-untrusted", "same bundle, no independent key", full)
    case("valid-full-zip-deflated", "same bundle as an exporter-style deflated ZIP",
         zipped(full, zipfile.ZIP_DEFLATED), a)
    case("valid-unsigned-tail", "checkpoints at 3 and 6, events 7 and 8 chained but unsigned",
         files(standard(cps=(3, 6))), a)
    case("valid-trusted-key-uppercase", "trusted key given in upper case", full, a.upper())
    case("no-checkpoints-trusted", "3 events and no checkpoint; a key alone proves nothing",
         files(standard(n=3, cps=())), a)
    case("trusted-key-mismatch", "genuine bundle, verifier given a different key", full, b)
    p = standard(key=KEY_B)
    case("resigned-by-other-key", "chain re-signed with another key that the bundle declares",
         files(p), a)
    p = standard()
    p.keys = {"k1": {"public_key": b}}
    case("declared-key-swapped", "keys.json names a key that did not sign", files(p))
    p = standard()
    sig = p.cps[0]["signature"]
    p.cps[0]["signature"] = sig[:-1] + ("0" if sig[-1] != "0" else "1")
    case("signature-altered", "one hex digit of the first signature changed", files(p))
    p = standard()
    p.cps[0]["signature"] = "zz" * 64
    case("signature-not-hex", "signature is not hex", files(p))

    # ---- integrity ---------------------------------------------------------------------------
    p = standard()
    p.rows[4]["envelope"]["payload"]["n"] = 999
    case("tamper-payload", "payload of event 5 changed, hashes left alone", files(p), a)
    p = standard()
    p.rows[4]["envelope"]["payload"]["n"] = 999
    p.rows[4]["event_hash"] = sha(bytes.fromhex(p.rows[4]["prev_hash"])
                                  + canon(p.rows[4]["envelope"]))
    case("tamper-payload-rehashed", "event 5 changed and its own hash recomputed", files(p), a)
    p = standard()
    p.rows[4]["envelope"]["payload"]["n"] = 999
    case("tamper-manifest-updated", "event 5 changed and the manifest hashes updated", files(p), a)
    p = standard()
    del p.rows[3]
    case("deleted-event", "event 4 removed", files(p), a)
    p = standard()
    forged = copy.deepcopy(p.rows[3])
    forged["envelope"]["payload"]["n"] = -1
    p.rows.insert(4, forged)
    case("inserted-forged-event", "forged copy of event 4 inserted after it", files(p), a)
    p = standard()
    p.rows[2], p.rows[3] = p.rows[3], p.rows[2]
    case("reordered-events", "events 3 and 4 swapped", files(p), a)
    p = standard()
    p.rows = p.rows[:6]
    case("truncated-before-checkpoint", "events 7 and 8 removed; the checkpoint at 8 remains",
         files(p), a)
    p = standard(cps=(3, 6))
    p.rows = p.rows[:6]
    case("truncated-after-checkpoint", "tail removed after the last checkpoint (documented limit)",
         files(p), a)
    p = standard(prev=hashlib.sha256(b"not the genesis").digest())
    case("first-event-not-genesis", "consistent chain that does not start at genesis", files(p), a)
    whole = standard(n=8, cps=(4, 8))
    p = Parts(whole.rows[2:], whole.cps, whole.keys, whole.hashes)
    case("range-export-from-seq-3", "contiguous export of events 3 to 8", files(p), a)
    p = standard()
    p.rows = [p.rows[1], p.rows[2], copy.deepcopy(p.rows[2])]
    p.contiguous = False
    case("duplicate-sequence", "non-contiguous export with event 3 twice", files(p), a)
    p = standard()
    p.rows = p.rows[1:3]
    p.contiguous = False
    case("non-contiguous-export", "task-style export of events 2 and 3", files(p), a)
    p = standard()
    p.rows = p.rows[3:4]
    p.contiguous = False
    case("non-contiguous-with-matching-checkpoint",
         "non-contiguous export of event 4, the checkpoint at 4 matches", files(p), a)

    # ---- manifest and records ----------------------------------------------------------------
    good = files(standard())
    case("manifest-hash-mismatch", "events.jsonl gained a newline after hashing",
         {**good, "events.jsonl": good["events.jsonl"] + b"\n"}, a)
    case("manifest-missing-keys-hash", "manifest lists no hash for keys.json",
         files(standard(), manifest=lambda m: {**m, "files": {k: v for k, v in m["files"].items()
                                                                if k != "keys.json"}}), a)
    case("manifest-hash-uppercase", "manifest hashes written in upper case",
         files(standard(), manifest=lambda m: {**m, "files": {k: v.upper() for k, v in
                                                                m["files"].items()}}), a)
    case("manifest-files-not-object", "manifest.files is a list",
         files(standard(), manifest=lambda m: {**m, "files": []}), a)
    case("manifest-with-bom", "manifest.json starts with a UTF-8 byte order mark",
         {**good, "manifest.json": b"\xef\xbb\xbf" + good["manifest.json"]}, a)
    case("missing-events-file", "events.jsonl absent",
         {k: v for k, v in good.items() if k != "events.jsonl"})
    case("missing-manifest", "manifest.json absent",
         {k: v for k, v in good.items() if k != "manifest.json"})
    case("manifest-not-object", "manifest.json is a list", {**good, "manifest.json": b"[]"})
    case("manifest-ledger-id-missing", "manifest without ledger_id",
         files(standard(), manifest=lambda m: {k: v for k, v in m.items() if k != "ledger_id"}))
    case("contiguous-flag-truthy-string", "manifest.contiguous is the string 'yes'",
         files(standard(), manifest=lambda m: {**m, "contiguous": "yes"}), a)
    case("contiguous-flag-empty-list", "manifest.contiguous is an empty list (false in Python)",
         files(standard(), manifest=lambda m: {**m, "contiguous": []}), a)
    p = standard()
    ev = jsonl(p.rows).decode().split("\n")
    ev[2] = '{"envelope": '
    case("events-invalid-json", "line 3 of events.jsonl is not JSON",
         files(p, events="\n".join(ev).encode()), a)
    ev = jsonl(p.rows).decode().split("\n")
    ev[1] = "[1, 2]"
    case("events-line-not-object", "line 2 of events.jsonl is an array",
         files(p, events="\n".join(ev).encode()), a)
    case("events-invalid-utf8", "events.jsonl holds a byte that is not UTF-8",
         files(p, events=jsonl(p.rows).replace(b"vector-generator", b"vector-\xffgenerator", 1)), a)
    case("events-with-bom", "events.jsonl starts with a UTF-8 byte order mark",
         files(p, events=b"\xef\xbb\xbf" + jsonl(p.rows)), a)
    case("events-crlf-and-blank-lines", "CRLF line endings and a blank line",
         files(p, events=jsonl(p.rows).replace(b"\n", b"\r\n").replace(b"\r\n", b"\r\n\r\n", 1)), a)
    p = standard()
    del p.rows[4]["event_hash"]
    case("event-row-missing-hash", "event 5 has no event_hash", files(p), a)
    p = standard()
    p.rows[4]["prev_hash"] = p.rows[4]["prev_hash"][:62]
    case("event-prev-hash-short", "event 5 prev_hash is 62 hex digits", files(p), a)
    p = standard()
    del p.cps[0]["signature"]
    case("checkpoint-missing-signature", "first checkpoint has no signature", files(p), a)
    p = standard()
    p.cps[0]["body"]["key_id"] = "k9"
    resign(p)
    case("checkpoint-unknown-key-id", "checkpoint names a key that keys.json lacks", files(p), a)
    p = standard()
    p.cps[0]["body"]["ledger_id"] = "00000000-0000-0000-0000-0000000000b2"
    resign(p)
    case("checkpoint-ledger-mismatch", "signed checkpoint of another ledger", files(p), a)
    p = standard()
    p.cps[0]["body"]["head_hash"] = p.hashes[3]
    resign(p)
    case("checkpoint-head-mismatch", "signed head is not the hash at seq_through", files(p), a)

    # ---- numbers -----------------------------------------------------------------------------
    def numeric(cid: str, description: str, value: Any) -> None:
        case(cid, description, files(standard(payloads={4: {"n": value}})), a)

    numeric("float-fraction", "payload value 1.5", 1.5)
    numeric("float-integer-valued", "payload value written 1.0", 1.0)
    numeric("float-nan-token", "payload value NaN (accepted by Python's json)", float("nan"))
    p = standard(payloads={4: {"n": 100.0}})
    case("float-exponent", "payload value written 1e2",
         files(p, events=line_replace(jsonl(p.rows), '"n":100.0', '"n":1e2')), a)
    numeric("int-2-pow-53", "payload 2^53, exact in canonical JSON", 2**53)
    numeric("int-2-pow-53-plus-1", "payload 2^53+1, not representable", 2**53 + 1)
    numeric("int-2-pow-53-plus-2", "payload 2^53+2, representable", 2**53 + 2)
    numeric("int-minus-2-pow-53-minus-1", "payload -(2^53+1), not representable", -(2**53 + 1))
    numeric("int-2-pow-63", "payload 2^63, not representable (canonical text differs)", 2**63)
    numeric("int-10-pow-21", "payload 10^21, canonical text 1e+21", 10**21)
    numeric("int-10-pow-30", "payload 10^30, not representable", 10**30)
    limit = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(0)
    try:
        numeric("int-4301-digits", "payload integer with 4301 digits", 10**4300)
    finally:
        sys.set_int_max_str_digits(limit)
    p = standard(payloads={4: {"n": 0}})
    case("int-negative-zero", "payload integer written -0",
         files(p, events=line_replace(jsonl(p.rows), '"payload":{"n":0}', '"payload":{"n":-0}')), a)
    p = standard()
    p.cps[0]["body"]["seq_through"] = 2**53 + 1
    resign(p)
    case("checkpoint-seq-through-not-representable", "checkpoint seq_through 2^53+1", files(p), a)
    p = standard()
    p.cps[0] = checkpoint(4, p.hashes[4], extra={"x": 333333333.33333325, "y": 1e21,
                                                 "z": 0.000001, "w": -0.0})
    case("checkpoint-body-floats", "signed checkpoint body with float fields", files(p), a)

    # ---- strings and canonical form ----------------------------------------------------------
    payload = {"\u20ac": "Euro", "\r": "CR", "\ufb33": "Dalet", "1": "One", "\U0001f600": "Grin",
               "\u0080": "Control", "\u00f6": "Latin", "text": "caf\u00e9 \u65e5\u672c \U0001f600",
               "escapes": "\u000f\n\"\\/\u007f\t\b\f", "empty": {}, "list": [True, False, None, -2]}
    case("unicode-and-key-order", "RFC 8785 key order and string escapes",
         files(standard(payloads={4: payload})), a)
    case("unicode-line-separator", "raw U+2028 inside a string, as the exporter writes it",
         files(standard(payloads={4: {"s": "a\u2028b\u2029c\u0085d"}})), a)
    p = standard(payloads={4: {"s": "\ud800"}})
    case("lone-surrogate", "string with an escaped lone surrogate",
         files(p, events=jsonl(p.rows, ensure_ascii=True)), a)
    p = standard()
    case("duplicate-json-keys", "an envelope repeats a key; the last value counts",
         files(p, events=line_replace(jsonl(p.rows), '"type":"test.synthetic"',
                                      '"type":"ignored","type":"test.synthetic"', line=4)), a)
    p = Parts(*chain([envelope(True, {"n": 1})] + [envelope(s) for s in range(2, 9)])[:1],
              cps=[], keys={"k1": {"public_key": a}}, hashes={})
    p.hashes = {i + 1: r["event_hash"] for i, r in enumerate(p.rows)}
    p.cps = [checkpoint(4, p.hashes[4]), checkpoint(8, p.hashes[8])]
    case("bool-as-seq", "first envelope has seq true instead of 1", files(p), a)
    deep = "[" * 50 + "]" * 50
    p = standard(payloads={4: {"deep": "PLACEHOLDER"}})
    p.rows[3]["envelope"]["payload"]["deep"] = json.loads(deep)
    rehash(p)
    case("nesting-50", "payload nested 50 levels", files(p), a)
    p = standard(payloads={4: {"deep": "PLACEHOLDER"}})
    case("nesting-5000", "payload nested 5000 levels",
         files(p, events=line_replace(jsonl(p.rows), '"PLACEHOLDER"', "[" * 5000 + "]" * 5000)), a)

    p = standard(payloads={4: {"deep": "PLACEHOLDER"}})
    p.rows[3]["envelope"]["payload"]["deep"] = json.loads("[" * 125 + "]" * 125)
    rehash(p)
    case("nesting-128-levels", "row, envelope, payload and 125 lists: 128 levels", files(p), a)
    p = standard(payloads={4: {"deep": "PLACEHOLDER"}})
    case("nesting-129-levels", "one level more than the bound",
         files(p, events=line_replace(jsonl(p.rows), '"PLACEHOLDER"', "[" * 126 + "]" * 126)), a)

    # ---- structure that is not what the format requires -------------------------------------
    case("ledger-id-lone-surrogate", "manifest.ledger_id starts with an escaped lone surrogate",
         files(standard(), manifest=lambda m: {**m, "ledger_id": "\ud800" + LEDGER}), a)
    p = standard()
    p.cps[0]["body"]["seq_through"] = True
    resign(p)
    case("checkpoint-seq-through-bool", "signed checkpoint with seq_through true", files(p), a)
    p = standard()
    p.keys = {"k1": "not an object"}
    case("keys-entry-not-object", "keys.json maps k1 to a string", files(p), a)
    p = standard()
    p.rows[0]["envelope"] = [1, 2]
    case("first-envelope-not-object", "the first envelope is a list", files(p), a)

    # ---- archives ----------------------------------------------------------------------------
    case("zip-stored", "valid bundle as a stored ZIP", zipped(full), a)
    case("zip-extra-entry", "valid ZIP with an extra README entry",
         zipped(full, extra=(("README.txt", b"synthetic test data\n"),)), a)
    case("zip-nested-path", "ZIP with events.jsonl inside a folder",
         zipped({k: v for k, v in full.items() if k != "events.jsonl"},
                extra=(("dir/events.jsonl", full["events.jsonl"]),)), a)
    case("zip-directory-entry", "ZIP with a directory entry",
         zipped(full, extra=(("sub/", b""),)), a)
    tampered = files(standard())
    tampered["events.jsonl"] = tampered["events.jsonl"].replace(b'"n":5', b'"n":6', 1)
    case("zip-duplicate-entry", "two events.jsonl entries; the manifest matches the second",
         zipped({k: v for k, v in full.items() if k != "events.jsonl"},
                extra=(("events.jsonl", tampered["events.jsonl"]),
                       ("events.jsonl", full["events.jsonl"]))), a)
    z = bytearray(zipped(full))
    at = bytes(z).find(b'"n":5')
    z[at + 4] = ord("7")
    case("zip-bad-crc", "a stored entry changed after its CRC-32 was written", bytes(z), a)
    case("zip-not-an-archive", "bytes that are not a ZIP", b"synthetic test data, not a zip\n", a)
    case("zip-bzip2", "valid bundle compressed with bzip2 (method 12)",
         zipped(full, zipfile.ZIP_BZIP2), a)


def encode_bundle(bundle: dict[str, bytes] | bytes) -> dict[str, Any]:
    if isinstance(bundle, bytes):
        return {"kind": "zip", "base64": base64.b64encode(bundle).decode()}
    out: dict[str, Any] = {}
    for name, data in sorted(bundle.items()):
        try:
            out[name] = {"text": data.decode("utf-8")}
        except UnicodeDecodeError:
            out[name] = {"base64": base64.b64encode(data).decode()}
    return {"kind": "files", "files": out}


def document() -> dict[str, Any]:
    build_cases()
    return {
        "description": ("SYNTHETIC TEST INPUTS for the Python and TypeScript evidence verifiers. "
                        "Each case is a bundle and an optional trusted key. No expected results are "
                        "stored here: the tests assert them. Regenerate with generate.py."),
        "format": 1,
        "ledger_id": LEDGER,
        "public_keys": {"A": pub(KEY_A), "B": pub(KEY_B)},
        "cases": [{**c, "bundle": encode_bundle(c["bundle"])} for c in CASES],
    }


def render(doc: dict[str, Any]) -> str:
    return json.dumps(doc, indent=1, ensure_ascii=True) + "\n"


def _zip_view(data: bytes) -> Any:
    """Entries of a ZIP for comparison that does not depend on the zlib build (stored bytes as is)."""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        if all(i.compress_type == zipfile.ZIP_STORED for i in zf.infolist()):
            return data
        return [(i.filename, i.compress_type, i.CRC, i.file_size, zf.read(i)) for i in zf.infolist()]


def differences(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    """Case ids whose regenerated bundle differs from the committed one."""
    if {k: v for k, v in expected.items() if k != "cases"} != \
            {k: v for k, v in actual.items() if k != "cases"}:
        return ["<header>"]
    if [c["id"] for c in expected["cases"]] != [c["id"] for c in actual["cases"]]:
        return ["<case list>"]
    bad = []
    for e, a in zip(expected["cases"], actual["cases"], strict=True):
        same = e == a
        if not same and e["bundle"]["kind"] == a["bundle"]["kind"] == "zip":
            same = ({k: v for k, v in e.items() if k != "bundle"} ==
                    {k: v for k, v in a.items() if k != "bundle"} and
                    _zip_view(base64.b64decode(e["bundle"]["base64"])) ==
                    _zip_view(base64.b64decode(a["bundle"]["base64"])))
        if not same:
            bad.append(e["id"])
    return bad


def main(argv: list[str]) -> int:
    doc = document()
    if "--check" in argv:
        committed = json.loads(OUT.read_text(encoding="utf-8"))
        bad = differences(committed, json.loads(render(doc)))
        for cid in bad:
            print(f"differs: {cid}")
        return 1 if bad else 0
    OUT.write_text(render(doc), encoding="utf-8", newline="\n")
    print(f"wrote {len(doc['cases'])} cases to {OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
