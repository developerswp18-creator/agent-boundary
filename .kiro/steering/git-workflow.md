---
inclusion: always
---

# Git Workflow

## Branches

- `main`: verified releases only. Never commit or merge here without explicit user release approval.
- `develop`: integration. Receives feature branches by non-squash merge (`git merge --no-ff`) after verification.
- Feature branches from `develop`, one independently scoped concern each: `feat/<slug>-<topic>`, `fix/<topic>`, `docs/<topic>`, `chore/<topic>`, `test/<topic>`, `infra/<topic>`.
- Exception: the root commit on `main` (repo hygiene files) exists only to allow branches in an empty repository.

## Before any change

Run and read: `git status`, `git remote -v`, `git branch --show-current`, `git log --oneline`. Confirm `origin` is the intended repository `developerswp18-creator/agent-boundary` (in this sandbox the URL is a Kiro gateway path ending in `/github/developerswp18-creator/agent-boundary.git`; that is expected). If the actual target differs, stop and ask.

## Commits

- Conventional Commits: `type(scope): imperative summary` with types `feat fix docs style refactor perf test build ci chore revert`. Scope = module slug or area (`gateway`, `api`, `web`, `steering`, `migrations`).
- Small, atomic, each one verified. Separate: architecture docs, infrastructure, migrations, business logic, API contracts, frontend components, tests, fixes, documentation.
- Tests for a behavior may share a commit with that behavior, or follow immediately; the history must always build and pass.
- Body explains why. Include the trailer `Assisted-by: Kiro (AI coding agent)`. AI assistance is never hidden.
- Inspect `git diff --cached` before every commit. Stage explicit paths, not `git add -A` blindly.
- Do not manufacture commits, backdate, rewrite published history, force-push, or commit secrets, build output or lockfile-less dependency changes.
- Do not invent contributor identities or roles.

## Integration and release

1. Validate on the feature branch (lint, types, tests relevant to the change).
2. Merge to `develop` with `--no-ff`. Never squash meaningful commits.
3. Pushing: only with user approval. `main` receives merges from `develop` only on explicit release approval, again with `--no-ff`.
4. Report actual commit hashes and actual validation output after each milestone.

## Pull requests (sandbox constraint)

`gh pr` and `gh issue` subcommands fail here. Open PRs with `gh api repos/{owner}/{repo}/pulls -f title=... -f head=... -f base=...`. Check existing PRs for the session first. Follow `CONTRIBUTING.md` for PR content.

## Migrations and generated files

Alembic migrations are never edited after merge to `develop`; add a new one. Lockfiles are committed, generated build output is not.
