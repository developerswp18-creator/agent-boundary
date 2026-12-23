# NF-02: event-to-render latency (T-CC-14)

NF-02 target: an event is visible in the command center within 1 s at p95.

This report measures **occurred_at-to-render latency, an approximation**. It is not commit-to-render latency. The method is the one approved in [`../operations/event-timing.md`](../operations/event-timing.md); this page applies it and records results. Exact commit-time measurement stays pending (see "Not measured").

## Measurement

Test: [`apps/web/tests/e2e/latency.spec.ts`](../../apps/web/tests/e2e/latency.spec.ts).

1. Sign in through the login page as `dev-issuer` (session cookie; CSRF token from `GET /v1/auth/me`, sent as `X-CSRF-Token`).
2. Open `/app/timeline` and wait until the stream status reads `live`.
3. Install one `MutationObserver` on the document before any probe. It records, per `data-seq`, the browser `Date.now()` of the row's first DOM insertion, counts repeated insertions, and logs stream status changes.
4. Read `ledger_head` from `GET /v1/metrics/summary`. Every event at or below it is backlog and is never sampled.
5. For each probe, sequentially: `POST /v1/agents` with a unique name `nf02-probe-<run>-<i>`. The backend appends an `agent.registered` event. The test finds that event by its payload name through `GET /v1/events?type=agent.registered&after=<cursor>`, takes its `seq` and `occurred_at`, then waits for the observer's record of that `seq`.
6. Sample = render time (browser `Date.now()`) minus `occurred_at` (parsed with microseconds). 5 warm-up probes are discarded, then 100 samples are kept.

Exclusions: backlog (seq at or below the baseline), unrelated events (other types or other payload names), duplicates (a seq seen twice is a failure, a repeated row insertion is counted).

Recorded: sample count, p50, p95 (nearest rank), min, max, negative samples, failed probes with reasons (POST error, event not found, not rendered within 5 s), duplicate insertions, stream reconnects, environment. The full report, including every sample, is attached to the Playwright result as `nf02-latency.json` and printed as a `NF02 {...}` line in the CI log.

The test fails if any probe fails, fewer than 100 samples are collected, or a row is inserted twice. It does not fail when p95 exceeds 1000 ms; that outcome is reported here as "not met". This keeps measurement validity gated while performance on a shared CI runner is reported rather than hidden behind a flaky gate.

## Environment and prerequisites

- Runs only when `E2E_CREDENTIALS` is set and either `CI=true` or `NF02_DISPOSABLE=1`, and only against a loopback `baseURL`. Each probe creates a real agent row and ledger event, so run it only on a disposable stack, never on a shared or production database.
- In CI it runs inside the existing `web` workflow's "End-to-end tests" step: Compose stack from `infra/dev-up.sh`, `next start` on port 3000, Chromium, GitHub `ubuntu-24.04` runner. API, database and browser share one host and one clock.

Reproduce locally on a disposable Compose stack (same steps as `.github/workflows/web.yml`). Untested locally: these commands mirror the CI steps, but were not run on a workstation for this report.

```
uv sync --all-packages --locked --python 3.12
./infra/dev-up.sh
docker compose --env-file .docker-data/env -f infra/compose.yaml exec -T api cat /data/credentials.tsv > .docker-data/credentials.tsv
corepack pnpm --filter @agent-boundary/web build
(cd apps/web && API_URL=http://127.0.0.1:8000 pnpm exec next start -p 3000)
NF02_DISPOSABLE=1 E2E_CREDENTIALS=$PWD/.docker-data/credentials.tsv corepack pnpm --filter @agent-boundary/web exec playwright test latency.spec.ts
```

## Timestamps

| Point | Source | Clock |
|-------|--------|-------|
| Start | `envelope.occurred_at`, set in `persistence/ledger.py` `append()` before commit, ISO 8601 with microseconds | API process |
| End | First DOM insertion of `tr[data-seq="<n>"]` on `/app/timeline`, `Date.now()` in the browser | Browser process |

## Results

Metric: occurred_at-to-DOM-insertion latency (approximation). Not database commit-to-render, and not confirmed physical screen paint.

| Item | Value |
|------|-------|
| Source commit | `fd82a5a76dc10f74cea2d4fe659a75ef4acbb18a` |
| Run | [GitHub Actions `web` job 158814609762](https://github.com/developerswp18-creator/agent-boundary/actions/runs/51399435900/job/158814609762), "End-to-end tests" step, `NF02 {...}` log line |
| Environment | GitHub Actions Linux runner (`ubuntu-24.04`), Compose stack and `next start` on the same host, Chromium |
| Same host / clock | yes |
| Probe | `POST /v1/agents` -> `agent.registered`; first `tr[data-seq]` insertion on `/app/timeline`, `MutationObserver` + `Date.now()` |
| Load | sequential probes, no concurrent load |
| Warm-up probes (discarded) | 5 |
| Attempted / successful samples | 100 / 100 |
| Minimum | 2.7 ms |
| p50 | 3.9 ms |
| p95 (nearest rank) | 6.1 ms |
| Maximum | 7.2 ms |
| Negative samples | 0 |
| Failed probes (POST error, not found, not rendered within 5 s) | 0 |
| Duplicate row insertions | 0 |
| Stream reconnects | 0 |
| Target | p95 < 1000 ms |

The latency test passed in that run, and the full end-to-end suite in the same step reported 58 passed. Values were copied from the job log by an authenticated reviewer; the per-sample list is in the run's `web-ci` artifact.

NF-02 status: **approximate target met** (p95 6.1 ms against 1000 ms, occurred_at-to-DOM-insertion, one CI run, sequential probes, no load). Acceptance on exact commit-to-render latency remains **pending** (see "Not measured").

Reading the numbers: all samples are far below the 2 s stream poll, so every probe was delivered by `LISTEN/NOTIFY`, not the fallback poll. One run on one runner is a single observation, not a distribution across runs or loads.

## Limitations

- Approximation only. The interval starts before commit, so it slightly overstates commit-to-render (conservative for an under-1 s claim).
- Same host, same clock is assumed. Cross-host numbers are invalid and are not published.
- `Date.now()` has millisecond (possibly coarsened) resolution. Results are reported in ms.
- Sequential probes on an otherwise idle stack; no concurrent load. Results from a shared CI runner vary between runs.
- The end point is DOM insertion, not paint. A frame of paint latency (about 16 ms at 60 Hz) is not included.
- A missed `LISTEN/NOTIFY` falls back to the 2 s stream poll; samples near 2 s indicate that path.
- The probe event type is `agent.registered`. Other event types travel the same ledger, stream and render path; they were not measured separately.

## Not measured

Exact database commit-to-render latency. It needs `track_commit_timestamp` or a post-commit server timestamp outside the hashed envelope, neither of which exists. Acceptance on exact commit time stays pending.
