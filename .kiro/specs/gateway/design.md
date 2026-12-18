# Gateway (Module 01): Design

Depends on: `core-slice/design.md` (tables, pipeline, events, errors), authorization, guardrails, evidence-vault.

## 1. SDK facts and open items

Verified in CI (mcp 2.3.0 on Python 3.11 and 3.12, mcp 1.30.0 on 3.12):

- A stdio server built with the SDK and a stdio client session can list and call a tool. In v2 the high-level server class is `MCPServer` (v1: `FastMCP`), and the call result error flag is `is_error`.
- v2 low-level `Server` exposes `add_request_handler(method, params_type, handler)` and `streamable_http_app(streamable_http_path, json_response, stateless_http, event_store, max_request_body_size, session_idle_timeout, max_sessions, transport_security, auth, token_verifier, ...)`. Its constructor accepts an `on_list_tools` callback (seen in the signature).

Not yet verified (task T-GW-01 must verify before the design below is built on):

1. The exact hook for `tools/call` in v2 (a constructor callback or `add_request_handler("tools/call", ...)`).
2. Whether `token_verifier` can supply per-request context (the task) to handlers, or whether an ASGI middleware must authenticate and place it in a context variable.
3. Whether `stateless_http=True` is compatible with per-request task lookups and with returning JSON-RPC errors for denials.
4. Cancellation propagation from a dropped agent connection to the upstream client call.

If any of 1 to 3 fails, the fallback is mcp 1.x low-level server decorators, decided by a new ADR.

## 2. Components

```
api/mcp_endpoint.py     ASGI app from the SDK low-level server, wrapped by auth middleware
gateway/auth.py         token hash lookup, task state mapping (core-slice 3.1)
gateway/registry.py     upstream and tool registry, pin, quarantine
gateway/upstreams.py    UpstreamManager: stdio client sessions, health, reconnect
gateway/pipeline.py     handle_list_tools, handle_call (steps in core-slice 3)
gateway/limits.py       body, concurrency, timeout, result caps
services/               transactions, ledger appends
```

## 3. Transport and authentication

- Endpoint: `POST /mcp` Streamable HTTP, stateless mode preferred, so authority is re-established on every request and no session identifier carries trust. If the SDK requires sessions, the session is bound to the token hash and each request is still re-authenticated (GW-01).
- Middleware runs before the SDK: extracts `Authorization: Bearer`, rejects with 401 and a fixed body, never echoing the token. It checks `Origin` against an allow-list when present and enforces the body size limit while streaming (not after buffering).
- Token comparison: lookup by SHA-256 digest of the presented token. The database lookup uses the digest only.
- The authenticated context (task id, agent id, trace id) is attached to a context variable consumed by handlers.

## 4. Upstream management

- `UpstreamManager` holds one client session per registered upstream, created from the registration (`command`, `args`, environment variable *names*; values read from the process environment). The child process environment is built from an explicit allow-list, never inherited wholesale.
- Health: periodic `ping`. State: `connecting | ready | degraded | down`. Reconnect with exponential backoff and jitter, cap 30 s, bounded attempts per window. Calls to a non-`ready` upstream fail with `upstream_error` without queueing.
- Discovery: on connect, `tools/list` is compared with the registry. New tools appear as `unpinned` (invisible). Changed schema hash on a pinned tool sets `quarantined`, emits `schema.drift_detected` and an alert.
- Schema hash: `SHA-256(JCS(inputSchema))` plus a separate hash of the upstream-provided description for information only. The agent sees only the pinned description written by an admin.
- Tool naming: `<upstream>__<tool>`. Names are allow-listed to `[a-z0-9_]{1,64}`.

## 5. Call handling

`handle_call` follows `core-slice/design.md` section 3. Gateway-specific rules:

- Unknown method or unsupported MCP primitive: error `method_not_supported`, event recorded (no state change).
- The upstream call uses `asyncio.timeout`, and on timeout or client disconnect the gateway sends cancellation to the upstream request and marks the call `timed_out` or `cancelled`.
- Result handling: the upstream result is parsed as MCP `CallToolResult`. Only `text` content and structured content are accepted in the slice. Other content types (image, audio, embedded resource) are withheld with `result_withheld`. Total size is capped.
- Results are returned to the agent as data. No result field is interpreted by the gateway as instructions (GW-09). The gateway never executes anything based on result content.
- Errors from the upstream are mapped to `upstream_error` with a fixed message. The upstream's error text is kept in the call record (bounded, redacted) but not sent to the agent.

## 6. Security analysis

| Threat | Control |
|--------|---------|
| Stolen or guessed token | 256-bit random, hashed at rest, short TTL, instant revocation, per-request auth |
| Tool description injection from upstream | Descriptions served are admin-pinned copies |
| Tool schema change after approval ("rug pull") | Hash pin, quarantine, alert |
| Confused deputy (agent asks gateway to use broader upstream authority) | Upstream credentials are least-privilege by DB role and filesystem root; policy and grant checks precede use |
| Path traversal, SQL injection | Guardrails (guardrails spec) plus upstream-side validation (defense in depth) |
| Oversized or slow requests | Streaming body limit, timeouts, concurrency limits |
| Enumeration of tools | Same error for unknown and unpermitted (GW-03). Timing differences not claimed to be eliminated |
| Response injection into agent context | Not preventable by the gateway: the agent's model may still follow injected text. The gateway guarantees only that such text cannot change authorization state |
| Bypass via direct upstream access | Network placement (E2E-06). Verified in compose only |

## 7. Failure modes

Covered in `core-slice/design.md` section 12. Gateway additions: upstream returns malformed JSON-RPC (call fails, upstream marked `degraded` after repeated errors), registry row missing for a connected tool (tool ignored), duplicate tool names across upstreams (prevented by namespaced names and unique constraint).

## 8. Observability

Metrics: `ab_gateway_requests_total{method,outcome}`, `ab_gateway_overhead_seconds` (receive to dispatch), `ab_upstream_call_seconds{upstream}`, `ab_upstream_state{upstream,state}`, `ab_tool_quarantined{tool}`. Span names: `mcp.request`, `gateway.decide`, `ledger.append`, `upstream.call`. Events per core-slice section 5.

## 9. Test plan

| Criteria | Tests |
|----------|-------|
| GW-01 | Integration: SDK client with no, bad, expired, revoked token. Assert 401 and no rows created |
| GW-02, GW-03 | Integration: list tools under different grants and policies. Compare error bodies byte-for-byte |
| GW-04 | Unit and integration: schema violations |
| GW-05 | Integration: restart fixture upstream with changed schema |
| GW-06, GW-07 | Integration: fixture upstream with sleep tool and kill tool. Assert bounded time, state and absence of late delivery |
| GW-08 | Integration: oversized body, concurrency flood |
| GW-09 | Security: upstream returns instruction-like text. Assert authorization tables unchanged |
| GW-10 | Security: canary env value, grep all captured outputs. Structural import test on the agent-facing package |
| GW-11 | Integration: kill the api mid-call, restart, assert `unknown_outcome` and no second upstream request |
| GW-12 | Integration: discovery records hashes |
| E2E-06 | Compose network test from the agent container |
