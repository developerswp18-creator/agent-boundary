"""Independent verification of Agent Boundary evidence bundles.

This module deliberately does not import the service code. It re-implements the
format from docs (ADR 0004 and the evidence-vault spec) so that a bug in the
service's chain code cannot hide behind a shared implementation.
"""

from __future__ import annotations

import hashlib
import io
import json
import lzma
import re
import zipfile
import zlib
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
# Nesting bound for every JSON document, checked before parsing so the outcome does not depend on
# the interpreter's recursion limits. Exported evidence is a few levels deep.
MAX_DEPTH = 128
# Record separators: where str.splitlines() splits, except U+0085, U+2028 and U+2029, which the
# exporter writes unescaped inside strings (ensure_ascii=False). The others cannot occur unescaped
# inside a JSON string, so splitting at them never cuts a record.
_LINE_BREAK = re.compile(r"\r\n|[\n\r\x0b\x0c\x1c\x1d\x1e]")
_STRUCTURAL = re.compile(r'[\[\]{}"\\]')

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


def _is_int(v: Any) -> bool:
    """A JSON integer: ``bool`` is a subclass of ``int`` in Python, but ``true`` is not one."""
    return isinstance(v, int) and not isinstance(v, bool)


def _too_deep(text: str) -> bool:
    """True if the JSON ``text`` nests arrays and objects deeper than ``MAX_DEPTH``."""
    if text.count("[") + text.count("{") <= MAX_DEPTH:
        return False
    depth, in_string, escaped_at = 0, False, -1
    for m in _STRUCTURAL.finditer(text):
        i, c = m.start(), m.group()
        if i == escaped_at:
            continue
        if in_string:
            if c == "\\":
                escaped_at = i + 1
            elif c == '"':
                in_string = False
        elif c == '"':
            in_string = True
        elif c in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                return True
        elif c in "]}":
            depth -= 1
    return False


def _load_document(data: bytes) -> Any:
    """``json.loads(data)`` with the same encoding detection, after the nesting check."""
    text = data.decode(json.detect_encoding(data), "surrogatepass")
    if _too_deep(text):
        raise ValueError(f"nesting deeper than {MAX_DEPTH} levels")
    return json.loads(text)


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
                    if info.filename in files:  # two copies make the archive ambiguous
                        raise BundleFormatError(f"duplicate entry {info.filename!r}")
                    files[info.filename] = zf.read(info)
    except (OSError, zipfile.BadZipFile) as exc:
        raise BundleFormatError(f"cannot read bundle: {exc}") from exc
    # zipfile also raises the following, while opening the archive (central directory) or while
    # reading an entry. Each one means the archive is malformed (exit 2), so none may escape.
    except UnicodeDecodeError as exc:  # an entry flagged as UTF-8 whose name is not UTF-8
        raise BundleFormatError("cannot read bundle: entry name is not valid UTF-8") from exc
    except RuntimeError as exc:  # includes NotImplementedError: encryption, method, zip version
        raise BundleFormatError(
            f"cannot read bundle: unsupported archive feature: {exc}") from exc
    except (zlib.error, EOFError, lzma.LZMAError, ValueError) as exc:  # damaged data
        raise BundleFormatError(f"cannot read bundle: corrupt archive data: {exc}") from exc
    return files


def _jsonl(data: bytes, name: str) -> list[dict[str, Any]]:
    rows = []
    for i, line in enumerate(_LINE_BREAK.split(data.decode("utf-8")), 1):
        if not line.strip():
            continue
        if _too_deep(line):
            raise BundleFormatError(f"{name} line {i}: nesting deeper than {MAX_DEPTH} levels")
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
        manifest = _load_document(files["manifest.json"])
        keys = _load_document(files["keys.json"])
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
    declared = manifest.get("files")
    if not isinstance(declared, dict):  # absent or not an object: no file hash is declared
        declared = {}
    for name in REQUIRED_FILES:
        want = declared.get(name)
        got = hashlib.sha256(files[name]).hexdigest()
        if want != got:
            rep.fail(None, f"manifest hash mismatch for {name}")

    ledger_id = manifest.get("ledger_id")
    if not isinstance(ledger_id, str):
        raise BundleFormatError("manifest.ledger_id missing")
    rep.contiguous = bool(manifest.get("contiguous", False))
    try:
        ledger_bytes = ledger_id.encode()
    except UnicodeEncodeError as exc:
        raise BundleFormatError("manifest.ledger_id is not valid Unicode") from exc
    genesis = hashlib.sha256(GENESIS_PREFIX + ledger_bytes).digest()

    # 2. per-event hash recomputation and chain linkage
    by_seq: dict[int, bytes] = {}
    prev_row: tuple[int, bytes] | None = None
    for row in events:
        env = row.get("envelope")
        prev = _hex32(row.get("prev_hash"))
        claimed = _hex32(row.get("event_hash"))
        seq = env.get("seq") if isinstance(env, dict) else None
        if (not isinstance(env, dict) or not isinstance(seq, int) or isinstance(seq, bool)
                or prev is None or claimed is None):
            rep.fail(seq if _is_int(seq) else None, "malformed event row")
            continue
        if _has_float(env):
            rep.fail(seq, "float in envelope")
            continue
        if _non_canonical_int(env):
            rep.fail(seq, "integer not representable in canonical JSON")
            continue
        try:
            canon = jcs.canonicalize(env)
        except UnicodeEncodeError:  # a lone surrogate has no UTF-8 form, so no canonical form
            rep.fail(seq, "string not representable in canonical JSON")
            continue
        recomputed = hashlib.sha256(prev + canon).digest()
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
        first_env = events[0].get("envelope")
        first = first_env.get("seq") if isinstance(first_env, dict) else None
        if not (_is_int(first) and first == 1):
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
    last_seq = max(by_seq) if by_seq else 0
    for cp in checkpoints:
        body = cp.get("body")
        sig = cp.get("signature")
        if not isinstance(body, dict) or not isinstance(sig, str):
            rep.fail(None, "malformed checkpoint")
            continue
        through = body.get("seq_through")
        key_id = body.get("key_id")
        entry = keys.get(key_id) if isinstance(key_id, str) else None
        key_hex = entry.get("public_key") if isinstance(entry, dict) else None
        if (not isinstance(through, int) or isinstance(through, bool)
                or not isinstance(key_hex, str)):
            rep.fail(through if _is_int(through) else None, "checkpoint key unknown")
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
        elif rep.contiguous and by_seq and through > last_seq:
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
