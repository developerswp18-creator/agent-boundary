# Security Policy

## Status

Agent Boundary is a pre-release prototype in its foundation phase. It has no operational product capability and **must not be used to protect real systems or data**. No security guarantee is made for any part of it.

## Reporting a vulnerability

Do not open a public issue for a suspected vulnerability.

Use GitHub's private vulnerability reporting for this repository (Security tab, "Report a vulnerability"). If it is not enabled, contact the repository owner through their GitHub profile and ask for a private channel. A dedicated security email address has not been set up yet.

Please include affected files or components, reproduction steps, and the impact you believe it has. Do not include real credentials or personal data.

No response-time commitment is made at this stage.

## Scope

In scope once code exists: the gateway, authorization and policy decision path, evidence signing and verification, API and WebSocket authentication, isolation boundaries, and the web frontend.

Out of scope: vulnerabilities in third-party services or dependencies that have no effect on this project (report those upstream), and testing against systems you do not own.

## Safe testing

Test only against your own local deployment. The planned Boundary Verification Laboratory runs attacks only inside a project-owned isolated environment.

## Handling secrets

Never commit credentials. If you find one in the repository or history, report it privately so it can be rotated.

## Design rules

Security requirements and the trust model are in [`.kiro/steering/security.md`](.kiro/steering/security.md) and [`docs/security/`](docs/security/).
