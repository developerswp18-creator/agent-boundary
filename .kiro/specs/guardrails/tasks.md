# Runtime Guardrail Engine (Module 04): Tasks

Nothing started. Check only after implementation and passing CI. Depends on M2 and `policy-studio` T-PS-01, T-PS-02.

- [ ] T-GR-01 Decision input and output models. Verify: unit tests, JSON round trip.
- [ ] T-GR-02 Condition evaluators for the closed vocabulary. Verify: unit tests per condition.
- [ ] T-GR-03 `evaluate` with default deny, deny-overrides, approval satisfaction. Verify: GR-01, GR-02, GR-03 property tests.
- [ ] T-GR-04 Step counter, error to deny conversion. Verify: GR-04 fault injection.
- [ ] T-GR-05 Path guard with attack corpus and Hypothesis generator. Verify: GR-05.
- [ ] T-GR-06 Database argument guard and clamp. Verify: GR-06 against real PostgreSQL.
- [ ] T-GR-07 Post-execution evaluation with redaction and withholding. Verify: GR-07.
- [ ] T-GR-08 Decision persistence and re-evaluation endpoint. Verify: GR-08.
- [ ] T-GR-09 Import scan for LLM clients. Verify: GR-10.
- [ ] T-GR-10 Fail-closed wiring for unavailable evaluator or ledger. Verify: GR-11.
- [ ] T-GR-11 Benchmark. Verify: GR-09 reported with method and hardware label.
- [ ] T-GR-12 Decision explanation UI. Verify: Playwright, axe, CC-10.
- [ ] T-GR-13 Docs: guard behavior and known limits. Verify: docs validation.
