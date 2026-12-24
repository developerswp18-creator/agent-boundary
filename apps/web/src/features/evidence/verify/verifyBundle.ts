/**
 * Independent TypeScript verifier for Agent Boundary evidence bundles (T-EV-21).
 *
 * The checks, their order and their failure reasons follow the Python reference verifier
 * (`packages/verifier/src/ab_verifier/verify.py`, ADR 0004), so the compatibility report can be
 * compared field by field on the shared vectors. Known, intentional differences are listed in
 * `packages/verifier/tests/vectors/README.md`. Checkpoint signatures are Ed25519 over
 * SHA-256(JCS(checkpoint body)), the format the service implements.
 */
import { detectWebCrypto, ed25519Verify, hexToBytes, sha256Hex } from "@/lib/webcrypto";
import { CanonicalizationError, canonicalBytes, containsFloat, containsNonCanonicalInteger, hasLoneSurrogate } from "./canonical";
import { JsonParseError, isBlankLine, parseJson, splitJsonLines, type ParseLimits } from "./strictJson";
import {
  DEFAULT_LIMITS,
  JsonFloat,
  MalformedBundleError,
  UnsupportedBundleError,
  type CompatReport,
  type CryptoProvider,
  type Failure,
  type JsonObject,
  type JsonValue,
  type Limits,
  type VerificationResult,
  type VerificationStatus,
  type VerifyOptions,
} from "./types";
import { readZipBundle } from "./zip";

const GENESIS_PREFIX = "agent-boundary/ledger/v1/";
const REQUIRED_FILES = ["events.jsonl", "checkpoints.jsonl", "keys.json"] as const;
const HEX64 = /^[0-9a-fA-F]{64}$/;
const EVEN_HEX = /^(?:[0-9a-fA-F]{2})*$/;
const UNMATCHED = /^checkpoint at seq -?\d+ not matched to a bundled event$/;

/** Native WebCrypto through the shared helpers in `@/lib/webcrypto`. */
export const webCryptoProvider: CryptoProvider = { detect: detectWebCrypto, sha256Hex, ed25519Verify };

/** True for a key in the format `ab-verify --trusted-key` takes: 32 bytes as 64 hex digits. */
export function isPublicKeyHex(value: string): boolean {
  return HEX64.test(value);
}

/** Verify a bundle ZIP as exported by `POST /v1/evidence/exports`. */
export async function verifyZipBundle(zip: Uint8Array, options: VerifyOptions = {}): Promise<VerificationResult> {
  const limits = { ...DEFAULT_LIMITS, ...options.limits };
  return guarded(() => verifyBundleFiles(readZipBundle(zip, limits), options));
}

/** Verify bundle files given by name (the reference's directory mode). */
export async function verifyBundleFiles(files: ReadonlyMap<string, Uint8Array>, options: VerifyOptions = {}): Promise<VerificationResult> {
  return guarded(async () => {
    const limits = { ...DEFAULT_LIMITS, ...options.limits };
    const bundle = parseBundle(files, limits);
    const crypto = options.crypto ?? webCryptoProvider;
    const support = await crypto.detect();
    if (!support.sha256) return unsupported("this browser cannot compute SHA-256 with WebCrypto");
    if (!support.ed25519 && bundle.checkpoints.length > 0) return unsupported("this browser cannot verify Ed25519 signatures with WebCrypto");
    const report = await check(bundle, crypto, options.trustedKeyHex);
    return result(report);
  });
}

async function guarded(run: () => Promise<VerificationResult> | VerificationResult): Promise<VerificationResult> {
  try {
    return await run();
  } catch (e) {
    if (e instanceof MalformedBundleError) return { status: "malformed", exitCode: 2, report: null, message: e.message };
    if (e instanceof UnsupportedBundleError) return unsupported(e.message);
    throw e; // a programming error, not a verdict about the evidence
  }
}

function unsupported(message: string): VerificationResult {
  return { status: "unsupported", exitCode: null, report: null, message };
}

