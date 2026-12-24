# Gateway (Module 01): Tasks

Nothing started. Check a box only after implementation and a passing CI run. Depends on slice milestones M2, M3b, M4, M5 for the pure cores, persistence and authorization.

- [x] T-GW-01 **Spike.** Using mcp 2.x in CI, prove with a real client: (1) a `tools/call` interception hook, (2) per-request authentication context, (3) stateless mode with denial errors, (4) cancellation propagation. Commit findings to `docs/adr/` as an amendment or new ADR. If it fails, decide the mcp 1.x fallback by ADR before continuing. Verify: spike test file passes in CI and findings recorded. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-GW-02 Auth middleware: bearer extraction, hash lookup, state mapping, body limit while streaming. Verify: GW-01, GW-08 (body). (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-GW-03 Upstream filesystem server (SDK, fixtures root, symlink and traversal safe by `realpath` containment). Each upstream keeps a request counter and log that tests and live procedures can read (needed to prove E2E-02: a denied call produces no upstream request). Verify: SDK client tests plus direct negative tests against the upstream. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-GW-04 Upstream postgres server (SDK, allow-listed tables and columns, parameterized SQL, `ab_upstream` role). Same request counter and log as T-GW-03. Verify: SDK client tests, injection corpus. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-GW-05 Registry and `UpstreamManager`: discovery, pin, quarantine, reconnect backoff, health. Verify: GW-05, GW-07, GW-12. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-GW-06 `handle_list_tools`. Verify: GW-02, GW-03. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-GW-07 `handle_call` pipeline integrated with authorization, guardrails, ledger. Verify: GW-04, GW-06, GW-08, E2E-01, E2E-02. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-GW-08 Result validation, caps, content type filter. Verify: GW-09, GR-07 (size). (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-GW-09 Startup recovery. Verify: GW-11. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-GW-10 Secret canary and structural import tests. Verify: GW-10, NF-05. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-GW-11 Compose network placement and agent harness (`tools/ab-agent`). Verify: E2E-06. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852740)
- [x] T-GW-12 Metrics, spans, events. Verify: assertions on `/metrics` and event types in integration tests. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/51342257106)
- [x] T-GW-13 Operator routes and UI for the upstream registry. Verify: Playwright (after M9 shell exists). (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50264319355)
- [x] T-GW-14 Overhead benchmark. Verify: NF-01 reported with method. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-GW-15 Update `docs/security/` with the gateway threat model and limits. Verify: docs validation and review. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
