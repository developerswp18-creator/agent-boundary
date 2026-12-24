# Evidence verification: reviewer and judge guide (T-EV-21, T-EV-22)

Branch `feat/gulshair-evidence` at `de0ead7` (pushed). Written on 2026-12-24 between 03:00 and 03:35 PKT by an AI coding agent (Kiro) on behalf of Gulshair, who owns the evidence area. Every command below was run for this guide unless it is marked "not run" with a reason. Local results come from one Windows 11 Pro machine (PowerShell 5.1, uv 0.12.0, Python 3.13.14, Node v26.13.1). CI runs on Ubuntu 24.04 with Python 3.12 and Node 22.

## What exists

| Item | Commit | Where |
|------|--------|-------|
| Reference verifier fix: an integer that canonical JSON cannot represent is reported (exit 1) instead of raising `ValueError` | `631f147` | [`verify.py`](../../packages/verifier/src/ab_verifier/verify.py), tests in [`test_verify.py`](../../packages/verifier/tests/test_verify.py) |
| Reference verifier fix: malformed input is reported (exit 1 or 2) instead of crashing, and records are no longer split at U+2028, U+2029 or U+0085 inside strings | `766fe5b` | same files |
| TypeScript verifier (T-EV-21): the reference's checks in the same order, with the same failure reasons and the report fields of `ab-verify --json` | `af7d452` | [`apps/web/src/features/evidence/verify/`](../../apps/web/src/features/evidence/verify/verifyBundle.ts) |
| 82 shared vectors, the reference checked against the specification, and the agreement test | `3a0d0af` | [`packages/verifier/tests/vectors/`](../../packages/verifier/tests/vectors/README.md), [`test_vectors.py`](../../packages/verifier/tests/test_vectors.py), [`evidence-verify.test.ts`](../../apps/web/tests/unit/evidence-verify.test.ts) |
| Browser page `/app/evidence/verify` (T-EV-22), outcome labels, Playwright spec, and a link on the evidence page | `a7021b8` | [`verify/page.tsx`](../../apps/web/src/app/app/evidence/verify/page.tsx), [`VerifyDropzone.tsx`](../../apps/web/src/features/evidence/VerifyDropzone.tsx), [`outcomes.ts`](../../apps/web/src/features/evidence/verify/outcomes.ts), [`evidence-verify.spec.ts`](../../apps/web/tests/e2e/evidence-verify.spec.ts) |
| Unit tests for the outcome labels, and a 60 s timeout for the deflate bomb test | `de0ead7` | [`evidence-verify.test.ts`](../../apps/web/tests/unit/evidence-verify.test.ts) |

The page has the heading "Verify evidence". The evidence page (`/app/evidence`) links to it with "Verify a bundle in this browser". T-EV-21 and T-EV-22 are still unchecked in the evidence-vault [`tasks.md`](../../.kiro/specs/evidence-vault/tasks.md). The page addresses requirement EV-R10 (P1): in-browser verification with WebCrypto.

The two verifiers agree on 81 of the 82 vectors: equal reports, or for malformed input the same exit code and message category. The one difference is intentional. For `zip-bzip2`, Python verifies the bzip2 entries, while the browser reports `unsupported` because the web app ships no bzip2 decoder. Both test suites assert this difference exactly, so a change on either side fails a test.

## Outcome states

The TypeScript verifier returns one status. `classifyReport` in [`verifyBundle.ts`](../../apps/web/src/features/evidence/verify/verifyBundle.ts) derives it from the report alone, so the agreement test applies the same rule to the Python report. The labels are `OUTCOMES` in [`outcomes.ts`](../../apps/web/src/features/evidence/verify/outcomes.ts). The unit tests "gives every state its own label" and "labels a report Independently verified only when it meets every condition for that claim" check them.

