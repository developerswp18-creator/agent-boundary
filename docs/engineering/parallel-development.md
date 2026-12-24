# Parallel development contracts

Three developers work in parallel on branches cut from `develop`. This page is the contract between them: where each area plugs in, which shared modules to import, and which files nobody but the owner changes. The machine-readable ownership list is [`file-ownership.json`](file-ownership.json); `scripts/check_ownership.py` enforces it in the `docs` workflow.

| Branch | Owner | Area |
|--------|-------|------|
| `feat/atiya-operations` | Atiya Maryam | Operational dashboard, Policy Studio, approvals, tasks, topology, registry |
| `feat/gulshair-evidence` | Gulshair | Evidence Vault, verification laboratory, replay, browser verification, QA reports |
| `feat/hamza-agent` and `infra/*`, `fix/*`, `deps/*`... | Hamza | Shared code and infrastructure, backend core, agent runtime, analyst |
| `feat/hamza-story` | Hamza | Landing narrative |

Rules: one owner per writable file; ask the owner for any change to a file you do not own; pull requests target `develop`; only Hamza merges, with a merge commit; no force pushes; nobody rewrites published history.

## 1. Backend router registration

- Register nothing in `api/app.py` or `api/routes.py` yourself. Each area has its router module, already included by the app:

| Area | Module | Import | Namespace | Owner |
|------|--------|--------|-----------|-------|
| operations | `apps/api/src/agent_boundary/api/routers/operations.py` | `agent_boundary.api.routers.operations.router` | `/v1/analytics` | Atiya |
| evidence | `apps/api/src/agent_boundary/api/routers/evidence_read.py` | `agent_boundary.api.routers.evidence_read.router` | `/v1/replay`, `/v1/evidence/checkpoints`, `/v1/evidence/events` (GET only); `/v1/lab`, `/v1/evidence/verifications` | Gulshair |
| agent | `apps/api/src/agent_boundary/api/routers/agent.py` | `agent_boundary.api.routers.agent.router` | `/v1/agent-runs` | Hamza |

