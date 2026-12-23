"""Prometheus metrics. Values are real counters and histograms updated by the code paths."""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

REGISTRY = CollectorRegistry()

MCP_REQUESTS = Counter("ab_gateway_requests_total", "MCP requests by method and outcome",
                       ["method", "outcome"], registry=REGISTRY)
TOOL_CALLS = Counter("ab_toolcalls_total", "Tool calls by final outcome", ["outcome"],
                     registry=REGISTRY)
AUTH_FAILURES = Counter("ab_auth_failures_total", "Failed authentications", ["kind"],
                        registry=REGISTRY)
OVERHEAD = Histogram("ab_gateway_overhead_seconds", "Receive to dispatch", registry=REGISTRY,
                     buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5))
DECISION_SECONDS = Histogram("ab_policy_decision_seconds", "Policy evaluation time",
                             ["phase"], registry=REGISTRY,
                             buckets=(0.0001, 0.0005, 0.001, 0.005, 0.01, 0.05, 0.1))
STREAM_CLIENTS = Gauge("ab_stream_clients", "Connected event stream clients", registry=REGISTRY)
LEDGER_LENGTH = Gauge("ab_ledger_length", "Last ledger sequence number", registry=REGISTRY)
CHECKPOINT_AGE = Gauge("ab_checkpoint_age_seconds", "Seconds since last checkpoint",
                       registry=REGISTRY)
UPSTREAM_UP = Gauge("ab_upstream_up", "1 if upstream ready", ["upstream"], registry=REGISTRY)
UPSTREAM_CALL_SECONDS = Histogram("ab_upstream_call_seconds", "Upstream tool call duration",
                                  ["upstream"], registry=REGISTRY,
                                  buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5,
                                           15, 60))
UPSTREAM_STATE = Gauge("ab_upstream_state", "1 for the upstream's current connection state",
                       ["upstream", "state"], registry=REGISTRY)
TOOL_QUARANTINED = Gauge("ab_tool_quarantined", "1 if the tool is quarantined", ["tool"],
                         registry=REGISTRY)
ANALYST_REQUESTS = Counter("ab_analyst_requests_total",
                           "Security analyst investigations by outcome", ["result"],
                           registry=REGISTRY)
ANALYST_CITATIONS = Counter("ab_analyst_citations_total",
                            "Analyst evidence references by validation status", ["status"],
                            registry=REGISTRY)