/** The outcome implied by a compatibility report; used for this verifier's and the reference's reports alike. */
export function classifyReport(r: CompatReport): Exclude<VerificationStatus, "malformed" | "unsupported"> {
  if (!r.ok) return "failed";
  const matched = r.checkpoints - r.warnings.filter((w) => UNMATCHED.test(w)).length;
  if (!r.contiguous || matched < 1) return "incomplete";
  return r.key_trust === "independent" ? "independently_verified" : "integrity_verified";
}

function result(report: CompatReport): VerificationResult {
  const status = classifyReport(report);
  const f = report.first_failure;
  const message = {
    independently_verified: "The checkpoint signatures match the key you supplied; independent only if that key came from outside this service.",
    integrity_verified: "Consistent, but checked only with the key the bundle itself supplies.",
    incomplete: "Every check that ran passed, but no signed checkpoint covers the bundled events.",
    failed: f === null ? "" : f.seq === null ? `Verification failed: ${f.reason}.` : `Verification failed at seq ${f.seq}: ${f.reason}.`,
  }[status];
  return { status, exitCode: report.ok ? 0 : 1, report, message };
}

// ---- reading -------------------------------------------------------------------------------

type Bundle = { manifest: JsonObject; keys: JsonObject; events: JsonObject[]; checkpoints: JsonObject[]; files: ReadonlyMap<string, Uint8Array> };

function parseBundle(files: ReadonlyMap<string, Uint8Array>, limits: Limits): Bundle {
  for (const name of [...REQUIRED_FILES, "manifest.json"]) {
    if (!files.has(name)) throw new MalformedBundleError(`missing ${name}`);
  }
  const parse: ParseLimits = { maxDepth: limits.maxJsonDepth, maxIntegerDigits: limits.maxIntegerDigits };
  const manifest = jsonDocument(files.get("manifest.json") as Uint8Array, parse);
  const keys = jsonDocument(files.get("keys.json") as Uint8Array, parse);
  const events = jsonLines(files.get("events.jsonl") as Uint8Array, "events.jsonl", parse);
  const checkpoints = jsonLines(files.get("checkpoints.jsonl") as Uint8Array, "checkpoints.jsonl", parse);
  if (!(manifest instanceof Map) || !(keys instanceof Map)) throw new MalformedBundleError("manifest and keys must be objects");
  return { manifest, keys, events, checkpoints, files };
}

function decodeUtf8(bytes: Uint8Array, stripBom: boolean): string {
  try {
    return new TextDecoder("utf-8", { fatal: true, ignoreBOM: !stripBom }).decode(bytes);
  } catch {
    throw new MalformedBundleError("bundle is not valid UTF-8");
  }
}

/** manifest.json and keys.json: like Python's json.loads(bytes), a UTF-8 byte order mark is allowed. */
function jsonDocument(bytes: Uint8Array, limits: ParseLimits): JsonValue {
  const text = decodeUtf8(bytes, true);
  try {
    return parseJson(text, limits);
  } catch (e) {
    if (e instanceof JsonParseError) {
      throw new MalformedBundleError(`invalid JSON: ${e.message}`); // a depth limit too, as the reference
    }
    throw e;
  }
}

function jsonLines(bytes: Uint8Array, name: string, limits: ParseLimits): JsonObject[] {
  const rows: JsonObject[] = [];
  splitJsonLines(decodeUtf8(bytes, false)).forEach((line, i) => {
    if (isBlankLine(line)) return;
    let value: JsonValue;
    try {
      value = parseJson(line, limits);
    } catch (e) {
      if (!(e instanceof JsonParseError)) throw e;
      // The reference refuses the same nesting depth before parsing, also as malformed input.
      if (e.kind === "limit") throw new MalformedBundleError(`${name} line ${i + 1}: ${e.message}`);
      throw new MalformedBundleError(`${name} line ${i + 1}: invalid JSON`);
    }
    if (!(value instanceof Map)) throw new MalformedBundleError(`${name} line ${i + 1}: not an object`);
    rows.push(value);
  });
  return rows;
}

// ---- checks (same order and reasons as verify.py) -------------------------------------------

