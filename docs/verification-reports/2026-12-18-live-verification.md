# Live verification report

- Procedure source: `tools/live_verify.py` (plan: `docs/product/live-verification-plan.md`)
- Environment: GitHub Actions runner, Docker Compose stack built from this repository (`infra/compose.yaml`), PostgreSQL 16, API running as role `ab_app`
- CI run: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232209557 (commit `136e422`; the later run 50232852740 on `3bc0698` also passed)
- The script observes the system only through its public interfaces: operator HTTP API, an MCP client against the published port, `docker compose exec` for upstream request logs and the agent-network probe, and the standalone `ab-verify` CLI.

| Step | Result | Detail |
|---|---|---|
| operators can log in with generated credentials | PASS | 6 roles |
| upstream tools discovered with schema hashes | PASS | 5 tools |
| V-01 allowed calls return real upstream data | PASS | |
| V-02 denied calls never reach the upstream | PASS | codes=policy_denied,tool_not_permitted |
| V-03 call budget is enforced | PASS | |
| V-04 approval executes exactly once | PASS | |
| V-04 revoked task is denied | PASS | |
| V-06 agent network cannot reach PostgreSQL but can reach the gateway | PASS | postgres=blocked api=open |
| V-06 no configured password appears in responses or events | PASS | |
| V-13 exported evidence verifies with an independently obtained key | PASS | events=65 checkpoints=1 |
| V-13 a modified event is detected at its sequence number | PASS | first_failure seq=26, event hash mismatch |

Not covered by this report: V-05 policy lifecycle, V-07 drift, V-10 command center truthfulness (covered by integration tests, not by this live script), and P1 procedures V-08, V-09, V-11, V-12, V-14 (modules not implemented).
