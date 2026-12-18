# Environment Baseline

Inspected during Phase 001 in the development sandbox. Results are observations at that time, not guarantees.

## Repository

| Check | Result |
|-------|--------|
| Repository state | Empty, no commits, branch `main` |
| `origin` | Kiro gateway URL ending in `/github/developerswp18-creator/agent-boundary.git`, which maps to `developerswp18-creator/agent-boundary` |
| Commit identity | `Kiro Agent <244629292+kiro-agent@users.noreply.github.com>` (configured in sandbox) |

## Tools

| Tool | Version / status |
|------|------------------|
| OS | Amazon Linux 2023, x86_64 |
| Node.js / npm / pnpm | 24.24.0 / 11.4.2 / 12.28.0 |
| Python / pip / uv | 3.11.15 / 26.3.1 / 0.13.13 |
| git / gh / make / curl | 2.50.1 / 2.95.0 / 4.3 / 8.21.0 |
| Docker | CLI present; daemon cannot start (read-only `/var/lib/containers`) |
| Not installed | psql, redis-server, opa, openssl CLI, poetry, docker-compose |

## Blockers for later phases

| Blocker | Effect | Needed |
|---------|--------|--------|
| PyPI and npm return HTTP 403 through the sandbox proxy | No Python or JS dependency can be installed or version-verified | Registry access (or an approved mirror) |
| No usable container runtime | No Docker Compose stack, no isolation testing | Working Docker/Podman, or CI-only verification |
| No PostgreSQL, Redis, OPA | No integration tests for persistence, streams, policy | Services via containers or local install |

Until resolved, any work depending on these is "implemented, unverified" at best. GitHub Actions CI could provide verification if the user approves pushing.

## Not yet verified

Compatibility of the proposed library versions (for example MCP SDK with Python 3.11, Next.js with Node 24) has not been checked because registries are unreachable.