- `apps/api/tests/security/test_router_registry.py` fails when a route leaves its namespace, two areas overlap, a route is registered twice, or a read-only namespace gets a non-GET route.
- Every route declares `Depends(authz(...roles))` from `agent_boundary.api.deps` (or `public()`, which needs Hamza's review). `apps/api/tests/security/test_route_authorization.py` fails on an undeclared route; the expected public set is fixed.
- Write full paths (`@router.get("/v1/replay/tasks/{task_id}/timeline")`). Request bodies extend a strict model (`model_config = ConfigDict(extra="forbid")`). Errors: `raise HTTPException(status, {"code": "lower_snake", "detail": "text"})`. Database access: `request.app.state.db.begin()` and parameterized `sqlalchemy.text`. A state change appends ledger events through `agent_boundary.persistence.ledger.append(conn, [...])` in the same transaction.
- New tables or columns need a migration. Migrations are Hamza's (head is `0002`); request one with the schema you need.
- Add a row per route to your area's permissions file in the same change (section 9).

## 2. Navigation registration

- `apps/web/src/lib/nav.ts` assembles `NAV` from three area files. Add or change entries only in your file:
  - `apps/web/src/features/operations/nav.ts` exports `operationsNav` (Atiya)
  - `apps/web/src/features/evidence/nav.ts` exports `evidenceNav` (Gulshair; orders 80 to 89 reserved)
  - `apps/web/src/features/agent/nav.ts` exports `agentNav` (Hamza)
- Entry type: `NavEntry = { order: number; href: string; label: string; gate: [method, routeTemplate] }`, imported with `import type { NavEntry } from "@/lib/nav"`. Current orders: Overview 10, Live timeline 20, Tasks 30, Approvals 40, Policies 50, Upstream registry 60, Topology 70, Evidence 80, Health and alerts 90.
- The gate is a route key exactly as the server declares it (`["GET", "/v1/replay/tasks/{task_id}/timeline"]`). The sidebar shows the entry only when `GET /v1/auth/me` reports `access["GET /v1/..."] === true`. Add an entry only for a page that exists and works, and only with a gate route that exists (a gate for a missing route hides the entry for everyone).
- Duplicate hrefs throw at startup.
- Pages: `apps/web/src/app/app/<route>/page.tsx` inside your area. A direct visit to a page whose nav entry is not allowed shows the permission page; the server still refuses the API calls.
- Session: `import { useSession } from "@/lib/session"` (existing pages may keep `../layout`). Permission checks for actions: `import { can } from "@/lib/access"` with a route key.

## 3. CSS integration

| File | Owner | Loaded by |
|------|-------|-----------|
| `apps/web/src/app/globals.css` | Hamza | root layout: tokens (`--ink`, `--pass`, `--deny`, `--hold`, `--alert`, `--line`, `--text`, `--muted`, type steps), base elements, shell, cards, tables, badges, forms, `.wrap` |
| `apps/web/src/features/operations/operations.css` | Atiya | `app/app/layout.tsx`, after globals |
| `apps/web/src/features/evidence/evidence.css` | Gulshair | `app/app/layout.tsx`, after globals |
| `apps/web/src/features/story/story.css` | Hamza (story) | `app/page.tsx` |

Use `var(--token)` values only. Prefix new classes: `ops-` (operations), `ev-` (evidence), `story-` (landing). New tokens or changes to shared primitives are requests to Hamza. Feature CSS must not restyle global elements (`button`, `table`, `input`) or another area's classes.

## 4. Shared API client and types

- HTTP: `import { api, ApiError } from "@/lib/api"`. Same origin, session cookie, CSRF header on non-GET. Do not add another client, fetch wrapper or store.
- Errors to text: `import { describeError } from "@/lib/errors"`; UI: `import { ErrorBox, Empty, Loading, Denied, Badge, stateTone, Json } from "@/components/ui"`.
- Shared types (`Envelope`, `Me`, `Task`, `Approval`) live in `@/lib/api` (Hamza). Area-only types stay in your feature folder. Ask Hamza to promote a type when two areas need it.
- TanStack Query keys: reuse existing keys for the same endpoint; new keys start with your area (`["evidence-checkpoints", ...]`).

## 5. Policy schema

- `GET /v1/policies/schema` (all six operator roles, session required) returns a JSON Schema, draft-07, `Content-Type: application/schema+json`, `$id` `urn:agent-boundary:policy-document:v1`. It is declared before `/v1/policies/{pid}`, so `schema` is never read as a policy id.
- Source: `apps/api/src/agent_boundary/policy/schema.py` `policy_schema()`, built from the constants in `policy/document.py`. `apps/api/tests/unit/test_policy_schema.py` checks: existing policies pass both; 39 structural errors are rejected by both; semantic-only rules are rejected only by the server; enums and limits equal the validator constants; the condition vocabulary equals the names in `validate_condition`; Hypothesis shows the schema never rejects a document the validator accepts.
- Authority: the server. The schema is structural. Its `x-agent-boundary.semantic_only` list names what only the server checks: nesting depth over 8, documents over 262144 bytes, duplicate rule ids, canonical path rules, integers written as `1.0`, and tools and arguments checked at evaluation time. Always show the result of `POST /v1/policies/{pid}/validate` as the final answer.

## 6. Monaco

```tsx
import { JsonEditor, JsonDiffEditor, type JsonSchemaBinding } from "@/components/monaco";

const binding: JsonSchemaBinding = { uri: "urn:agent-boundary:policy-document:v1", schema, fileMatch: ["inmemory://policy/draft.json"] };
<JsonEditor path="inmemory://policy/draft.json" value={text} onChange={setText} schema={binding} ariaLabel="Policy document" onMarkers={setMarkers} />
<JsonDiffEditor original={a} modified={b} ariaLabel="Version diff" />
```

- Both components are client-only and lazily loaded; Monaco is fetched from `/monaco/vs` when the first editor mounts. `path` must match `fileMatch`. Schemas are passed inline and Monaco never fetches `$schema` URLs (`enableSchemaRequest: false`).
- Do not call `loader.config` or set `MonacoEnvironment` in feature code; `apps/web/src/components/monaco/setup.ts` (Hamza) does it once.
- `onReady` gives the raw editor instance if a feature needs commands or decorations.
- Accessibility: pass `ariaLabel`; keep a plain textarea fallback or the existing JSON textarea where keyboard users rely on it, and test with axe.

## 7. Evidence verification in the browser

- Available: `fflate` 0.8.4 (`import { unzipSync } from "fflate"`) and `apps/web/src/lib/webcrypto.ts`: `detectWebCrypto()`, `sha256Hex(bytes)`, `ed25519Verify(publicKeyHex, signatureHex, message)`, `hexToBytes`, `bytesToHex`. Native WebCrypto only; no algorithm is implemented in this repository's JavaScript.
- Bundle format (from `apps/api/src/agent_boundary/evidence/service.py`): ZIP with `events.jsonl`, `checkpoints.jsonl`, `keys.json`, `manifest.json`; `manifest.files` maps each other file to its SHA-256 hex.
- Format-frozen, owner Hamza, changes need an ADR: `apps/api/src/agent_boundary/evidence/canonical.py` (RFC 8785 canonical JSON) and `evidence/chain.py` (SHA-256 hash chain). Checkpoint signatures are Ed25519 over SHA-256(JCS(body)), the SHA-256 digest of the RFC 8785 canonical bytes of the checkpoint body (`evidence/checkpoint.py`), not over the canonical bytes themselves; verifying them in the browser needs an RFC 8785 canonicalizer in TypeScript that matches `canonical.py` on shared test vectors (T-EV-21). That canonicalizer is not part of the foundation.
- The trusted public key must come from outside the bundle; `/v1/evidence/status` serves the live key, which is convenient but not independent.

## 8. Metrics and event timing

- `GET /v1/metrics/summary?range=15m|1h|6h|24h|7d` (all roles) is the only metrics read API. Its fields are defined in [`docs/operations/dashboard-metrics.md`](../operations/dashboard-metrics.md). It returns counts by state and percentiles, not time series.
- If charts need series, add a route in the operations router namespace (`/v1/analytics/...`), computed from persisted `tool_calls` (indexed on `created_at`) with the same validated `range` keys, and document it in `docs/operations/permissions/operations.md` and `dashboard-metrics.md`. Native SVG is the approved rendering; no chart dependency.
- `GET /metrics` (Prometheus) is not for the UI: it needs the metrics bearer token.
- Event-to-render timing: [`docs/operations/event-timing.md`](../operations/event-timing.md) (`occurred_at` to DOM, same host, approximation only).

## 9. Authorization and permissions documentation

- The server decides. The UI reads `access` from `GET /v1/auth/me` and never keeps role lists.
- Route tables: `docs/operations/permissions/core.md` (Hamza), `operations.md` (Atiya), `evidence.md` (Gulshair), `agent.md` (Hamza). `test_role_permissions_doc_matches_declarations` reads all four, rejects duplicates and checks each route is in its router's file. Row format in [`../operations/role-permissions.md`](../operations/role-permissions.md).

## 10. Numbers and identifiers that are shared sequences (P-7)

| Sequence | Rule |
|----------|------|
| Alembic migrations | Only Hamza creates them; next is `0007` |
| ADRs | `0006` Gulshair (external checkpoint anchoring, T-EV-23); `0007` Hamza (agent runtime); `0008` Hamza (security analyst); `0009` Hamza; `0010` and `0011` Atiya; `0012` story |
| Spec directories | New ones are created by their area owner: `.kiro/specs/replay/`, `.kiro/specs/verification-lab/` (Gulshair); others Hamza |
| Nav orders | Operations 10 to 79 and 90 to 99, evidence 80 to 89, agent 100 and up |
| Ledger event types | Lower-case dotted names; new types are listed in the pull request; do not reuse an existing name for a different payload |

## 11. Environment variables (P-10)

No feature in this phase needs a new environment variable or secret. `AB_DIAGNOSTICS=1` on the web server enables `/app/diagnostics` (CI only; never needed locally). The agent runtime (phase 005.3) reads `AB_AGENT_*` variables, listed in [agent-runtime.md](agent-runtime.md) section 2; it is off unless `AB_AGENT_ENABLED=true`. The provider key (`AB_AGENT_API_KEY` or `AB_AGENT_API_KEY_FILE`; in compose preferably the Docker secret named by `AB_AGENT_API_KEY_SECRET_FILE`) is read only on the server and never committed. The security analyst (phase 005.4) adds `AB_EVIDENCE_DB_PASSWORD` / `AB_EVIDENCE_DB_PASSWORD_FILE` (compose generates it in the data volume; no `.docker-data/env` change) and `AB_ANALYST_MAX_TOOL_RESULT_CHARS`; see [security-analyst.md](security-analyst.md).

## 12. Diagnostics page

`/app/diagnostics` exists only when the web server starts with `AB_DIAGNOSTICS=1`. It loads Monaco with the server schema, renders the diff editor, runs the WebCrypto check and, for auditors and admins, unzips a freshly exported bundle and compares each file with `manifest.json`. It is not linked from navigation. Its browser test is `apps/web/tests/e2e/foundation.spec.ts`.

## 13. Not available yet

Time-series metrics; replay, checkpoint and event-range read routes; key rotation (needs an `ab-admin` subcommand, Hamza; `signing_keys.retired_at` already exists, so no migration is expected); a TypeScript RFC 8785 canonicalizer; CODEOWNERS (needs the teammates' GitHub handles); branch protection (repository setting).
