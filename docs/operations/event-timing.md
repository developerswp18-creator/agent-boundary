# Event-to-render timing (T-CC-14, NF-02)

How the command center's "event visible within 1 s p95" target may be measured in this prototype, and what such a number does and does not mean. This page defines the method; it does not report a result. No measurement has been published yet.

## Approved approximation

Measured interval: from the event envelope's `occurred_at` to the moment the event's row is rendered in the browser.

| Point | Source | Clock |
|-------|--------|-------|
| Start | `envelope.occurred_at`, set by `persistence/ledger.py` `append()` from the API process clock (`datetime.now(UTC)`, microsecond precision, ISO 8601 with `Z`) while the event is being written, before the transaction commits | API host |
| End | The browser observes the row for that `seq` in the DOM (for example a `MutationObserver` or Playwright waiting on `[data-seq="<n>"]`), timestamped with `Date.now()` or `performance.timeOrigin + performance.now()` | Browser host |

`occurred_at` is part of the signed and hashed envelope. It is read, never changed, and no field is added for timing.

## What the interval contains

1. Remaining work in the appending transaction after `occurred_at` is taken (hash, insert, `ledger_state` update, `pg_notify`), then the commit.
2. `LISTEN/NOTIFY` delivery to the API's `EventHub`, or the stream reader's 2 s poll if a notification is missed.
3. The stream query (`seq > cursor`, `LIMIT 500`) and the SSE frame (`id`, `event: ab`, `data`).
4. The Next.js same-origin proxy (`/v1/*` rewrite, compression off so frames are not buffered).
5. `EventSource` delivery, `useEventStream` merge, React render and commit to the DOM.

## Assumptions and uncertainty

- **Same host, same clock.** Start and end come from different processes. The number is meaningful only when the API and the browser run on one machine (the CI runner or one workstation with the Compose stack), so both read the same system clock. Across hosts, clock offset adds directly to the result; do not publish cross-host numbers.
- **Resolution.** `occurred_at` has microseconds; browser `Date.now()` has milliseconds (often coarsened further). Report milliseconds.
- **Bias.** The start is taken before the commit, so the interval slightly overstates the commit-to-render latency (by the in-transaction time after `occurred_at`, usually small but larger under ledger lock contention). This errs in the conservative direction for an "under 1 s" claim.
- **Load.** Results depend on what else the runner does. Report the number of events, the load used, the browser and the machine.
- **Missed notifications.** If a notification is lost, the poll bounds the delay at about 2 s. A p95 above 1 s with a cluster near 2 s points at notification delivery, not rendering.

## Not measured by this method

Exact database commit-to-render latency. PostgreSQL commit timestamps (`track_commit_timestamp`) are off and stay off for this prototype; enabling them needs a server restart and is out of scope. Any report must call the figure "occurred_at-to-render (approximation)", never "commit-to-render".

## Exact measurement (not implemented)

Would need, in addition: `track_commit_timestamp = on` and `pg_xact_commit_timestamp(xmin)` read for the event row, or a server-side timestamp taken after commit and sent outside the hashed envelope (for example an SSE comment or a separate metrics histogram of notify-to-frame time). Neither exists.

## Reporting rule

A report states: method (this page), environment, sample count, p50 and p95 in milliseconds, and the limitations above. T-CC-14 asks for "NF-02 reported with method"; a report that follows this page satisfies that wording only as an approximation, and must say so.