| Status | Label on the page | When | `ab-verify` exit code |
|--------|-------------------|------|-----------------------|
| `independently_verified` | Independently verified | No check failed, the export is contiguous, at least one signed checkpoint matches a bundled event, and the caller supplied a key. Every checkpoint key must equal that key; otherwise the result is `failed` with "checkpoint key differs from trusted key". | 0 |
| `integrity_verified` | Integrity passed but independently untrusted | As above, but no key was supplied, so the signatures were checked with the key in the bundle's own `keys.json`. | 0 |
| `incomplete` | Incomplete verification | No check failed, but no signed checkpoint matches a bundled event, or the export is not contiguous. A supplied key does not change this. | 0 |
| `failed` | Verification failed | A check failed. The page shows the first failure, with its sequence number when there is one. | 1 |
| `malformed` | Malformed evidence | The file is not a readable bundle: not a ZIP, a missing file, invalid JSON, or a nesting or digit limit the reference shares. | 2 |
| `unsupported` | Unsupported verification | The browser lacks WebCrypto SHA-256 or Ed25519, or the archive uses a feature or exceeds a limit that only the browser verifier has. Nothing is claimed about the evidence. | none |

Events after the last checkpoint are hash-chained but not signed. Every result with a report shows their count ("Events after the last checkpoint (chained, unsigned)"), and no status covers them by a signature. Before a check runs, the page shows "No bundle chosen yet." or "Not checked". Changing the file or the key clears a shown result.

Where the key comes from matters more than the label:

- The page uses a trusted key only when the operator types one into "Trusted public key (hex, optional)". It never fills that field from the bundle or from `GET /v1/evidence/status`.
- The verifier cannot tell where a typed key came from. A key copied from the evidence page or from `/v1/evidence/status` comes from the service that produced the bundle, so it is not independent, even though the page then says "Independently verified". The Playwright spec uses such a key as a stand-in for an operator's stored copy. That tests the mechanics, not independence.
- Exit code 0 alone does not mean independently verified. `ab-verify` also exits 0 for `integrity_verified` and `incomplete`, and its report and warnings show which applies.

## Check it yourself

Setup, once per clone, is `uv sync --all-packages --locked`, as CI runs it. Only `uv sync --all-packages --locked --dry-run` was run here. It printed "Would make no changes", so this machine's `.venv` already matched. `pnpm install` was not run, because `node_modules` already existed.

Commands 1, 2, 4 and 5 ran on 2026-12-24 between 03:02 and 03:10 at `3a0d0af`. The two later commits change only files under `apps/web` (`git log --stat 3a0d0af..de0ead7`), which these commands do not read. Command 3 ran at `3a0d0af` with the page files still uncommitted, and again at `de0ead7`.

| # | Run from | Command | Result |
|---|----------|---------|--------|
| 1 | repository root | `uv run --locked pytest packages/verifier/tests -q` | 138 passed in 75.98 s, exit 0 |
| 2 | repository root | `uv run --locked python packages/verifier/tests/vectors/generate.py --check` | exit 0, no output: `cases.json` equals the generator's output (a difference prints `differs: <id>` and exits 1) |
| 3 | `apps/web` | the Vitest command below | at `de0ead7`: 228 passed, exit 0; earlier runs below |
| 4 | repository root | `uv run --locked ab-verify --help` | exit 0, output below |
| 5 | repository root | the reference summary below | 82 vectors: exit code 0 for 27, 1 for 38, 2 for 17; no uncaught exception |

Command 1 runs with `-s` (set in the root `pyproject.toml`), so its output also contains `error: ...` lines written by CLI tests and two `BENCH NF-03` throughput lines. With `2>&1`, PowerShell 5.1 shows the stderr lines as `NativeCommandError` records. The exit code was still 0.

Command 3, in PowerShell:

```powershell
$env:AB_REQUIRE_AGREEMENT='1'; $env:AB_VERIFIER_PYTHON=(Resolve-Path ..\..\.venv\Scripts\python.exe).Path; npx.cmd --yes pnpm@10.34.10 exec vitest run tests/unit/evidence-verify.test.ts
```

