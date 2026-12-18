"""No credentials, tokens, private keys or runtime data in version control."""

from __future__ import annotations

import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[4]
PATTERNS = {
    "task token": re.compile(r"abt_[A-Za-z0-9_-]{30,}"),
    "session token": re.compile(r"abs_[A-Za-z0-9_-]{30,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "github token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    "aws key": re.compile(r"AKIA[0-9A-Z]{16}"),
}
FORBIDDEN_NAMES = ("credentials.tsv", "signing.key", ".env")


def tracked() -> list[pathlib.Path]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True)
    return [ROOT / p for p in out.stdout.decode().split("\0") if p]


def test_no_secret_shaped_strings_in_tracked_files():
    hits = []
    for p in tracked():
        if not p.is_file() or p.stat().st_size > 2_000_000 or p.suffix in (".zip", ".png", ".lock"):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if p.name == "test_repo_hygiene.py":
            continue
        for label, rx in PATTERNS.items():
            if rx.search(text):
                hits.append(f"{p.relative_to(ROOT)}: {label}")
    assert hits == []


def test_runtime_data_and_secret_files_are_not_tracked():
    names = {p.name for p in tracked()}
    assert not names & set(FORBIDDEN_NAMES)
    ignored = (ROOT / ".gitignore").read_text()
    for entry in (".docker-data/", ".cache/", ".env", "*.key", "*.pem", "secrets/"):
        assert entry in ignored, entry
