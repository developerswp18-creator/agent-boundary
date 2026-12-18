"""Canonical JSON (RFC 8785 JCS) for evidence hashing and signing.

Floats are rejected on purpose: JCS number formatting is the classic
cross-implementation hazard, so evidence envelopes use integers and strings only.
"""

from __future__ import annotations

from typing import Any

import jcs


class CanonicalizationError(ValueError):
    """Raised when a value cannot be canonicalized safely."""


def _check(value: Any, path: str = "$") -> None:
    if isinstance(value, bool) or value is None or isinstance(value, str | int):
        return
    if isinstance(value, float):
        raise CanonicalizationError(f"float not allowed at {path}")
    if isinstance(value, list | tuple):
        for i, v in enumerate(value):
            _check(v, f"{path}[{i}]")
        return
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise CanonicalizationError(f"non-string key at {path}")
            _check(v, f"{path}.{k}")
        return
    raise CanonicalizationError(f"unsupported type {type(value).__name__} at {path}")


def canonical_bytes(value: Any) -> bytes:
    """Return the RFC 8785 canonical UTF-8 bytes of ``value``."""
    _check(value)
    out = jcs.canonicalize(value)
    if not isinstance(out, bytes):  # pragma: no cover - library contract
        raise CanonicalizationError("canonicalizer returned non-bytes")
    return out
