# Dashboard Metrics

The overview page shows figures computed by the backend from persisted records. Nothing is estimated in the browser.

## Time range

`GET /v1/metrics/summary?range=` accepts `15m`, `1h`, `6h`, `24h` or `7d`. Anything else returns 422 with code `invalid_range`. Without `range`, `window_minutes` (up to 10080) still works for older clients. The response states the range as `from`, `to` (UTC, `Z` suffix) and `minutes`. The page remembers the chosen range in the browser's local storage and defaults to one hour.

Queries are bounded by `created_at` on `tool_calls`, which has an index (migration 0002).

## Definitions

| Figure | Meaning | Depends on range |
|--------|---------|------------------|
| Active tasks | Tasks in state `active` whose expiry has not passed, now | No |
| Pending approvals | Approvals in state `pending`, now | No |
| Ledger head | Highest event sequence number, now | No |
| Tool calls | Calls created inside the range, grouped by state | Yes |
| Last call | Newest call time inside the range, or none | Yes |
| Call duration p50, p95, p99 | Percentiles of persisted `duration_us`: dispatch to completion, includes upstream time. The sample count is shown | Yes |
| Gateway overhead p50, p95 | Receive-to-dispatch time added by the gateway, from samples held in memory by this API process since it started. It is lost on restart, it is not persisted, and it does not follow the range | No |

Call duration and gateway overhead are different measurements and are shown separately.

## Empty, stale and failed states

No calls in range shows an explanation and suggests a longer range. If a refresh fails, the last good figures stay on screen with a notice and a retry button, stating the time they were computed.
