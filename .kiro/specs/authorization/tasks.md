# Task-Bound Authorization (Module 02): Tasks

Nothing started. Check only after implementation and passing CI. Depends on M3b (policy core), M4 (persistence).

- [x] T-AZ-01 Grant models, constraint vocabulary, `grant_hash`. Verify: unit tests, AZ-08 corpus. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-AZ-02 Conservative ceiling check. Verify: AZ-01 integration, property test that accepted grants never exceed the policy. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-AZ-03 Task, token and idempotency persistence and issuance transaction. Verify: AZ-02, AZ-09. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-AZ-04 Task state machine and transitions with events. Verify: AZ-06. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-AZ-05 Budget reservation and concurrency semaphore. Verify: AZ-05. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-AZ-06 Expiry sweep and lazy expiry. Verify: AZ-03. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-AZ-07 Revocation with cancellation registry and approval cancellation. Verify: AZ-04. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-AZ-08 Cross-task isolation tests and route enumeration test. Verify: AZ-07. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-AZ-09 Effective-permission property test. Verify: AZ-10. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-AZ-10 Operator routes with role and CSRF checks. Verify: security tests for each route. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-AZ-11 Task UI (form, list, revoke, token once). Verify: Playwright, axe. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] T-AZ-12 Docs: authorization model and limits in `docs/security/`. Verify: docs validation. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