class Recorder {
  ok = true;
  firstFailure: Failure | null = null;
  readonly warnings: string[] = [];
  fail(seq: bigint | null, reason: string): void {
    this.ok = false;
    this.firstFailure ??= { seq, reason };
  }
}

async function check(b: Bundle, crypto: CryptoProvider, trustedKeyHex: string | undefined): Promise<CompatReport> {
  const rec = new Recorder();
  const declared = b.manifest.get("files");
  for (const name of REQUIRED_FILES) {
    const want = declared instanceof Map ? declared.get(name) : undefined;
    const got = await crypto.sha256Hex(copy(b.files.get(name) as Uint8Array));
    if (want !== got) rec.fail(null, `manifest hash mismatch for ${name}`);
  }
  const ledgerId = b.manifest.get("ledger_id");
  if (typeof ledgerId !== "string") throw new MalformedBundleError("manifest.ledger_id missing");
  if (hasLoneSurrogate(ledgerId)) throw new MalformedBundleError("manifest.ledger_id is not valid Unicode");
  const contiguous = truthy(b.manifest.get("contiguous") ?? false);
  const genesis = await crypto.sha256Hex(new TextEncoder().encode(GENESIS_PREFIX + ledgerId));

  const bySeq = new Map<bigint, string>();
  let prevRow: { seq: bigint; hash: string } | null = null;
  for (const row of b.events) {
    const env = row.get("envelope");
    const prev = hex32(row.get("prev_hash"));
    const claimed = hex32(row.get("event_hash"));
    const seq = env instanceof Map ? env.get("seq") : undefined;
    if (!(env instanceof Map) || typeof seq !== "bigint" || prev === null || claimed === null) {
      rec.fail(typeof seq === "bigint" ? seq : null, "malformed event row");
      continue;
    }
    if (containsFloat(env)) {
      rec.fail(seq, "float in envelope");
      continue;
    }
    if (containsNonCanonicalInteger(env)) {
      rec.fail(seq, "integer not representable in canonical JSON");
      continue;
    }
    let canon: Uint8Array<ArrayBuffer>;
    try {
      canon = canonicalBytes(env);
    } catch (e) {
      if (!(e instanceof CanonicalizationError)) throw e;
      rec.fail(seq, "string not representable in canonical JSON"); // the reference raises here instead
      continue;
    }
    const recomputed = await crypto.sha256Hex(concat(hexToBytes(prev), canon));
    if (recomputed !== claimed) rec.fail(seq, "event hash mismatch");
    if (contiguous) {
      if (prevRow === null) {
        if (seq === 1n && prev !== genesis) rec.fail(seq, "first event does not link to genesis");
      } else {
        if (seq !== prevRow.seq + 1n) rec.fail(seq, `sequence gap after ${prevRow.seq}`);
        if (prev !== prevRow.hash) rec.fail(seq, "prev_hash does not match previous event");
      }
    }
    if (bySeq.has(seq)) rec.fail(seq, "duplicate sequence number");
    bySeq.set(seq, claimed);
    prevRow = { seq, hash: claimed };
  }
  if (contiguous && b.events.length > 0 && prevRow !== null) {
    const first = b.events[0]?.get("envelope");
    if (!(first instanceof Map) || first.get("seq") !== 1n) {
      rec.warnings.push("range does not start at genesis; start anchored by prev_hash only unless a trusted checkpoint covers it");
    }
  }
  if (!contiguous) rec.warnings.push("non-contiguous export: per-event hashes verified, chain continuity not verifiable");

  const trusted = trustedKeyHex === undefined ? null : trustedKeyHex.toLowerCase();
  let maxThrough = 0n;
  const lastSeq = maxKey(bySeq);
  for (const cp of b.checkpoints) {
    const body = cp.get("body");
    const sig = cp.get("signature");
    if (!(body instanceof Map) || typeof sig !== "string") {
      rec.fail(null, "malformed checkpoint");
      continue;
    }
    const through = body.get("seq_through");
    const keyId = body.get("key_id");
    const keyEntry = typeof keyId === "string" ? b.keys.get(keyId) : undefined;
    const keyHex = keyEntry instanceof Map ? keyEntry.get("public_key") : undefined;
    if (typeof through !== "bigint" || typeof keyHex !== "string") {
      rec.fail(typeof through === "bigint" ? through : null, "checkpoint key unknown");
      continue;
    }
    if (trusted !== null && keyHex.toLowerCase() !== trusted) {
      rec.fail(through, "checkpoint key differs from trusted key");
      continue;
    }
    if (!(await signatureValid(crypto, body, keyHex, sig))) {
      rec.fail(through, "checkpoint signature invalid");
      continue;
    }
    if (body.get("ledger_id") !== ledgerId) {
      rec.fail(through, "checkpoint ledger mismatch");
      continue;
    }
    const head = hex32(body.get("head_hash"));
    if (bySeq.has(through)) {
      if (bySeq.get(through) !== head) {
        rec.fail(through, "checkpoint head does not match event hash");
        continue;
      }
    } else if (contiguous && lastSeq !== null && through > lastSeq) {
      rec.fail(through, "checkpoint covers events missing from bundle (truncated)");
      continue;
    } else {
      rec.warnings.push(`checkpoint at seq ${through} not matched to a bundled event`);
    }
    if (through > maxThrough) maxThrough = through;
  }

  let chainedUnsigned = 0;
  for (const s of bySeq.keys()) if (s > maxThrough) chainedUnsigned++;
  if (chainedUnsigned) rec.warnings.push(`${chainedUnsigned} events after the last checkpoint are chained but unsigned`);
  if (trusted === null) rec.warnings.push("public key was supplied by the bundle itself, not independently trusted");
  return {
    ok: rec.ok,
    events: b.events.length,
    checkpoints: b.checkpoints.length,
    first_failure: rec.firstFailure,
    chained_unsigned: chainedUnsigned,
    contiguous,
    key_trust: trusted === null ? "bundle_supplied" : "independent",
    warnings: rec.warnings,
  };
}

