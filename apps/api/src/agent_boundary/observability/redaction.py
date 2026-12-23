"""Redaction of credentials from log records and report text.

Applied to every log handler at startup. It is a safety net: code should not log secrets in the
first place, and tests assert that events and responses do not carry them.
"""

from __future__ import annotations

import logging
import re

REDACTED = "[REDACTED]"
PATTERNS = [
    re.compile(r"abt_[A-Za-z0-9_-]{20,}"),  # task tokens
    re.compile(r"abs_[A-Za-z0-9_-]{20,}"),  # operator session tokens
    re.compile(r"(?<![A-Za-z0-9])gsk_[A-Za-z0-9]{20,}"),  # GroqCloud API keys
    re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{20,}"),  # OpenAI-style API keys
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(r"(?i)((?:password|passwd|secret|token|api[_-]?key)\s*[=:]\s*)[^\s,;'\"]+"),
    re.compile(r"(postgres(?:ql)?(?:\+\w+)?://[^:/\s]+:)[^@\s]+(@)"),  # password in a URL
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
]


def redact(text: str) -> str:
    out = text
    for p in PATTERNS:
        if p.groups == 2:
            out = p.sub(rf"\1{REDACTED}\2", out)
        elif p.groups == 1:
            out = p.sub(rf"\1{REDACTED}", out)
        else:
            out = p.sub(REDACTED, out)
    return out


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "uvicorn.access" and isinstance(record.args, tuple) and record.args:
            # uvicorn's formatter unpacks five positional values; keep the shape, redact each.
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
            return True
        try:
            msg = record.getMessage()
        except Exception:
            msg = str(record.msg)
        record.msg = redact(msg)
        record.args = ()
        if record.exc_info and record.exc_info[1] is not None:
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
            record.exc_info = None
        return True


def install(root: logging.Logger | None = None) -> None:
    """Attach the filter to every handler of the root logger (idempotent)."""
    target = root or logging.getLogger()
    for handler in target.handlers:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(RedactingFilter())
