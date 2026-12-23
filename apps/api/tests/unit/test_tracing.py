"""observability.tracing: sanitized, bounded, failure-tolerant spans (T-GW-12)."""

from __future__ import annotations

import time

import pytest
from agent_boundary.observability import tracing
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode


@pytest.fixture()
def spans():
    exp = InMemorySpanExporter()
    assert tracing.configure(exporter=exp, synchronous=True)
    yield exp
    tracing.shutdown()


def test_disabled_by_default_is_a_no_op():
    tracing.shutdown()
    assert not tracing.enabled()
    with tracing.span("x") as s:
        assert not s.is_recording()
    assert tracing.current_trace_hex() is None


def test_nested_spans_share_a_trace_and_link_parents(spans):
    with tracing.span("parent"):
        outer = tracing.current_trace_hex()
        with tracing.span("child"):
            assert tracing.current_trace_hex() == outer
    by = {s.name: s for s in spans.get_finished_spans()}
    assert by["child"].parent.span_id == by["parent"].context.span_id
    assert format(by["parent"].context.trace_id, "032x") == outer


def test_only_allow_listed_short_attributes_are_recorded(spans):
    with tracing.span("s", **{"ab.tool": "filesystem__read_file", "ab.code": "x" * 500,
                              "password": "hunter2", "arguments": {"path": "/secret"},
                              "ab.task_id": None}):
        pass
    (s,) = spans.get_finished_spans()
    assert s.attributes["ab.tool"] == "filesystem__read_file"
    assert len(s.attributes["ab.code"]) == tracing.MAX_VALUE_LEN
    assert "password" not in s.attributes and "arguments" not in s.attributes
    assert "ab.task_id" not in s.attributes


def test_errors_are_classified_by_type_without_the_message(spans):
    with pytest.raises(ValueError), tracing.span("boom"):
        raise ValueError("token=abt_secret-material")
    (s,) = spans.get_finished_spans()
    assert s.status.status_code == StatusCode.ERROR
    assert s.attributes["error.type"] == "ValueError"
    assert "abt_secret" not in (s.status.description or "")
    assert not s.events  # no exception event with the message or a stack trace


def test_child_only_spans_never_start_a_trace(spans):
    with tracing.span("db.transaction", child_only=True) as s:
        assert not s.is_recording()
    assert spans.get_finished_spans() == ()


def test_unreachable_exporter_does_not_raise_or_block_requests():
    assert tracing.configure("otlp", endpoint="http://127.0.0.1:9/v1/traces",
                             export_timeout_s=0.5, max_queue=8)
    t0 = time.monotonic()
    for i in range(50):  # more spans than the queue holds: excess spans are dropped
        with tracing.span("work", **{"ab.events": i}):
            pass
    assert time.monotonic() - t0 < 2.0
    tracing.shutdown()  # flushes with the bounded timeout, logs the failure, does not raise


def test_unknown_exporter_leaves_tracing_off():
    assert tracing.configure("zipkin") is False and not tracing.enabled()