/** Ed25519 over SHA-256(JCS(body)). Anything the reference treats as a bad signature returns false. */
async function signatureValid(crypto: CryptoProvider, body: JsonObject, keyHex: string, sig: string): Promise<boolean> {
  if (!HEX64.test(keyHex) || !EVEN_HEX.test(sig)) return false;
  let digest: Uint8Array<ArrayBuffer>;
  try {
    digest = hexToBytes(await crypto.sha256Hex(canonicalBytes(body)));
  } catch (e) {
    if (e instanceof CanonicalizationError) return false;
    throw e;
  }
  try {
    return await crypto.ed25519Verify(keyHex, sig, digest);
  } catch (e) {
    if (e instanceof Error && e.name === "NotSupportedError") throw new UnsupportedBundleError("this browser cannot verify Ed25519 signatures with WebCrypto");
    if (e instanceof Error && e.name === "DataError") return false; // the 32 bytes are not a usable Ed25519 key
    throw e;
  }
}

/** The reference's `_hex32`: 64 hex digits, returned in lowercase for comparison. */
function hex32(v: JsonValue | undefined): string | null {
  return typeof v === "string" && HEX64.test(v) ? v.toLowerCase() : null;
}

/** Python truthiness of a parsed JSON value (`bool(manifest.get("contiguous", False))`). */
function truthy(v: JsonValue): boolean {
  if (v === null || v === false || v === "" || v === 0n) return false;
  if (v instanceof JsonFloat) return v.value !== 0; // NaN is truthy in Python too
  if (Array.isArray(v)) return v.length > 0;
  if (v instanceof Map) return v.size > 0;
  return true;
}

function maxKey(m: ReadonlyMap<bigint, unknown>): bigint | null {
  let best: bigint | null = null;
  for (const k of m.keys()) if (best === null || k > best) best = k;
  return best;
}

function concat(a: Uint8Array, b: Uint8Array): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(new ArrayBuffer(a.length + b.length));
  out.set(a);
  out.set(b, a.length);
  return out;
}

function copy(bytes: Uint8Array): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(new ArrayBuffer(bytes.length));
  out.set(bytes);
  return out;
}
