"""Test helpers: build bundles with independent code (no service imports).

These are test inputs. Verdicts come from the real verifier.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any

import jcs
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

LEDGER = "00000000-0000-0000-0000-00000000aaaa"


def pub_hex(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ).hex()


def canonical_or_exact(value: Any) -> bytes:
    """JCS bytes; for values jcs refuses, the exact-digit JSON a non-conforming producer would hash.

    Test input construction only. Whether such a bundle is valid is decided by the verifier.
    """
    try:
        return jcs.canonicalize(value)
    except ValueError:
        return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def build(n: int = 12, cp_at: tuple[int, ...] = (5, 10), key: Ed25519PrivateKey | None = None,
          payloads: dict[int, Any] | None = None):
    key = key or Ed25519PrivateKey.generate()
    prev = hashlib.sha256(b"agent-boundary/ledger/v1/" + LEDGER.encode()).digest()
    events, hashes = [], {}
    for seq in range(1, n + 1):
        env = {
            "id": f"e{seq}", "seq": seq, "type": "test.event",
            "occurred_at": "2026-01-01T00:00:00.000000Z",
            "task_id": None, "call_id": None, "trace_id": "0" * 32,
            "actor": {"kind": "system", "id": "test"},
            "payload": (payloads or {}).get(seq, {"n": seq}), "schema": 1,
        }
        h = hashlib.sha256(prev + canonical_or_exact(env)).digest()
        events.append({"envelope": env, "prev_hash": prev.hex(), "event_hash": h.hex()})
        hashes[seq] = h
        prev = h
    kid = "k1"
    cps = []
    for s in cp_at:
        body = {"v": 1, "ledger_id": LEDGER, "seq_through": s, "head_hash": hashes[s].hex(),
                "key_id": kid, "created_at": "2026-01-01T00:00:00.000000Z"}
        sig = key.sign(hashlib.sha256(jcs.canonicalize(body)).digest()).hex()
        cps.append({"body": body, "signature": sig})
    return {"events": events, "cps": cps, "keys": {kid: {"public_key": pub_hex(key)}}, "key": key}


def write(tmp: Path, parts: dict, contiguous: bool = True, name: str = "bundle",
          ensure_ascii: bool = True) -> Path:
    d = tmp / name
    d.mkdir(parents=True, exist_ok=True)
    ev = "".join(json.dumps(e, sort_keys=True, ensure_ascii=ensure_ascii) + "\n"
                 for e in parts["events"]).encode()
    cp = "".join(json.dumps(c, sort_keys=True) + "\n" for c in parts["cps"]).encode()
    ks = json.dumps(parts["keys"], sort_keys=True).encode()
    (d / "events.jsonl").write_bytes(ev)
    (d / "checkpoints.jsonl").write_bytes(cp)
    (d / "keys.json").write_bytes(ks)
    manifest = {"format": 1, "ledger_id": LEDGER, "contiguous": contiguous,
                "files": {"events.jsonl": hashlib.sha256(ev).hexdigest(),
                          "checkpoints.jsonl": hashlib.sha256(cp).hexdigest(),
                          "keys.json": hashlib.sha256(ks).hexdigest()}}
    (d / "manifest.json").write_text(json.dumps(manifest, sort_keys=True))
    return d


def zip_dir(d: Path) -> Path:
    z = d.with_suffix(".zip")
    with zipfile.ZipFile(z, "w") as zf:
        for p in sorted(d.iterdir()):
            zf.write(p, p.name)
    return z


