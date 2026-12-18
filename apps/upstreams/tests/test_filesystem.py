from __future__ import annotations

import json

import pytest


async def test_read_and_list(fs):
    err, text = await fs.call("read_file", {"path": "/public/README.txt"})
    assert not err and "SYNTHETIC TEST DATA" in text
    err, text = await fs.call("list_directory", {"path": "/public"})
    names = [e["name"] for e in json.loads(text)["entries"]]
    assert not err and "README.txt" in names and "handbook.txt" in names


@pytest.mark.parametrize("path", [
    "/public/escape/passwd",  # symlink pointing at /etc
    "/public/escape",
    "/../etc/passwd",
    "/public/../../etc/passwd",
    "relative/path",
    "/public/missing.txt",
])
async def test_containment_and_errors(fs, path):
    err, text = await fs.call("read_file", {"path": path})
    assert err and "root:" not in text


async def test_write_is_contained_and_atomic(fs, fixtures_root):
    err, text = await fs.call("write_file", {"path": "/scratch/out.txt", "content": "hello"})
    assert not err and json.loads(text)["bytes_written"] == 5
    assert (fixtures_root / "scratch" / "out.txt").read_text() == "hello"
    assert not [p for p in (fixtures_root / "scratch").iterdir() if p.name.startswith(".ab-write-")]
    for bad in ("/public/escape/pwned.txt", "/../pwned.txt", "/nonexistent-dir/x.txt"):
        err, _ = await fs.call("write_file", {"path": bad, "content": "x"})
        assert err
    assert not (fixtures_root.parent / "pwned.txt").exists()


async def test_requests_are_logged(fs):
    await fs.call("read_file", {"path": "/public/README.txt"})
    assert len(fs.requests()) == 1