`AB_REQUIRE_AGREEMENT=1` makes a missing Python a failure instead of a skip. Runs B, C and D added `--reporter=json --outputFile=<file in %TEMP%>` to count results per group.

- Run D, at `de0ead7`, Vitest start 03:27:47: 228 passed, exit 0. Per group: TypeScript against the specification 84, agreement with the reference 83, outcome labels 3, other focused unit tests 58. The deflate bomb test took 3040 ms.
- Run A, at `3a0d0af`, Vitest start 03:04:46: 1 file, 225 tests passed, exit 0.
- Run B, Vitest start 03:09:20, while command 5 ran in parallel: 224 passed, 1 failed. "stops a deflate bomb at the declared size instead of inflating it" exceeded Vitest's default 5000 ms test timeout (5065 ms). The test builds and compresses a 64 MiB buffer itself, so it is slow under CPU load. The verifier returned no verdict, so this is a test duration problem, not a wrong result; `de0ead7` gives the test a 60 s timeout. Per group: TypeScript against the specification 84 (the 82 vectors, "has a specification entry for every vector and no stale entries", and "never claims independent verification without a supplied key"); agreement with the reference 83 (81 "same result as the reference", 1 "zip-bzip2: documented difference is still exactly as documented", and "ran the reference on every vector"); focused unit tests 58.
- Run C, command started 03:10:45, nothing else of mine running: 228 passed, exit 0. The 3 outcome-label tests, later committed in `de0ead7`, were already in the working tree. The deflate bomb test took 3474 ms.

Command 4 output:

```text
usage: ab-verify [-h] [--trusted-key TRUSTED_KEY] [--json] bundle
Verify an evidence bundle offline
positional arguments:
  bundle                bundle .zip or directory
options:
  -h, --help            show this help message and exit
  --trusted-key TRUSTED_KEY
                        hex Ed25519 public key obtained out of band
  --json                machine-readable report
```

Command 5 runs the real CLI entry point on every vector, as the tests do:

```powershell
uv run --locked python -c "import sys, collections; sys.path.insert(0, 'packages/verifier/tests/vectors'); import run_reference; r = run_reference.run_all(); print(len(r), 'vectors; exit codes', sorted(collections.Counter(x['exit_code'] for x in r).items()), '; uncaught exceptions', sum(1 for x in r if x['exception']))" 2>$null
```

It printed `82 vectors; exit codes [(0, 27), (1, 38), (2, 17)] ; uncaught exceptions 0`.

Python tests behind the reference fixes and the vectors include `test_unrepresentable_integer_is_reported_not_raised`, `test_integer_too_long_to_parse_makes_the_bundle_malformed`, `test_exporter_line_separators_inside_strings_still_verify`, `test_deeper_nesting_is_malformed_without_a_recursion_error`, `test_duplicate_archive_entry_is_rejected`, `test_bzip2_archives_still_verify`, `test_cases_json_is_reproducible_from_the_generator`, `test_vectors_store_inputs_only` and `test_reference_result_matches_the_specification` (one case per vector).

Not run:

- `ab-verify` on an exported bundle: not run: no exported bundle exists on this machine, and exporting needs the compose stack.
- Web build (`next build`) and type check: not run locally: another agent was building the web app at the same time. The CI web job runs both.
- Playwright `apps/web/tests/e2e/evidence-verify.spec.ts`: not run locally: needs the compose stack. It runs in the CI web job (below).

CI, read at 03:28 to 03:31 with `gh run list --branch feat/gulshair-evidence` and `gh run view <id> --log`:

