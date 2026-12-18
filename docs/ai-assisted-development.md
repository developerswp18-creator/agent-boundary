# AI-Assisted Development

This project is developed with an AI coding agent (Kiro) working under direction of the repository owner.

## What this means in practice

- The agent writes code, tests, specs and documentation within scopes the owner approves.
- Commits made by or with the agent carry the trailer `Assisted-by: Kiro (AI coding agent)`. Git author metadata shows the identity configured in the environment and is not altered.
- The owner reviews specs before implementation and must approve pushes, merges to `main`, and license choice.
- Behavior the agent could not verify (for example due to blocked package registries) is reported as unverified, not assumed to work.

## Safeguards

- Persistent steering rules in `.kiro/steering/` constrain the agent, including a zero-fake-functionality policy.
- Security decisions in the product are made by deterministic code, never by an LLM.
- Tests are not weakened to pass, and history is not rewritten or backdated.

## What this document does not claim

It does not name contributors or roles. Those are not assigned.
