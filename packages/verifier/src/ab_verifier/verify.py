"""Independent verification of Agent Boundary evidence bundles.

This module deliberately does not import the service code. It re-implements the
format from docs (ADR 0004 and the evidence-vault spec) so that a bug in the
service's chain code cannot hide behind a shared implementation.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jcs
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

GENESIS_PREFIX = b"agent-boundary/ledger/v1/"
# Every integer of at most this magnitude is an exact IEEE 754 double that canonical JSON writes
# digit for digit, so only larger integers need the canonicalizer's own check.
_EXACT_INT_LIMIT = 2**53
REQUIRED_FILES = ("events.jsonl", "checkpoints.jsonl", "keys.json")


class BundleFormatError(Exception):
    """The bundle is malformed (exit code 2), as opposed to failing verification."""


@dataclass
class Failure:
    seq: int | None
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {"seq": self.seq, "reason": self.reason}


@dataclass
class Report:
    ok: bool = True
    events: int = 0
    checkpoints: int = 0
    first_failure: Failure | None = None
    chained_unsigned: int = 0
    contiguous: bool = False
    key_trust: str = "bundle_supplied"
    warnings: list[str] = field(default_factory=list)

    def fail(self, seq: int | None, reason: str) -> None:
        self.ok = False
        if self.first_failure is None:
            self.first_failure = Failure(seq, reason)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "events": self.events,
            "checkpoints": self.checkpoints,
            "first_failure": self.first_failure.as_dict() if self.first_failure else None,
            "chained_unsigned": self.chained_unsigned,
            "contiguous": self.contiguous,
            "key_trust": self.key_trust,
            "warnings": self.warnings,
        }


def _has_float(v: Any) -> bool:
    if isinstance(v, float):
        return True
    if isinstance(v, list):
        return any(_has_float(x) for x in v)
    if isinstance(v, dict):
        return any(_has_float(x) for x in v.values())
    return False


def _non_canonical_int(v: Any) -> bool:
    """True if ``v`` contains an integer that RFC 8785 cannot represent exactly.

    JSON numbers are IEEE 754 doubles (RFC 8785 section 3.1). ``jcs`` refuses an integer that is
    not exactly a double or whose canonical text would not read back as the same integer, instead
    of rounding it. Such a value parses, so it is a verification failure (exit 1), not malformed
    input. Only the single-number canonicalization is guarded, so other errors stay visible.
    """
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        if -_EXACT_INT_LIMIT <= v <= _EXACT_INT_LIMIT:
            return False
        try:
            jcs.canonicalize(v)
        except ValueError:
            return True
        return False
    if isinstance(v, list):
        return any(_non_canonical_int(x) for x in v)
    if isinstance(v, dict):
        return any(_non_canonical_int(x) for x in v.values())
    return False


def _read_files(path: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    try:
        if path.is_dir():
            for p in path.iterdir():
                if p.is_file():
                    files[p.name] = p.read_bytes()
        else:
            with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as zf:
                for info in zf.infolist():
                    if info.is_dir() or "/" in info.filename or info.file_size > 512 * 1024 * 1024:
                        raise BundleFormatError(f"unexpected entry {info.filename!r}")
                    files[info.filename] = zf.read(info)
    except (OSError, zipfile.BadZipFile) as exc:
        raise BundleFormatError(f"cannot read bundle: {exc}") from exc
    return files


def _jsonl(data: bytes, name: str) -> list[dict[str, Any]]:
    rows = []
    for i, line in enumerate(data.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError as exc:
            raise BundleFormatError(f"{name} line {i}: invalid JSON") from exc
        if not isinstance(obj, dict):
            raise BundleFormatError(f"{name} line {i}: not an object")
        rows.append(obj)
    return rows


def _hex32(value: Any) -> bytes | None:
    if not isinstance(value, str) or len(value) != 64:
        return None
    try:
        return bytes.fromhex(value)
    except ValueError:
        return None


def verify_bundle(
    path: Path,
    trusted_key_hex: str | None = None,
) -> Report:
    files = _read_files(path)
    for name in (*REQUIRED_FILES, "manifest.json"):
        if name not in files:
            raise BundleFormatError(f"missing {name}")
    try:
        manifest = json.loads(files["manifest.json"])
        keys = json.loads(files["keys.json"])
        events = _jsonl(files["events.jsonl"], "events.jsonl")
        checkpoints = _jsonl(files["checkpoints.jsonl"], "checkpoints.jsonl")
    except UnicodeDecodeError as exc:
        raise BundleFormatError("bundle is not valid UTF-8") from exc
    except ValueError as exc:
        raise BundleFormatError(f"invalid JSON: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(keys, dict):
        raise BundleFormatError("manifest and keys must be objects")

    rep = Report(events=len(events), checkpoints=len(checkpoints))

    # 1. manifest file hashes
    declared = manifest.get("files", {})
    for name in REQUIRED_FILES:
        want = declared.get(name)
        got = hashlib.sha256(files[name]).hexdigest()
        if want != got:
            rep.fail(None, f"manifest hash mismatch for {name}")

    ledger_id = manifest.get("ledger_id")
    if not isinstance(ledger_id, str):
        raise BundleFormatError("manifest.ledger_id missing")
    rep.contiguous = bool(manifest.get("contiguous", False))
    genesis = hashlib.sha256(GENESIS_PREFIX + ledger_id.encode()).digest()

    # 2. per-event hash recomputation and chain linkage
    by_seq: dict[int, bytes] = {}
    prev_row: tuple[int, bytes] | None = None
    for row in events:
        env = row.get("envelope")
        prev = _hex32(row.get("prev_hash"))
        claimed = _hex32(row.get("event_hash"))
        seq = env.get("seq") if isinstance(env, dict) else None
        if not isinstance(env, dict) or not isinstance(seq, int) or prev is None or claimed is None:
            rep.fail(seq if isinstance(seq, int) else None, "malformed event row")
            continue
        if _has_float(env):
            rep.fail(seq, "float in envelope")
            continue
        if _non_canonical_int(env):
            rep.fail(seq, "integer not representable in canonical JSON")
            continue
        recomputed = hashlib.sha256(prev + jcs.canonicalize(env)).digest()
        if recomputed != claimed:
            rep.fail(seq, "event hash mismatch")
        if rep.contiguous:
            if prev_row is None:
                if seq == 1 and prev != genesis:
                    rep.fail(seq, "first event does not link to genesis")
            else:
                if seq != prev_row[0] + 1:
                    rep.fail(seq, f"sequence gap after {prev_row[0]}")
                if prev != prev_row[1]:
                    rep.fail(seq, "prev_hash does not match previous event")
        if seq in by_seq:
            rep.fail(seq, "duplicate sequence number")
        by_seq[seq] = claimed
        prev_row = (seq, claimed)
    if rep.contiguous and events and prev_row is not None:
        first = events[0].get("envelope", {}).get("seq")
        if first != 1:
            rep.warnings.append(
                "range does not start at genesis; start anchored by prev_hash only unless a "
                "trusted checkpoint covers it"
            )
    if not rep.contiguous:
        rep.warnings.append(
            "non-contiguous export: per-event hashes verified, chain continuity not verifiable"
        )

    # 3. checkpoints
    trusted = None
    if trusted_key_hex is not None:
        trusted = trusted_key_hex.lower()
        rep.key_trust = "independent"
    max_through = 0
    for cp in checkpoints:
        body = cp.get("body")
        sig = cp.get("signature")
        if not isinstance(body, dict) or not isinstance(sig, str):
            rep.fail(None, "malformed checkpoint")
            continue
        through = body.get("seq_through")
        key_id = body.get("key_id")
        key_hex = (keys.get(key_id) or {}).get("public_key") if isinstance(key_id, str) else None
        if not isinstance(through, int) or not isinstance(key_hex, str):
            rep.fail(through if isinstance(through, int) else None, "checkpoint key unknown")
            continue
        if trusted is not None and key_hex.lower() != trusted:
            rep.fail(through, "checkpoint key differs from trusted key")
            continue
        try:
            pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(key_hex))
            digest = hashlib.sha256(jcs.canonicalize(body)).digest()
            pub.verify(bytes.fromhex(sig), digest)
        except (InvalidSignature, ValueError):
            rep.fail(through, "checkpoint signature invalid")
            continue
        if body.get("ledger_id") != ledger_id:
            rep.fail(through, "checkpoint ledger mismatch")
            continue
        head = _hex32(body.get("head_hash"))
        if through in by_seq:
            if by_seq[through] != head:
                rep.fail(through, "checkpoint head does not match event hash")
                continue
        elif rep.contiguous and by_seq and through > max(by_seq):
            rep.fail(through, "checkpoint covers events missing from bundle (truncated)")
            continue
        else:
            rep.warnings.append(f"checkpoint at seq {through} not matched to a bundled event")
        max_through = max(max_through, through)

    rep.chained_unsigned = sum(1 for s in by_seq if s > max_through)
    if rep.chained_unsigned:
        rep.warnings.append(
            f"{rep.chained_unsigned} events after the last checkpoint are chained but unsigned"
        )
    if trusted is None:
        rep.warnings.append(
            "public key was supplied by the bundle itself, not independently trusted"
        )
    return rep
