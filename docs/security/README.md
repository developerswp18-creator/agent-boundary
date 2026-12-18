# Security Documentation

Status: **foundation only.** No security property of Agent Boundary has been implemented or tested. Nothing here is a guarantee.

## Contents (planned)

| Document | Purpose | State |
|----------|---------|-------|
| Trust model and assumptions | Actors, trust levels, out-of-scope threats | Initial version in [`.kiro/steering/security.md`](../../.kiro/steering/security.md) |
| Threat model per module | STRIDE-style analysis tied to design docs | Written with each module's `design.md` |
| Security test catalog | Each claimed property mapped to the test that demonstrates it | Starts with the first implemented module |
| Known limitations | Properties explicitly not provided | Maintained continuously |

## Rules for claims

A security claim in any document must name: the property, the assumptions, and the test that demonstrates it. Claims without a passing test are listed as goals, not features.

Examples of limits to state where relevant:

- Lineage covers only data that crosses the gateway; copies made outside observable execution boundaries are invisible.
- Evidence signatures prove integrity relative to a public key. They do not protect against an attacker who controls the signing key or the verifier's trusted key.
- Replay does not repeat external side effects unless a human explicitly authorizes it.

Vulnerability reporting: see [`SECURITY.md`](../../SECURITY.md).
