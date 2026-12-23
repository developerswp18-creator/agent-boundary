from __future__ import annotations

import logging

import pytest
from agent_boundary.observability import redaction

TOKEN = "abt_" + "Q" * 43
SESSION = "abs_" + "R" * 43
GROQ = "gsk_" + "G" * 52  # provider-key shapes (test values)
OPENAI = "sk-proj-" + "O" * 40
SAMPLES = [
    f"calling with Authorization: Bearer {TOKEN}",
    f"token={TOKEN}",
    f"cookie ab_session={SESSION}",
    "password=hunter2-hunter2",
    "dsn postgresql+asyncpg://ab_app:SuperSecretPw9@postgres:5432/ab failed",
    "AB_API_KEY: abcdef0123456789",
    f"provider rejected key {GROQ}",
    f"echoed {OPENAI} in an error body",
    "-----BEGIN " + "PRIVATE KEY-----\nMC4CAQAwBQYDK2VwBCIEIA==\n-----END " + "PRIVATE KEY-----",
]
SECRETS = [TOKEN, SESSION, "hunter2-hunter2", "SuperSecretPw9", "abcdef0123456789",
           "MC4CAQAwBQYDK2VwBCIEIA==", GROQ, OPENAI]


@pytest.mark.parametrize("sample", SAMPLES)
def test_secret_shapes_are_redacted(sample):
    out = redaction.redact(sample)
    assert not any(s in out for s in SECRETS), out
    assert redaction.REDACTED in out


def test_non_secret_text_is_unchanged():
    msg = "task 4a1f finished with 3 calls and policy version 12"
    assert redaction.redact(msg) == msg


def test_log_filter_redacts_message_arguments_and_exceptions():
    rec = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed for %s", (TOKEN,), None)
    try:
        raise RuntimeError(f"password=hunter2-hunter2 {SESSION}")
    except RuntimeError:
        import sys
        rec.exc_info = sys.exc_info()
    assert redaction.RedactingFilter().filter(rec)
    rendered = rec.getMessage() + (rec.exc_text or "")
    assert TOKEN not in rendered and "hunter2-hunter2" not in rendered and SESSION not in rendered


def test_install_is_idempotent_and_applies_to_handlers():
    logger = logging.getLogger("ab.test.redaction")
    h = logging.StreamHandler()
    logger.addHandler(h)
    redaction.install(logger)
    redaction.install(logger)
    assert sum(isinstance(f, redaction.RedactingFilter) for f in h.filters) == 1
    logger.removeHandler(h)
