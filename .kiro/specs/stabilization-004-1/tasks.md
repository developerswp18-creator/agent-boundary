# Operational Stabilization (Phase 004.1): Tasks

Check only after implementation and passing CI.

- [x] T-ST-01 CLI configuration resolver, entrypoint and compose environment. Verify: ST-01 unit and integration tests. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50361324036)
- [x] T-ST-02 Real Docker Compose integration test of the documented rotation workflow in a disposable project. Verify: ST-01. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50361324265)
- [x] T-ST-03 Policy editor reducer and UI. Verify: ST-02 Vitest and Playwright. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50366264269)
- [x] T-ST-04 Access map, role-aware navigation, permission page, 401/403 handling. Verify: ST-03 all-roles matrix test and Playwright. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50367031817)
- [x] T-ST-05 Composer deterministic layout and toolbar. Verify: ST-04 Vitest and Playwright overlap checks. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50366264269)
- [x] T-ST-06 Topology API and page. Verify: ST-05 integration and Playwright. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50366264269)
- [x] T-ST-07 Approvals API enrichment and page. Verify: ST-06 integration and Playwright. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50366264269)
- [x] T-ST-08 Dashboard ranges. Verify: ST-07 integration (including boundary) and Playwright. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50366264269)
- [x] T-ST-09 Responsive and accessible operational states. Verify: ST-08 viewport, zoom and axe Playwright tests. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50366264269)
- [x] T-ST-10 Approvals authority checks end-to-end: revoked-after-approve causes no upstream write; the earlier exactly-once, changed-argument, rejection, concurrent-decision and expiry tests remain. Verify: ST-06 integration tests. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50367513603)
