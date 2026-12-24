# Observability: metrics, traces and events

## Metrics

`GET /metrics` (Prometheus text) answers 404 unless the request carries `Authorization: Bearer <AB_METRICS_TOKEN>`. Values are per API process.

| Metric | Labels | Meaning |
|--------|--------|---------|
| `ab_gateway_requests_total` | `method`, `outcome` | MCP requests (`tools/list`, `tools/call`) |
| `ab_toolcalls_total` | `outcome` | Tool calls by final outcome code |
| `ab_gateway_overhead_seconds` | | Receive to dispatch |
| `ab_upstream_call_seconds` | `upstream` | Upstream tool call duration |
| `ab_upstream_state` | `upstream`, `state` | 1 for the current state (`connecting`, `ready`, `degraded`, `down`, `stopped`) |
| `ab_upstream_up` | `upstream` | 1 if ready |
| `ab_tool_quarantined` | `tool` | 1 if the tool is quarantined |
| `ab_policy_decision_seconds` | `phase` | Policy evaluation time (`pre`, `post`) |
| `ab_auth_failures_total` | `kind` | `operator_login`, `operator_login_throttled`, `operator_session`, `task_token` |
| `ab_stream_clients`, `ab_ledger_length`, `ab_checkpoint_age_seconds` | | Stream clients, ledger head, checkpoint age |

## Traces (OpenTelemetry)

Off by default. Configuration (environment of the API process):

| Variable | Default | Meaning |
|----------|---------|---------|
| `AB_OTEL_EXPORTER` | `none` | `none`, `console` (stderr) or `otlp` (OTLP over HTTP) |
| `AB_OTEL_ENDPOINT` | unset | OTLP traces URL, for example `http://127.0.0.1:4318/v1/traces` |
| `AB_OTEL_SAMPLE_RATIO` | `1.0` | Head sampling ratio for new traces |
| `AB_OTEL_SERVICE_NAME` | `agent-boundary-api` | `service.name` resource attribute |
| `AB_OTEL_MAX_QUEUE` | `2048` | Batch queue size; spans beyond it are dropped |
| `AB_OTEL_EXPORT_TIMEOUT_S` | `5` | Export timeout |

No account or paid service is needed. A local collector or Jaeger all-in-one that accepts OTLP/HTTP on port 4318 works; for example `docker run --rm -p 16686:16686 -p 4318:4318 jaegertracing/all-in-one` (not part of the compose file, image not pinned or tested by this repository), then set `AB_OTEL_EXPORTER=otlp` and `AB_OTEL_ENDPOINT=http://<host>:4318/v1/traces`.

Spans on the call path (parent to child):

```
mcp.request
  auth.task_token
  gateway.call                      ab.tool, ab.task_id, ab.outcome, ab.code
    gateway.admit                   ab.call_id   (task state, budget, registry, schema)
      guardrail.normalize_args      ab.tool
      gateway.decide                ab.decision, ab.approval
        policy.evaluate             ab.phase=pre
      approval.hold                 (when held)
    upstream.call                   ab.upstream, ab.tool
    gateway.post                    (post-execution guardrail)
      policy.evaluate               ab.phase=post
    gateway.finish                  (non-delivered endings)
    ledger.append, db.transaction   (wherever they happen inside the trace)
http.request                        http.route, http.response.status_code
  authz.operator                    ab.outcome or ab.code (unauthenticated, csrf_invalid, forbidden)
```

Rules: attributes come from an allow-list (`observability/tracing.py` `ALLOWED_KEYS`) and are cut to 128 characters; arguments, results, tokens, cookies and exception messages are never recorded; a failure is classified by an error code or exception type. `ledger.append` and `db.transaction` are created only inside an existing trace, so background loops do not start traces. Tracing never decides anything; an exporter failure is logged by the SDK and does not affect requests (`test_unreachable_exporter_does_not_raise_or_block_requests`).

Correlation: when tracing is on, the ledger events of a call use the trace id of its spans as `trace_id` (same 32-hex format as before), so an event can be looked up in the tracing backend. When tracing is off, `trace_id` is a random 32-hex value as before.

Only the API process is traced. Upstream MCP processes and the web app are not instrumented, and trace context is not propagated to upstreams.

## Events

Ledger events are written through `persistence/ledger.py` `append()`; the delivered-call sequence `toolcall.received`, `policy.decided`, `toolcall.executing`, `guardrail.post_decided`, `toolcall.completed` is asserted in `test_a_delivered_call_produces_one_correlated_trace`.
