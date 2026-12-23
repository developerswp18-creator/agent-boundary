# Web dependencies (shared, owner: Hamza)

`apps/web/package.json`, `pnpm-lock.yaml`, the root `package.json` and `pnpm-workspace.yaml` are changed only by Hamza. Lockfiles are marked `merge=binary` in `.gitattributes`, so two branches that both change one cannot be merged; ask Hamza instead.

## Added in Phase 005.1

| Package | Version | License | Why | Verified |
|---------|---------|---------|-----|----------|
| `monaco-editor` | 0.58.0 (pinned) | MIT | Policy editor (T-PS-08), JSON schema validation, diff | Registry metadata, frozen install, self-hosted load in Chromium with the production CSP, JSON worker, schema markers, diff editor (`apps/web/tests/e2e/foundation.spec.ts`) |
| `@monaco-editor/react` | 4.7.0 (pinned) | MIT | React wrapper and loader. Latest stable; 4.8.0 is still a release candidate | Peer ranges: React `^16.8 \|\| ... \|\| ^19`, `monaco-editor >=0.25 <1`, satisfied by React 19.3.1 and monaco 0.58.0 |
| `fflate` | ^0.8.4 (resolved 0.8.4) | MIT, no dependencies | Reading exported evidence bundles (ZIP) in the browser | Unzips a real `POST /v1/evidence/exports` bundle in Chromium; every file's SHA-256 matches `manifest.json` (`foundation.spec.ts`) |

Not added: chart libraries (native SVG is the approved approach), `@noble/ed25519` or `@noble/curves` (WebCrypto Ed25519 is available in the supported browsers; see below), GSAP, Lenis, OpenTelemetry, any model SDK.

## Monaco hosting

- `pnpm gen` (run by `dev` and `build`) executes `apps/web/scripts/copy-monaco.mjs`: it copies `node_modules/monaco-editor/min/vs` (the AMD build, about 18 MB) to `apps/web/public/monaco/vs`, writes `public/monaco/VERSION`, and skips the copy when the stamp matches. `apps/web/public/monaco/` is git-ignored, so nothing generated is committed and the tracked-files check in the `web` workflow stays clean.
- The copy fails if the installed version differs from the pinned version, and if the build enables DOMPurify's `SAFE_FOR_TEMPLATES` (see the advisory below).
- `@monaco-editor/loader` defaults to a jsDelivr CDN. `apps/web/src/components/monaco/setup.ts` overrides that with `/monaco/vs` before any editor mounts. The CSP (`script-src 'self'`) would block a CDN load anyway, so a misconfiguration fails closed instead of loading remote code.
- Monaco embeds its icon font (codicon) as a `data:` URL, which the CSP's `default-src 'self'` blocks (the browser test caught this). The copy step writes each embedded font to `/monaco/vs/fonts/<sha256 prefix>.ttf` and rewrites the reference, so the CSP stays unchanged. Its JSON workers start as same-origin `blob:` workers, allowed by the existing `worker-src 'self' blob:`.
- The shared editors set Monaco's `editContext: false`, so input uses Monaco's hidden textarea. With the browser EditContext API, automated keyboard input did not reach the model in Chromium during the spike; the textarea path is Monaco's long-standing input and screen-reader path.
- Browser evidence (web workflow run 51325154286, `foundation.spec.ts`): 22 requests to `/monaco/vs/`, all same-origin; no request to another host; two blob workers; no CSP violation; no console error; schema marker for an unknown property; controlled update to a valid document clears markers; one typed character reaches the model and `onChange`; diff editor renders.

## Audit findings that remain

`pnpm audit --prod` reports two advisories for `dompurify` 3.4.17 through `monaco-editor` 0.58.0: GHSA-hrxw-jjj6-2g2j (high) and GHSA-qm7q-q8h9-jg8q (moderate). Both are bypasses of DOMPurify's `SAFE_FOR_TEMPLATES` option.

- Monaco 0.58.0 vendors its own copy of DOMPurify 3.4.17 inside `min/vs/editor-*.js`; the npm `dompurify` package is not what the browser runs. A pnpm override was tried and removed: it silenced the audit without changing the shipped code.
- The shipped Monaco build never sets `SAFE_FOR_TEMPLATES` (checked by searching the build; `copy-monaco.mjs` repeats the check on every `pnpm gen` and fails if that changes).
- Monaco uses DOMPurify for markdown it renders (hovers, completion documentation). In this app that text comes from the bundled editor and from the policy schema served by our own API.

Re-reviewed in Phase 005.2 against the GitHub advisory records: GHSA-hrxw-jjj6-2g2j (high, `dompurify < 3.5.0`, first patched 3.5.0) and GHSA-qm7q-q8h9-jg8q (moderate, `< 3.4.18`, first patched 3.4.18). Both require `SAFE_FOR_TEMPLATES: true` and a template engine that compiles the sanitized DOM afterwards (the advisories demonstrate Vue 3 in-DOM templates and AngularJS). This app uses neither, and Monaco never enables the option. monaco-editor 0.58.0 (2026-11-23) is still the latest stable release and predates both advisories; no compatible fixed release exists, so the version is unchanged.

Conclusion: not reachable in this app as configured. The advisories stay visible in the audit output on purpose. Re-assess on every Monaco upgrade; prefer a Monaco release that vendors DOMPurify >= 3.5.0 once one exists.

## Browser cryptography

Probed with Playwright in the `web-dependencies` workflow (run 51311737479): HeadlessChrome 161 and Firefox 162 both support WebCrypto SHA-256 and Ed25519 (generate, sign, raw import, verify). The CI browser test also proves Ed25519 verification of the RFC 8032 test vector in Chromium through `apps/web/src/lib/webcrypto.ts`. WebKit/Safari was not probed. WebCrypto requires a secure context; `http://127.0.0.1` and `http://localhost` qualify, a plain-HTTP LAN address does not.

Recommendation for browser verification: native WebCrypto only. If a supported browser lacks Ed25519, show that verification is unavailable in that browser instead of adding a JavaScript fallback; a fallback library needs a separate review and is not installed.

## How to add or update a web dependency

1. Ask Hamza. He edits `apps/web/package.json` on a `deps/*` branch.
2. The `web-dependencies` workflow resolves `pnpm-lock.yaml`, proves `pnpm install --frozen-lockfile`, audits, and uploads the resolved lockfile as an artifact.
3. Hamza reviews the artifact and commits the lockfile together with `package.json` in one commit.
