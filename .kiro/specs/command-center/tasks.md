# Real-Time Command Center (Module 08): Tasks

Nothing started. Check only after implementation and passing CI. Depends on M4, M6, evidence-vault T-EV-07.

- [x] T-CC-01 `NOTIFY` after commit, shared `LISTEN` connection, cursor read loop, SSE endpoint with `Last-Event-ID`. Verify: CC-01 integration test. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-CC-02 REST read APIs: events, calls, summary (percentile SQL), topology, health. Verify: CC-06, CC-07 API tests. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-CC-03 Alert rule engine and persistence. Verify: CC-09 per-rule tests. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-CC-04 Role filtering and session and CSRF enforcement on all routes. Verify: CC-05 role matrix. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-CC-05 App shell, auth pages, design tokens, layout. Verify: Playwright login flow, axe. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] T-CC-06 `useEventStream` hook and store with reconnect and de-duplication. Verify: Vitest with a real local SSE test server, plus CC-04 Playwright. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] T-CC-07 Live timeline view. Verify: CC-02, CC-03, E2E-05. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] T-CC-08 Task list and task page. Verify: Playwright. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] T-CC-09 Call detail with decision explanation and evidence link. Verify: CC-10. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] T-CC-10 Topology view (React Flow, ELK worker) with list alternative. Verify: Playwright, keyboard test. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50366264269)
- [x] T-CC-11 Health and alerts views. Verify: CC-07, CC-09. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] T-CC-12 Charts with accessible table alternatives. Verify: CC-06 equality check in Playwright `operations-v2.spec.ts`. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/51558912204)
- [x] T-CC-13 Accessibility pass. Verify: CC-08 axe and keyboard scripts. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50366264269)
- [x] T-CC-14 Append-to-render latency measurement. Verify: NF-02 reported with method in `docs/performance/nf02-latency.md` (occurred_at-to-first-DOM-insertion approximation, one CI run) and Playwright `latency.spec.ts`. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/51558912204)
- [x] T-CC-15 Docs: UI states and data sources table. Verify: docs validation. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50367984743)
