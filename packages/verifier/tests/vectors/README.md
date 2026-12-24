# Shared evidence-verifier vectors

Synthetic test inputs for the two evidence verifiers: the Python reference (`ab-verify`, [`verify.py`](../../src/ab_verifier/verify.py)) and the independent TypeScript verifier ([`apps/web/src/features/evidence/verify/`](../../../../apps/web/src/features/evidence/verify/verifyBundle.ts)) (task T-EV-21).

| File | Purpose |
|------|---------|
| `cases.json` | 82 bundles (named files or a ZIP) and the trusted key to pass, if any. Inputs only: no expected results. |
| `generate.py` | Deterministic generator. Keys come from fixed public labels and Ed25519 signatures are deterministic, so every input is reproducible. Byte-for-byte reproduction does not hold for the two compressed ZIPs, which `--check` compares by content. The keys exist only for these vectors. |
| `run_reference.py` | Runs the real reference CLI (`ab_verifier.cli.main`) on every case and prints the results as JSON. |
| [`../test_vectors.py`](../test_vectors.py) | Checks that `cases.json` is reproducible, and the reference results against expectations derived from the specification. |
| [`apps/web/tests/unit/evidence-verify.test.ts`](../../../../apps/web/tests/unit/evidence-verify.test.ts) | The same expectations for the TypeScript verifier, plus the agreement test: it runs `run_reference.py` on the same bytes and compares every report field. |

Expected outcomes live in the tests, written from [ADR 0004](../../../../docs/adr/0004-evidence-format-and-integrity.md) and the evidence-vault design (section 6), not in this directory.

## Commands

From the repository root (run on Windows; CI runs Linux):

```sh
uv run --locked python packages/verifier/tests/vectors/generate.py          # rewrite cases.json
uv run --locked python packages/verifier/tests/vectors/generate.py --check  # exit 1 if it differs
uv run --locked pytest packages/verifier/tests -q
npx --yes pnpm@10.34.10 --filter @agent-boundary/web exec vitest run tests/unit/evidence-verify.test.ts
```

The agreement block needs a Python with `ab_verifier` installed. It uses `AB_VERIFIER_PYTHON`, otherwise `.venv` at the repository root, and is skipped when neither exists. Set `AB_REQUIRE_AGREEMENT=1` to make a missing interpreter a failure.

## Signed message

Checkpoint signatures are Ed25519 over the 32-byte `SHA-256(JCS(checkpoint body))`: `_digest` and `sign_checkpoint` in `apps/api/src/agent_boundary/evidence/checkpoint.py`, checked the same way by `verify.py`. The evidence-vault design (section 3) states this correctly. Two documents describe it loosely as a signature over the canonical bytes: ADR 0004 ("an Ed25519 signature over its JCS bytes") and `docs/engineering/parallel-development.md` section 7. The implemented format is authoritative and unchanged; the wording needs a correction by the documents' owners.

## Numbers

RFC 8785 serializes numbers as IEEE 754 doubles. The pinned `jcs` 0.3.0 refuses an integer that is not exactly a double, or whose canonical text would not read back as the same integer, instead of rounding it. Examples: 2^53 and 2^53+2 are accepted, 10^21 is accepted as `1e+21`, while 2^53+1, 2^63 and 10^30 are refused.

Classification, by the processing stage that decides it:

