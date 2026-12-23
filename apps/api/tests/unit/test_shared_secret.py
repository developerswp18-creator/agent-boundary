"""Shared CSRF secret file handling (Phase 005.2)."""

from __future__ import annotations

import os
import stat

import pytest
from agent_boundary.services import security


def test_written_file_is_private_and_never_overwritten(tmp_path):
    p = tmp_path / "session.secret"
    security.write_secret_file(p)
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    before = p.read_bytes()
    with pytest.raises(FileExistsError):
        security.write_secret_file(p)
    assert p.read_bytes() == before and len(before.strip()) == 64


def test_same_file_gives_the_same_key_and_tokens_validate_across_loads(tmp_path):
    p = tmp_path / "s"
    security.write_secret_file(p)
    k1, k2 = security.load_shared_secret(p), security.load_shared_secret(p)
    assert k1 == k2 and len(k1) == 32
    digest = b"\x01" * 32
    assert security.csrf_valid(k2, digest, security.csrf_token(k1, digest))
    assert k1 != p.read_bytes().strip()  # derived, not the raw file content


def test_a_rotated_file_invalidates_tokens(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    security.write_secret_file(a)
    security.write_secret_file(b)
    digest = b"\x02" * 32
    tok = security.csrf_token(security.load_shared_secret(a), digest)
    assert not security.csrf_valid(security.load_shared_secret(b), digest, tok)


@pytest.mark.parametrize("content,mode,match", [
    (b"short", 0o600, "fewer than"),
    (b"x" * 64, 0o644, "readable by group or others"),
])
def test_unsafe_secret_files_are_refused(tmp_path, content, mode, match):
    p = tmp_path / "s"
    p.write_bytes(content)
    os.chmod(p, mode)
    with pytest.raises(security.SecretFileError, match=match):
        security.load_shared_secret(p)


def test_missing_file_is_refused(tmp_path):
    with pytest.raises(security.SecretFileError, match="cannot read"):
        security.load_shared_secret(tmp_path / "nope")