| Workflow | Run at `de0ead7` | Result | Detail |
|----------|------------------|--------|--------|
| ci | [51452654798](https://github.com/developerswp18-creator/agent-boundary/actions/runs/51452654798) | success | `pytest` 487 passed in 77.93 s; the log shows `packages/verifier/tests/test_vectors.py` with no failures |
| web | [51452654791](https://github.com/developerswp18-creator/agent-boundary/actions/runs/51452654791) | success | Vitest: `evidence-verify.test.ts` 228 tests, 83 skipped (the agreement block); whole suite 211 passed, 83 skipped. Playwright: all 6 tests in `evidence-verify.spec.ts` passed in Chromium; 60 passed in total |
| docs | [51452654765](https://github.com/developerswp18-creator/agent-boundary/actions/runs/51452654765) | success | |
| live-verification | [51452654871](https://github.com/developerswp18-creator/agent-boundary/actions/runs/51452654871) | success | not inspected further |

The six Playwright tests export a real bundle from the compose stack and check: independent verification with a supplied key while offline; integrity only without a key, and a new key clearing the result; a different key failing; a tampered copy failing at the changed event; a non-ZIP file being malformed and an invalid key being refused; and no serious axe violations on the page, reached through the evidence page link. At `3a0d0af` the same four workflows also succeeded (for example ci [51443435512](https://github.com/developerswp18-creator/agent-boundary/actions/runs/51443435512) and web [51443435251](https://github.com/developerswp18-creator/agent-boundary/actions/runs/51443435251)).

## Demo for a judge

Requires the compose stack; not run here.

1. Start the stack and fetch the generated credentials as in steps 1 and 2 of [live-verification.md](../operations/live-verification.md). Open the web app on `localhost` (or `127.0.0.1`) or over https: WebCrypto needs a secure context, and elsewhere the page reports "Unsupported verification".
2. Sign in as `dev-auditor`, with the password from `.docker-data/credentials.tsv` ([credentials.md](../operations/credentials.md)). Exporting needs the auditor or admin role.
3. Get the trusted key outside the API and the web app. `tools/live_verify.py` does this for V-13 by reading the signing key file inside the api container:

   ```sh
   docker compose --env-file .docker-data/env -f infra/compose.yaml exec -T api python -c "from agent_boundary.evidence.signer import Signer;from pathlib import Path;print(Signer.from_file(Path('/data/signing.key')).public_hex)"
   ```

   Not run here. It should equal the "Signing public key (hex)" row on the Evidence page.
4. On the Evidence page, select "Export full ledger bundle". The browser saves `evidence-bundle.zip`.
5. Select the link "Verify a bundle in this browser". The page heading is "Verify evidence".
6. No key: choose the file, leave "Trusted public key (hex, optional)" empty and select "Verify in this browser". Expected: "Integrity passed but independently untrusted", and the Public key row says "the bundle's own key (no key entered), not independently trusted".
7. Trusted key: paste the key from step 3 and verify again. Expected: "Independently verified", and the Public key row says "the key you supplied". You may switch the browser offline in its developer tools first. The Playwright spec verifies while offline and asserts that no request made during the check is a non-GET, carries a body or goes to another origin, and that no WebSocket opens. The unit test "makes no network request and leaves the input bytes unchanged" asserts that the verifier itself never calls `fetch`.
8. Tampered bundle: unzip, change one value inside one event's `envelope` in `events.jsonl` while keeping the JSON valid, and zip the files again at the top level of the archive. Expected: "Verification failed", first failure "manifest hash mismatch for events.jsonl". If you also replace the `events.jsonl` hash in `manifest.json`, the hash chain catches it instead: "seq N: event hash mismatch" at the changed event, as in the Playwright spec. Entries inside a folder make the bundle malformed (vector `zip-nested-path`), and so does a byte order mark that an editor adds to `events.jsonl` (vector `events-with-bom`).
9. Wrong key: change one character of the key. Expected: "Verification failed", "checkpoint key differs from trusted key".
10. Not a bundle: choose any file that is not a ZIP, for example a text file renamed to `.zip` or dropped on the drop area. Expected: "Malformed evidence", exit code 2. A key that is not 64 hex characters is refused before any check. When you leave the key field, the page shows "Enter exactly 64 hex characters (0-9, a-f) without 0x or spaces. You entered N.", where N is the number of characters entered.
11. Offline, on the same file: `ab-verify evidence-bundle.zip --trusted-key <key> --json`, as the page shows under "Verify offline". Not run here.

## Limitations

- Browser bounds (`DEFAULT_LIMITS` in [`types.ts`](../../apps/web/src/features/evidence/verify/types.ts)): archive 128 MiB, 64 ZIP entries, 128 MiB after decompression across all entries, JSON nesting 128 levels, 4300 integer digits. Exceeding one of the first three gives `unsupported`. The last two are limits the reference shares, so they give `malformed` (exit 2). Deflate input that produces no output for more than 64 KiB (`IDLE_LIMIT` in `zip.ts`) is also `unsupported`.
- bzip2 entries are `unsupported` in the browser (vector `zip-bzip2`), while `ab-verify` verifies them. The browser reads stored and deflate entries.
- The CI web job skips the agreement block. It runs the unit tests before it creates a Python environment, and the block is skipped when `AB_VERIFIER_PYTHON` is unset and no root `.venv` exists (run 51452654791: 83 skipped). The ci workflow does run `test_vectors.py`, and the web job does run the TypeScript block against the specification, so CI checks both verifiers against the same written expectations only when the web job runs. The web job does not run on a change that touches only the verifier, because `packages/verifier/**` is not in the `web.yml` paths, and when it does run it skips the agreement block. The direct comparison runs only locally for now. A [`web.yml`](../../.github/workflows/web.yml) change to run it in CI has been proposed to Hamza, who owns that workflow; it is not applied at `de0ead7`.
- A bundle cannot reveal truncation after the last checkpoint (vector `truncated-after-checkpoint` verifies; `test_truncation_after_last_checkpoint_is_documented_limit`) or a consistent history rewritten and re-signed by someone who holds the signing key ([ADR 0004](../adr/0004-evidence-format-and-integrity.md)). Re-signing with a different key is detected when a trusted key is supplied (vector `resigned-by-other-key`). Deleting an event from a contiguous export is detected (vector `deleted-event`). A non-contiguous export can leave events out undetected, which is why its result is never better than `incomplete` (vector `non-contiguous-export`). External checkpoint anchoring (T-EV-23, ADR 0006) is being drafted with status proposed and is not implemented.
- The independently verified outcome covers events only up to the last matched signed checkpoint. Events after it are hash-chained but unsigned, so anyone holding the bundle can change or add them without the key and the outcome stays the same. Every real export has at least one such event.
- The page cannot know where a typed key came from. A key copied from this service or from the bundle itself is not independent, and a result that relies on it is not an independent check.
- Both verifiers accept repeated JSON member names and keep the last value. RFC 8785 requires I-JSON input, which forbids repeated names, so another reader that keeps the first value can see different content in the same bytes. Whether the verifiers should reject repeated names is a pending decision for Hamza.
- The browser parses the bundle on its main thread, so a large bundle can freeze the tab. Use `ab-verify` for large bundles.
- The check runs in the browser, but the deployment being checked serves the page's code. The page says so and points to the offline verifier for a check that does not depend on the service.
- The vectors are synthetic and small (8 events per bundle). Agreement on them does not prove agreement on every input. The [vectors README](../../packages/verifier/tests/vectors/README.md) lists the other known differences, which all reject or refuse input.
- ADR 0004 describes the checkpoint signature loosely as a signature over the JCS bytes. The implementation signs SHA-256 of the JCS bytes, and both verifiers check that (vectors README, "Signed message").
- Local results come from one Windows machine. A failure seen only there, such as the timeout in run B, is an observation about that environment and not a CI result; it is reported here rather than hidden. Run D passed after `de0ead7` raised that test's timeout to 60 s.