| Stage | Input | Exit code | Reason |
|-------|-------|-----------|--------|
| Parse | A number the JSON parser cannot read, for example an integer with more than 4300 digits (Python's default int-string limit) | 2 | `<file> line <n>: invalid JSON` |
| Validation | A parsed envelope containing any float (including `1.0`, `1e2`, `NaN`) | 1 | `float in envelope` |
| Validation | A parsed envelope containing an integer `jcs` refuses | 1 | `integer not representable in canonical JSON` |
| Signature | A checkpoint body that cannot be canonicalized | 1 | `checkpoint signature invalid` |

The reference raised an uncaught `ValueError` for the third row until this change; valid evidence is unaffected. The TypeScript parser keeps every integer as an exact `bigint` and every float token as such, so `JSON.parse` rounding (2^53+1 becoming 2^53) and float hiding (`1.0` becoming `1`) cannot happen.
## Outcomes of the TypeScript verifier

The TypeScript report has the same fields as `ab-verify --json`. Its status is derived from that report alone (`classifyReport`), so it can be applied to the reference's report too:

| Status | Meaning |
|--------|---------|
| `independently_verified` | Every check passed, a caller-supplied key matched every checkpoint key, and at least one signed checkpoint matched a bundled event of a contiguous export. Events after the last checkpoint stay reported as chained but unsigned. |
| `integrity_verified` | As above, but the key came from the bundle. A key from `/v1/evidence/status` is equally not independent. |
| `incomplete` | Every check that ran passed, but no signed checkpoint links the bundled events: no checkpoint matched an event, or the export is not contiguous. A supplied key alone never upgrades this. |
| `failed` | A check failed (reference exit code 1). |
| `malformed` | Not a readable bundle (reference exit code 2). |
| `unsupported` | This runtime or verifier cannot check the input: no WebCrypto SHA-256 or Ed25519, an unsupported ZIP feature, or a limit only the browser verifier has. Nothing is claimed. |

## Differences from the reference

The two verifiers agree on 81 of the 82 vectors: equal reports, or for malformed input the same exit code and message category. One difference is intentional and asserted exactly by both test suites, so a change on either side is noticed:

| Vector | Reference (Python) | TypeScript | Why |
|--------|--------------------|------------|-----|
| `zip-bzip2` | verified | unsupported | The browser verifier reads stored and deflate entries, as the exporter writes. bzip2 needs a decompressor the web app does not have. Python keeps reading it. |

Resolved in the reference (each has a vector and a regression test in [`../test_verify.py`](../test_verify.py)):

| Vector | Reference before | Both verifiers now |
|--------|------------------|--------------------|
| `unicode-line-separator` | exit 2: `str.splitlines()` split records at U+2028, U+2029 and U+0085, which the exporter writes raw inside strings | verified; records split only at line breaks that cannot occur unescaped inside a JSON string |
| `manifest-files-not-object`, `keys-entry-not-object`, `first-envelope-not-object` | uncaught `AttributeError` | treated as absent: hash mismatch, unknown key, malformed row |
| `lone-surrogate`, `ledger-id-lone-surrogate` | uncaught `UnicodeEncodeError` | exit 1, `string not representable in canonical JSON`; in the ledger id, exit 2 |
| `bool-as-seq`, `checkpoint-seq-through-bool` | `true` accepted as 1 | exit 1, `malformed event row` / `checkpoint key unknown` |
| `nesting-5000`, `nesting-129-levels` | uncaught `RecursionError` (5000) | exit 2, `nesting deeper than 128 levels`, checked before parsing |
| `zip-duplicate-entry` | verified with the last copy | exit 2, `duplicate entry` |
Other differences without a vector, all toward rejection or refusal:

- Hex fields: the TypeScript verifier requires exactly 64 hex digits for hashes and keys and an even number of hex digits for signatures. `bytes.fromhex` also skips ASCII whitespace.
- `manifest.json` and `keys.json`: Python's `json.loads(bytes)` also reads UTF-16 and UTF-32, and surrogates encoded in UTF-8. The TypeScript verifier reads UTF-8 only, with an optional byte order mark, as Python does for UTF-8.
- ZIP: entry names with NUL or backslash, ZIP64, encrypted entries, data before the archive, an entry that inflates to more or less than its declared size, and overlapping entries are rejected or unsupported. Python's `zipfile` handles some of these differently, and on Windows it reads a backslash in a name as `/`.
- Deflate data that produces no output for more than 64 KiB (`IDLE_LIMIT`, for example tens of thousands of empty blocks) is unsupported in the browser, because fflate copies unconsumed input on every push. Python reads such a stream. Data after the end of a deflate stream is ignored by both.
- LZMA entries: Python also verifies them, while the browser refuses them as unsupported. No vector covers this yet (review A finding 7).
- Malformed results are compared by message category; text after `cannot read bundle:` or `invalid JSON:` comes from different libraries.

## Resource limits (TypeScript)

| Limit | Default | Exceeded |
|-------|---------|----------|
| Archive size | 128 MiB | unsupported |
| ZIP entries | 64 | unsupported |
| Bytes after decompression, all entries, counted while inflating | 128 MiB | unsupported |
| Deflate input without output (`IDLE_LIMIT`) | 64 KiB | unsupported |
| JSON nesting | 128 levels, as the reference (`MAX_DEPTH`) | malformed, exit 2 |
| Integer digits | 4300, as Python | malformed, exit 2 |

Limits the reference shares give the reference's exit code. Limits only the browser verifier has give `unsupported`, because the reference would read such input. Deflate data is inflated in 4 KiB input slices into a buffer of the declared size, so an entry that expands beyond it stops at once. Whether a stream is complete is fflate's decision on the final push; bytes after the end of the stream are not fed further once `IDLE_LIMIT` passes without output. CRC-32 is checked for every entry. Limits can be lowered per call.

## Scope and limits

The vectors are synthetic and small (8 events per bundle). Agreement on them does not prove agreement on every input; the differences above are the known ones.

Both verifiers accept repeated JSON member names and keep the last value. RFC 8785 requires I-JSON input, which forbids repeated names, so a reader that keeps the first value can see different content in the same bytes. Whether the verifiers should reject repeated names is a pending decision for Hamza. Verification is tamper evidence, not proof of completeness: truncation after the last checkpoint, rewriting with the signing key, and withholding events from an export remain undetectable (ADR 0004).
