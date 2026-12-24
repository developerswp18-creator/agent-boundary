"""OpenTelemetry tracing for the API and gateway (T-GW-12, Phase 005.2).

Design rules:

* Off by default (``AB_OTEL_EXPORTER=none``): a no-op tracer, no threads, no network.
* ``console`` writes spans to stderr; ``otlp`` sends OTLP/HTTP to ``AB_OTEL_ENDPOINT`` (for
  example a local Jaeger or OpenTelemetry Collector). No account or paid service is needed.
* Bounded: a batch processor with a fixed queue (spans are dropped when it is full), span limits
  on attributes and events, and an export timeout. Exporter failures are logged by the SDK and
  never raise into request handling.
* Telemetry is never an input to an authorization decision. Spans only observe.
* Attributes are restricted to an allow-list of keys with short primitive values. Arguments,
  results, tokens, passwords, cookies and exception messages are never recorded; errors are
  classified by exception type name only.

This module keeps its own ``TracerProvider`` instead of setting the process-global one, so tests
can install an in-memory exporter and other libraries' instrumentation is unaffected. Context
propagation uses OpenTelemetry's context (contextvars), so nesting works across ``await``.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanLimits, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
from opentelemetry.trace import Span, Status, StatusCode

log = logging.getLogger(__name__)

ALLOWED_KEYS = frozenset({
    "ab.task_id", "ab.call_id", "ab.tool", "ab.upstream", "ab.outcome", "ab.code", "ab.phase",
    "ab.events", "ab.event_type", "ab.decision", "ab.approval", "ab.route", "ab.method",
    "ab.role_check", "ab.budget_used", "ab.budget", "ab.mcp_method", "ab.status_code",
    "http.request.method", "http.route", "http.response.status_code", "error.type",
    "ab.seq_through", "ab.rule_count",
    "ab.run_id", "ab.model", "ab.provider", "ab.attempt", "ab.tokens_prompt",
    "ab.tokens_completion", "ab.finish_reason",
})
MAX_VALUE_LEN = 128

_provider: TracerProvider | None = None
_tracer: trace.Tracer = trace.NoOpTracer()


def _clean(attrs: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in attrs.items():
        if k not in ALLOWED_KEYS or v is None:
            continue
        if isinstance(v, bool | int | float):
            out[k] = v
        else:
            out[k] = str(v)[:MAX_VALUE_LEN]
    return out


def configure(exporter_name: str = "none", *, endpoint: str | None = None,
              sample_ratio: float = 1.0, service_name: str = "agent-boundary-api",
              max_queue: int = 2048, export_timeout_s: float = 5.0,
              exporter: SpanExporter | None = None, synchronous: bool = False) -> bool:
    """Install the tracer. Returns True when tracing is active. Never raises."""
    global _provider, _tracer
    try:
        shutdown()
        if exporter is None:
            if exporter_name == "none":
                return False
            if exporter_name == "console":
                exporter = ConsoleSpanExporter()
            elif exporter_name == "otlp":
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                    OTLPSpanExporter,
                )

                exporter = OTLPSpanExporter(endpoint=endpoint, timeout=export_timeout_s)
            else:
                log.warning("unknown AB_OTEL_EXPORTER %r; tracing stays off", exporter_name)
                return False
        provider = TracerProvider(
            resource=Resource.create({"service.name": service_name}),
            sampler=ParentBased(TraceIdRatioBased(max(0.0, min(1.0, sample_ratio)))),
            span_limits=SpanLimits(max_span_attributes=32, max_events=8, max_links=0,
                                   max_span_attribute_length=MAX_VALUE_LEN))
        processor = (SimpleSpanProcessor(exporter) if synchronous else BatchSpanProcessor(
            exporter, max_queue_size=max_queue, max_export_batch_size=min(512, max_queue),
            schedule_delay_millis=2000, export_timeout_millis=int(export_timeout_s * 1000)))
        provider.add_span_processor(processor)
        _provider, _tracer = provider, provider.get_tracer("agent_boundary")
        return True
    except Exception:
        log.exception("tracing configuration failed; continuing without tracing")
        _provider, _tracer = None, trace.NoOpTracer()
        return False


def shutdown() -> None:
    global _provider, _tracer
    if _provider is not None:
        try:
            _provider.shutdown()
        except Exception:
            log.exception("tracing shutdown failed")
    _provider, _tracer = None, trace.NoOpTracer()


def enabled() -> bool:
    return _provider is not None


@contextlib.contextmanager
def span(name: str, **attrs: Any) -> Iterator[Span]:
    """A child of the current span (or a new trace). Errors are recorded by type name only."""
    with _span(name, False, attrs) as s:
        yield s


@contextlib.contextmanager
def child_span(name: str, **attrs: Any) -> Iterator[Span]:
    """Like ``span``, but only inside an existing trace, so background loops do not start a new
    trace for every database transaction."""
    with _span(name, True, attrs) as s:
        yield s


@contextlib.contextmanager
def _span(name: str, child_only: bool, attrs: dict[str, Any]) -> Iterator[Span]:
    if child_only and not trace.get_current_span().get_span_context().is_valid:
        yield trace.INVALID_SPAN
        return
    with _tracer.start_as_current_span(name, attributes=_clean(attrs),
                                       record_exception=False,
                                       set_status_on_exception=False) as s:
        try:
            yield s
        except BaseException as exc:
            if not isinstance(exc, GeneratorExit):
                s.set_attribute("error.type", type(exc).__name__)
                s.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            raise


def set_attrs(s: Span, **attrs: Any) -> None:
    if s.is_recording():
        s.set_attributes(_clean(attrs))


def fail(s: Span, code: str) -> None:
    """Mark a span failed with a sanitized classification (an error code, never a message)."""
    if s.is_recording():
        s.set_attribute("ab.code", code[:MAX_VALUE_LEN])
        s.set_status(Status(StatusCode.ERROR, code[:MAX_VALUE_LEN]))


def current_trace_hex() -> str | None:
    """The current trace id as 32 hex characters, or None outside a sampled span."""
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


def inject_headers() -> dict[str, str]:
    """W3C ``traceparent`` for an outgoing request from inside a span (empty when off)."""
    if _provider is None:
        return {}
    from opentelemetry.propagate import inject

    carrier: dict[str, str] = {}
    inject(carrier)
    return carrier


@contextlib.contextmanager
def remote_parent(headers: dict[str, str]) -> Iterator[None]:
    """Continue a trace started by the caller (for example the agent runner calling /mcp).

    Trace context only links spans; it never influences authentication or authorization.
    """
    if _provider is None or "traceparent" not in headers:
        yield
        return
    from opentelemetry import context as otel_context
    from opentelemetry.propagate import extract

    token = otel_context.attach(extract({"traceparent": headers["traceparent"][:128]}))
    try:
        yield
    finally:
        otel_context.detach(token)

