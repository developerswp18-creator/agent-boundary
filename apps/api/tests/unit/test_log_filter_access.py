import logging

from agent_boundary.observability.redaction import RedactingFilter
from uvicorn.logging import AccessFormatter


def _record(path: str) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
        ("10.0.0.1:5000", "GET", path, "1.1", 200), None)


def test_access_log_records_still_format_after_redaction():
    rec = _record("/v1/upstreams")
    assert RedactingFilter().filter(rec)
    out = AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s',
                          use_colors=False).format(rec)
    assert out == '10.0.0.1:5000 - "GET /v1/upstreams HTTP/1.1" 200 OK'


def test_access_log_still_redacts_secret_shapes():
    rec = _record("/v1/x?password=hunter2hunter2")
    RedactingFilter().filter(rec)
    out = AccessFormatter('%(request_line)s', use_colors=False).format(rec)
    assert "hunter2hunter2" not in out
