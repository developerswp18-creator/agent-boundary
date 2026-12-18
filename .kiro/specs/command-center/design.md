# Real-Time Command Center (Module 08): Design

Shared: `events`, `tool_calls`, `decisions`, `alerts` in `core-slice/design.md`. Stack per ADR 0002: Next.js, React, Tailwind, shadcn/ui, TanStack Query, Zustand, React Flow, ELK.js, ECharts.

## 1. Event delivery

- **Source of truth:** `events` table. The stream only reads committed rows.
- **Wake-up:** the appender issues `NOTIFY ab_events` after commit. The stream handler `LISTEN`s on one shared connection and wakes subscribers.
- **Read:** each subscriber keeps a cursor (`last_seq`), and on wake-up (or every 2 s as a safety poll) runs `SELECT ... WHERE seq > :cursor ORDER BY seq LIMIT 500`. Lost notifications therefore cannot lose events, only delay them by at most the poll interval.
- **Protocol:** Server-Sent Events at `GET /v1/events/stream?after=<seq>`. Each message has `id: <seq>`, and browsers resend `Last-Event-ID` on reconnect, which the server uses as the cursor. Keep-alive comment every 15 s. A subscriber with an outbound buffer over a limit is disconnected (the client reconnects with its cursor).
- **Auth and filtering:** operator session cookie. Role filter applied server-side in the query (`auditor` and others see all non-secret fields; payloads are already free of secrets). Origin check on the endpoint.
- **Delivery semantics:** at-least-once with strictly increasing `seq`. The client de-duplicates by `seq`, so display is exactly-once (CC-01).

WebSocket is deliberately not used in the slice (ADR 0005).

## 2. Read APIs

| Endpoint | Content |
|----------|---------|
| `GET /v1/events?after=&limit=&task_id=&type=` | Paged event history |
| `GET /v1/tasks/{id}/calls` | Calls with state, outcome, duration |
| `GET /v1/calls/{id}` | Call detail with decisions (pre and post) |
| `GET /v1/metrics/summary?window=15m` | Counts by outcome, p50/p95/p99 durations computed with SQL `percentile_cont` over persisted `duration_ms`, active tasks, pending approvals |
| `GET /v1/topology` | Nodes and edges from registries and aggregated call records |
| `GET /v1/health/ready` | Check list: database, ledger writable, signer, each upstream state. Each check has name, status, detail, last_checked_at |
| `GET /v1/alerts`, `POST /v1/alerts/{id}/ack` | Alerts |

Latency shown in the UI equals the API value (CC-06). The UI never computes percentiles from partial client data.

## 3. Alert rules (backend)

Evaluated by a background task over new events, persisted to `alerts` and emitted as `alert.raised` events:

| Rule | Condition (defaults, configurable) |
|------|-------------------------------------|
| `repeated_denials` | 5 or more denials for one task within 60 s |
| `schema_drift` | any `schema.drift_detected` |
| `chain_check_failed` | ledger self-check failure |
| `approval_backlog` | pending approval older than 5 min |
| `upstream_down` | upstream not ready for 30 s |
| `auth_failures` | 10 failed token auths from one source in 60 s |

The UI renders alerts from the API only (CC-09).

## 4. Frontend architecture

- Routes under `apps/web/src/app/(app)/...` guarded by session. Server components fetch initial data, client components subscribe to the stream.
- `useEventStream` hook: `EventSource` with cursor, backoff reconnect (1 s doubling to 30 s with jitter), status exposed as `connecting | live | disconnected`. Events go into a Zustand store keyed by `seq` with a bounded window (default 5,000), older pages fetched via the REST API.
- TanStack Query for REST. Types are generated from OpenAPI.
- States: every view has loading skeleton, empty, error with retry and cause, and a persistent connection indicator.
- Topology: ELK computes layout off the main thread (worker). Nodes are keyboard-focusable with a text alternative list view toggle for the same data.
- Charts: ECharts for latency and outcome counts, fed by `/metrics/summary`, with an accessible data table alternative.
- 3D: the operational app does not render the cinematic scene. Optional small procedural motifs (boundary surface shader in the header) are decorative, marked `aria-hidden`, disabled under reduced motion, and carry no data.

## 5. Accessibility

Semantic landmarks, a live region announcing counts of new events at throttled intervals (no per-event announcements), focus-managed drawers, visible focus, contrast checked against tokens, axe in Playwright, full keyboard path for timeline, filters and approvals.

## 6. Security

Session cookie `HttpOnly; Secure; SameSite=Lax`, CSRF token on mutating requests, CSP without `unsafe-inline` scripts (nonce), no rendering of untrusted strings as HTML (all payload fields are text-escaped; arguments displayed as formatted JSON text). Fixture contents come from untrusted upstream and are shown as text only.

## 7. Failure modes

Stream drop: indicator disconnected, backoff reconnect, resume by cursor. API 401: redirect to login. API 5xx: error state with retry. Slow consumer: disconnected by server and resumed. Backend overload: pagination limits, bounded windows.

## 8. Observability

`ab_stream_clients`, `ab_stream_lag_seconds` (now minus occurred_at of last delivered), `ab_stream_disconnects_total{reason}`. Frontend reports no analytics.

## 9. Test plan

CC-01: integration test with forced disconnects and concurrent appends, assert no gaps or duplicates. CC-02: Playwright run V-01 and compare the UI's event list to `/v1/events`. CC-03, CC-04: Playwright with empty database and API stop. CC-05: role matrix tests. CC-06: compare UI text to API JSON. CC-07: stop a upstream, assert panel changes. CC-08: axe and keyboard script. CC-09: integration tests per rule. CC-10: Playwright on a denied call. NF-02: measure append-to-render latency percentiles with a timestamped probe event.
