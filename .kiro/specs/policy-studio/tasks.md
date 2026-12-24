# Visual Policy Studio (Module 03): Tasks

Check only after implementation and passing CI. Depends on M2, M3b.

- [x] T-PS-01 Pydantic document models, limits, JSON Schema export. Verify: PS-01 unit and fuzz tests. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-PS-02 Compiler to IR, canonical hash. Verify: PS-02 property test, order-independence of semantics. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-PS-03 Conflict analyzer and labeled corpus. Verify: PS-04. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-PS-04 Version persistence, lifecycle, activation with event, cache invalidation. Verify: PS-03 integration. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-PS-05 Policy tests table and runner. Verify: PS-05. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-PS-06 Role enforcement, four-eyes setting, activation gate. Verify: PS-07, PS-08. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-PS-07 API routes with strict models and CSRF. Verify: security tests per route. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-PS-08 Editor UI: Monaco with schema, results panel, test table, version list and diff. Verify: Playwright `operations-policy.spec.ts` (PS-08, including axe), integrated on develop. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/51558912204)
- [x] T-PS-09 Visual composer (React Flow, ELK, accessible form editing path). Verify: PS-06 round trip, keyboard-only Playwright test. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50264319355)
- [x] T-PS-10 Docs: policy reference generated from the schema (`scripts/gen_policy_reference.py`, `docs/product/policy-reference.md`). Verify: docs validation and the drift unit test `test_policy_schema_sync.py`. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/51558912211)
