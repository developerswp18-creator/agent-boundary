/**
 * T-EV-21: the TypeScript evidence verifier on the shared SYNTHETIC vectors
 * (packages/verifier/tests/vectors/cases.json) and its agreement with the Python reference.
 *
 * The expected outcomes in SPEC are written from the evidence specification (ADR 0004 and the
 * evidence-vault design, section 6: checks, failure reasons, exit codes, attack matrix), not
 * copied from either implementation. The agreement block runs the real Python verifier
 * (run_reference.py) on the same bytes and compares every report field.
 */
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { Inflate, deflateSync, zipSync } from "fflate";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { CanonicalizationError, canonicalInteger, canonicalText } from "@/features/evidence/verify/canonical";
import { NOT_CHECKED, OUTCOMES, exitCodeLabel, keyErrorMessage, notCheckedDetail, unsignedTailNote } from "@/features/evidence/verify/outcomes";
import { JsonParseError, isBlankLine, parseJson, splitJsonLines } from "@/features/evidence/verify/strictJson";
import { JsonFloat, type CompatReport, type CryptoProvider, type JsonValue, type VerificationResult } from "@/features/evidence/verify/types";
import { classifyReport, verifyBundleFiles, verifyZipBundle, webCryptoProvider } from "@/features/evidence/verify/verifyBundle";
import { IDLE_LIMIT, crc32 } from "@/features/evidence/verify/zip";
import { sha256Hex } from "@/lib/webcrypto";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../../../..");
const VECTORS = join(ROOT, "packages/verifier/tests/vectors");

type FileSpec = { text: string } | { base64: string };
type Case = {
  id: string;
  description: string;
  trusted_key: string | null;
  bundle: { kind: "zip"; base64: string } | { kind: "files"; files: Record<string, FileSpec> };
};
const DOC = JSON.parse(readFileSync(join(VECTORS, "cases.json"), "utf8")) as { cases: Case[] };
const CASES = DOC.cases;
const byId = (id: string): Case => CASES.find((c) => c.id === id) as Case;

const toBytes = (s: FileSpec): Uint8Array => ("text" in s ? new TextEncoder().encode(s.text) : new Uint8Array(Buffer.from(s.base64, "base64")));

function input(c: Case): Uint8Array | Map<string, Uint8Array> {
  if (c.bundle.kind === "zip") return toBytes({ base64: c.bundle.base64 });
  return new Map(Object.entries(c.bundle.files).map(([name, spec]) => [name, toBytes(spec)]));
}

async function runTs(c: Case, extra: { crypto?: CryptoProvider; limits?: Record<string, number> } = {}): Promise<VerificationResult> {
  const options = { ...extra, ...(c.trusted_key === null ? {} : { trustedKeyHex: c.trusted_key }) };
  const data = input(c);
  return data instanceof Map ? verifyBundleFiles(data, options) : verifyZipBundle(data, options);
}

type Ok = { exit: 0; status: "independently_verified" | "integrity_verified" | "incomplete"; unsigned?: number };
type Fail = { exit: 1; seq: bigint | null; reason: string };
type Bad = { exit: 2; message: string };
type Unsupported = { exit: null; message: RegExp };
type Expected = Ok | Fail | Bad | Unsupported;

const ok = (status: Ok["status"], unsigned = 0): Ok => ({ exit: 0, status, unsigned });
const fail = (seq: number | bigint | null, reason: string): Fail => ({ exit: 1, seq: seq === null ? null : BigInt(seq), reason });
const bad = (message: string): Bad => ({ exit: 2, message });
const NOT_REPRESENTABLE = "integer not representable in canonical JSON";

/** What each vector must produce, from the specification (attack matrix and check list). */
const SPEC: Record<string, Expected> = {
  "valid-full-trusted": ok("independently_verified"),
  "valid-full-untrusted": ok("integrity_verified"),
  "valid-full-zip-deflated": ok("independently_verified"),
  "valid-unsigned-tail": ok("independently_verified", 2),
  "valid-trusted-key-uppercase": ok("independently_verified"),
  "no-checkpoints-trusted": ok("incomplete", 3),
  "trusted-key-mismatch": fail(4, "checkpoint key differs from trusted key"),
  "resigned-by-other-key": fail(4, "checkpoint key differs from trusted key"),
  "declared-key-swapped": fail(4, "checkpoint signature invalid"),
  "signature-altered": fail(4, "checkpoint signature invalid"),
  "signature-not-hex": fail(4, "checkpoint signature invalid"),
  "tamper-payload": fail(5, "event hash mismatch"),
  "tamper-payload-rehashed": fail(6, "prev_hash does not match previous event"),
  "tamper-manifest-updated": fail(5, "event hash mismatch"),
  "deleted-event": fail(5, "sequence gap after 3"),
  "inserted-forged-event": fail(4, "event hash mismatch"),
  "reordered-events": fail(4, "sequence gap after 2"),
  "truncated-before-checkpoint": fail(8, "checkpoint covers events missing from bundle (truncated)"),
  "truncated-after-checkpoint": ok("independently_verified"), // documented limit: undetectable
  "first-event-not-genesis": fail(1, "first event does not link to genesis"),
  "range-export-from-seq-3": ok("independently_verified"),
  "duplicate-sequence": fail(3, "duplicate sequence number"),
  "non-contiguous-export": ok("incomplete"),
  "non-contiguous-with-matching-checkpoint": ok("incomplete"),
  "manifest-hash-mismatch": fail(null, "manifest hash mismatch for events.jsonl"),
  "manifest-missing-keys-hash": fail(null, "manifest hash mismatch for keys.json"),
  "manifest-hash-uppercase": fail(null, "manifest hash mismatch for events.jsonl"),
  "manifest-files-not-object": fail(null, "manifest hash mismatch for events.jsonl"),
  "manifest-with-bom": ok("independently_verified"),
  "missing-events-file": bad("missing events.jsonl"),
  "missing-manifest": bad("missing manifest.json"),
  "manifest-not-object": bad("manifest and keys must be objects"),
  "manifest-ledger-id-missing": bad("manifest.ledger_id missing"),
  "contiguous-flag-truthy-string": ok("independently_verified"),
  "contiguous-flag-empty-list": ok("incomplete"),
  "events-invalid-json": bad("events.jsonl line 3: invalid JSON"),
  "events-line-not-object": bad("events.jsonl line 2: not an object"),
  "events-invalid-utf8": bad("bundle is not valid UTF-8"),
  "events-with-bom": bad("events.jsonl line 1: invalid JSON"),
  "events-crlf-and-blank-lines": ok("independently_verified"),
  "event-row-missing-hash": fail(5, "malformed event row"),
  "event-prev-hash-short": fail(5, "malformed event row"),
  "checkpoint-missing-signature": fail(null, "malformed checkpoint"),
  "checkpoint-unknown-key-id": fail(4, "checkpoint key unknown"),
  "checkpoint-ledger-mismatch": fail(4, "checkpoint ledger mismatch"),
  "checkpoint-head-mismatch": fail(4, "checkpoint head does not match event hash"),
  "float-fraction": fail(4, "float in envelope"),
  "float-integer-valued": fail(4, "float in envelope"),
  "float-nan-token": fail(4, "float in envelope"),
  "float-exponent": fail(4, "float in envelope"),
  "int-2-pow-53": ok("independently_verified"),
  "int-2-pow-53-plus-1": fail(4, NOT_REPRESENTABLE),
  "int-2-pow-53-plus-2": ok("independently_verified"),
  "int-minus-2-pow-53-minus-1": fail(4, NOT_REPRESENTABLE),
  "int-2-pow-63": fail(4, NOT_REPRESENTABLE),
  "int-10-pow-21": ok("independently_verified"),
  "int-10-pow-30": fail(4, NOT_REPRESENTABLE),
  "int-4301-digits": bad("events.jsonl line 4: invalid JSON"),
  "int-negative-zero": ok("independently_verified"),
  "checkpoint-seq-through-not-representable": fail(2n ** 53n + 1n, "checkpoint signature invalid"),
  "checkpoint-body-floats": ok("independently_verified"),
  "unicode-and-key-order": ok("independently_verified"),
  "unicode-line-separator": ok("independently_verified"),
  "lone-surrogate": fail(4, "string not representable in canonical JSON"),
  "duplicate-json-keys": ok("independently_verified"),
  "bool-as-seq": fail(null, "malformed event row"),
  "nesting-50": ok("independently_verified"),
  "nesting-5000": bad("events.jsonl line 4: nesting deeper than 128 levels"),
  "nesting-128-levels": ok("independently_verified"),
  "nesting-129-levels": bad("events.jsonl line 4: nesting deeper than 128 levels"),
  "ledger-id-lone-surrogate": bad("manifest.ledger_id is not valid Unicode"),
  "checkpoint-seq-through-bool": fail(null, "checkpoint key unknown"),
  "keys-entry-not-object": fail(4, "checkpoint key unknown"),
  "first-envelope-not-object": fail(null, "malformed event row"),
  "zip-stored": ok("independently_verified"),
  "zip-extra-entry": ok("independently_verified"),
  "zip-nested-path": bad("unexpected entry 'dir/events.jsonl'"),
  "zip-directory-entry": bad("unexpected entry 'sub/'"),
  "zip-duplicate-entry": bad("duplicate entry 'events.jsonl'"),
  "zip-bad-crc": bad("cannot read bundle: Bad CRC-32 for file 'events.jsonl'"),
  "zip-not-an-archive": bad("cannot read bundle: not a zip archive"),
  "zip-bzip2": { exit: null, message: /compression method 12/ },
};

/**
 * Intentional, documented differences from the reference (packages/verifier/tests/vectors/README.md).
 * Each one is asserted exactly, so a change on either side is noticed.
 */
const DISCREPANCIES: Record<string, { python: { exit: number; exception?: string }; why: string }> = {
  "zip-bzip2": { python: { exit: 0 }, why: "the browser verifier supports stored and deflate entries only" },
};

describe("shared vectors: TypeScript verifier against the specification", () => {
  it("has a specification entry for every vector and no stale entries", () => {
    expect(CASES.map((c) => c.id).sort()).toEqual(Object.keys(SPEC).sort());
  });

  it.each(CASES.map((c) => [c.id, c] as const))("%s", async (_id, c) => {
    const want = SPEC[c.id] as Expected;
    const got = await runTs(c);
    expect(got.exitCode).toBe(want.exit);
    if (want.exit === 0) {
      expect(got.status).toBe(want.status);
      expect(got.report?.ok).toBe(true);
      expect(got.report?.chained_unsigned).toBe(want.unsigned);
    } else if (want.exit === 1) {
      expect(got.status).toBe("failed");
      expect(got.report?.first_failure).toEqual({ seq: want.seq, reason: want.reason });
    } else if (want.exit === 2) {
      expect(got.status).toBe("malformed");
      expect(got.message).toBe(want.message);
    } else {
      expect(got.status).toBe("unsupported");
      expect(got.message).toMatch(want.message);
    }
  });

  it("never claims independent verification without a supplied key", async () => {
    for (const c of CASES.filter((x) => x.trusted_key === null)) expect((await runTs(c)).status).not.toBe("independently_verified");
  });
});

// ---- agreement with the Python reference --------------------------------------------------------

function findPython(): string | null {
  if (process.env.AB_VERIFIER_PYTHON) return process.env.AB_VERIFIER_PYTHON;
  for (const p of [join(ROOT, ".venv", "Scripts", "python.exe"), join(ROOT, ".venv", "bin", "python")]) if (existsSync(p)) return p;
  return null;
}
const PYTHON = findPython();
const REQUIRE_AGREEMENT = process.env.AB_REQUIRE_AGREEMENT === "1";

type PyResult = { id: string; exit_code: number; report: CompatReport | null; stderr: string; exception: string | null };

const field = (m: JsonValue | undefined, k: string): JsonValue | undefined => (m instanceof Map ? m.get(k) : undefined);

/** Read the reference output with the strict parser, so large sequence numbers stay exact. */
function toPyResult(v: JsonValue): PyResult {
  const r = field(v, "report");
  const ff = field(r, "first_failure");
  const report: CompatReport | null =
    r instanceof Map
      ? {
          ok: field(r, "ok") === true,
          events: Number(field(r, "events")),
          checkpoints: Number(field(r, "checkpoints")),
          first_failure: ff instanceof Map ? { seq: (field(ff, "seq") ?? null) as bigint | null, reason: String(field(ff, "reason")) } : null,
          chained_unsigned: Number(field(r, "chained_unsigned")),
          contiguous: field(r, "contiguous") === true,
          key_trust: field(r, "key_trust") as CompatReport["key_trust"],
          warnings: (field(r, "warnings") as string[]).slice(),
        }
      : null;
  const exc = field(v, "exception");
  return { id: String(field(v, "id")), exit_code: Number(field(v, "exit_code")), report, stderr: String(field(v, "stderr")), exception: typeof exc === "string" ? exc : null };
}

/** Malformed-input messages agree on category; library-specific detail after these prefixes differs. */
function category(message: string): string {
  const m = message.replace(/^error: /, "");
  for (const prefix of ["cannot read bundle:", "invalid JSON:"]) if (m.startsWith(prefix)) return prefix;
  return m;
}

describe.skipIf(PYTHON === null && !REQUIRE_AGREEMENT)("shared vectors: agreement with the Python reference verifier", () => {
  let reference = new Map<string, PyResult>();

  beforeAll(() => {
    if (PYTHON === null) throw new Error("AB_REQUIRE_AGREEMENT=1 but no Python with ab_verifier was found (set AB_VERIFIER_PYTHON)");
    const env: NodeJS.ProcessEnv = { ...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONIOENCODING: "utf-8" };
    delete env.PYTHONINTMAXSTRDIGITS;
    const run = spawnSync(PYTHON, [join(VECTORS, "run_reference.py")], { encoding: "utf8", env, maxBuffer: 64 * 1024 * 1024, timeout: 120_000 });
    if (run.status !== 0) throw new Error(`run_reference.py failed (${run.status}): ${run.stderr}`);
    const parsed = parseJson(run.stdout, { maxDepth: 16, maxIntegerDigits: 4300 });
    reference = new Map((parsed as JsonValue[]).map((v) => toPyResult(v)).map((r) => [r.id, r]));
  }, 120_000);

  it("ran the reference on every vector", () => {
    expect([...reference.keys()].sort()).toEqual(CASES.map((c) => c.id).sort());
  });

  it.each(CASES.filter((c) => !(c.id in DISCREPANCIES)).map((c) => [c.id, c] as const))("%s: same result as the reference", async (_id, c) => {
    const py = reference.get(c.id) as PyResult;
    const ts = await runTs(c);
    expect(py.exception).toBeNull();
    expect(ts.exitCode).toBe(py.exit_code);
    if (py.report !== null && ts.report !== null) {
      expect(ts.report).toEqual(py.report);
      expect(classifyReport(py.report)).toBe(ts.status);
    } else {
      expect(ts.report).toBeNull();
      expect(category(ts.message)).toBe(category(py.stderr));
    }
  });

  it.each(Object.entries(DISCREPANCIES))("%s: documented difference is still exactly as documented", async (id, d) => {
    const py = reference.get(id) as PyResult;
    expect({ exit: py.exit_code, ...(py.exception ? { exception: py.exception } : {}) }).toEqual(d.python);
    expect((await runTs(byId(id))).exitCode).toBe((SPEC[id] as Expected).exit);
  });
});
// ---- focused unit tests ----------------------------------------------------------------------

const fromBits = (hex: string): number => new DataView(new Uint8Array(Buffer.from(hex, "hex")).buffer).getFloat64(0);
const limits = { maxDepth: 128, maxIntegerDigits: 4300 };

describe("canonical JSON (RFC 8785)", () => {
  // RFC 8785 Appendix B: IEEE 754 bit patterns and their canonical text.
  it.each([
    ["0000000000000000", "0"], ["8000000000000000", "0"], ["0000000000000001", "5e-324"], ["8000000000000001", "-5e-324"],
    ["7fefffffffffffff", "1.7976931348623157e+308"], ["ffefffffffffffff", "-1.7976931348623157e+308"],
    ["4340000000000000", "9007199254740992"], ["c340000000000000", "-9007199254740992"], ["4430000000000000", "295147905179352830000"],
    ["44b52d02c7e14af5", "9.999999999999997e+22"], ["44b52d02c7e14af6", "1e+23"], ["44b52d02c7e14af7", "1.0000000000000001e+23"],
    ["444b1ae4d6e2ef4e", "999999999999999700000"], ["444b1ae4d6e2ef4f", "999999999999999900000"], ["444b1ae4d6e2ef50", "1e+21"],
    ["3eb0c6f7a0b5ed8c", "9.999999999999997e-7"], ["3eb0c6f7a0b5ed8d", "0.000001"], ["41b3de4355555553", "333333333.3333332"],
    ["41b3de4355555554", "333333333.33333325"], ["41b3de4355555555", "333333333.3333333"], ["41b3de4355555556", "333333333.3333334"],
    ["41b3de4355555557", "333333333.33333343"], ["becbf647612f3696", "-0.0000033333333333333333"], ["43143ff3c1cb0959", "1424953923781206.2"],
  ])("number %s is %s", (bits, text) => {
    expect(canonicalText(new JsonFloat("x", fromBits(bits)))).toBe(text);
  });

  it("refuses NaN and Infinity", () => {
    for (const v of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]) expect(() => canonicalText(new JsonFloat("x", v))).toThrow(CanonicalizationError);
  });

  it("writes integers exactly or refuses them, never rounding", () => {
    expect(canonicalInteger(2n ** 53n)).toBe("9007199254740992");
    expect(canonicalInteger(2n ** 53n + 2n)).toBe("9007199254740994");
    expect(canonicalInteger(10n ** 21n)).toBe("1e+21");
    expect(canonicalInteger(2n ** 1023n)).toBe(String(2 ** 1023));
    for (const v of [2n ** 53n + 1n, -(2n ** 53n) - 1n, 2n ** 63n, 10n ** 30n, 10n ** 400n]) expect(() => canonicalInteger(v)).toThrow(CanonicalizationError);
  });

  it("orders keys by UTF-16 code units and escapes strings as RFC 8785 requires", () => {
    const obj = parseJson('{"\\u20ac":1,"\\r":2,"\\ufb33":3,"1":4,"\\ud83d\\ude00":5,"\\u0080":6,"\\u00f6":7}', limits);
    expect(canonicalText(obj)).toBe('{"\\r":2,"1":4,"\u0080":6,"\u00f6":7,"\u20ac":1,"\ud83d\ude00":5,"\ufb33":3}');
    expect(canonicalText(parseJson('{"b":[true,false,null,1,-2,0],"a":"\\u000f\\n\\"\\\\\\/\\u007f"}', limits))).toBe('{"a":"\\u000f\\n\\"\\\\/\u007f","b":[true,false,null,1,-2,0]}');
  });

  it("refuses lone surrogates", () => {
    expect(() => canonicalText("\ud800")).toThrow(CanonicalizationError);
    expect(() => canonicalText(new Map([["\udc00", null]]))).toThrow(CanonicalizationError);
  });
});

describe("strict JSON parsing", () => {
  it("keeps integers exact and floats recognisable", () => {
    expect(parseJson("9007199254740993", limits)).toBe(9007199254740993n);
    expect(parseJson("-0", limits)).toBe(0n);
    const f = parseJson("1.0", limits);
    expect(f).toBeInstanceOf(JsonFloat);
    expect((f as JsonFloat).text).toBe("1.0");
    expect(parseJson("NaN", limits)).toBeInstanceOf(JsonFloat);
    expect((parseJson("-Infinity", limits) as JsonFloat).value).toBe(Number.NEGATIVE_INFINITY);
  });

  it("keeps the last value of a repeated key, as Python does", () => {
    expect(parseJson('{"a":1,"b":2,"a":3}', limits)).toEqual(new Map([["a", 3n], ["b", 2n]]));
  });

  it.each(["01", "1.", ".5", "+1", "[1,]", '{"a":1,}', "{'a':1}", '"\\x"', '"a\u0001"', "nul", "1 2", "", "[1"])("rejects %j", (text) => {
    expect(() => parseJson(text, limits)).toThrow(JsonParseError);
  });

  it("limits integer digits like Python and nesting by configuration", () => {
    expect(parseJson("9".repeat(4300), limits)).toBe(BigInt("9".repeat(4300)));
    expect(() => parseJson("9".repeat(4301), limits)).toThrow(expect.objectContaining({ kind: "syntax" }));
    expect(() => parseJson("[".repeat(129) + "]".repeat(129), limits)).toThrow(expect.objectContaining({ kind: "limit" }));
    expect(parseJson("[".repeat(128) + "]".repeat(128), limits)).toBeTruthy();
  });

  it("keeps an escaped lone surrogate and joins an escaped pair", () => {
    expect(parseJson('"\\ud800"', limits)).toBe("\ud800");
    expect(parseJson('"\\ud83d\\ude00"', limits)).toBe("\u{1f600}");
  });

  it("splits lines where Python does, except inside-string separators", () => {
    expect(splitJsonLines("a\r\nb\rc\n")).toEqual(["a", "b", "c"]);
    expect(splitJsonLines("a\n\nb")).toEqual(["a", "", "b"]);
    expect(splitJsonLines("\n")).toEqual([""]);
    expect(splitJsonLines('{"s":"x\u2028y\u2029z\u0085"}')).toHaveLength(1);
    expect(isBlankLine(" \u00a0\t")).toBe(true);
    expect(isBlankLine("\ufeff")).toBe(false);
  });
});

/** Change the uncompressed size recorded for entry `name` in its central and local headers. */
function patchSize(zip: Uint8Array, name: string, size: number): Uint8Array {
  const z = zip.slice();
  const v = new DataView(z.buffer);
  const want = new TextEncoder().encode(name);
  const named = (at: number) => want.every((b, j) => z[at + j] === b);
  let patched = 0;
  for (let i = 0; i + 46 <= z.length; i++) {
    if (v.getUint32(i, true) === 0x02014b50 && v.getUint16(i + 28, true) === want.length && named(i + 46)) (v.setUint32(i + 24, size, true), patched++);
    if (v.getUint32(i, true) === 0x04034b50 && v.getUint16(i + 26, true) === want.length && named(i + 30)) (v.setUint32(i + 22, size, true), patched++);
  }
  if (patched !== 2) throw new Error(`expected to patch 2 headers for ${name}, patched ${patched}`);
  return z;
}

function filesOf(c: Case): Record<string, Uint8Array> {
  return Object.fromEntries(input(c) as Map<string, Uint8Array>);
}

describe("untrusted archive handling", () => {
  const valid = byId("valid-full-trusted");
  const key = valid.trusted_key as string;

  // Building the 64 MiB bomb at level 9 is test setup that alone can exceed the 5 s default on a busy
  // machine; the assertions, not the time limit, prove that the verifier stops at the declared size.
  it("stops a deflate bomb at the declared size instead of inflating it", { timeout: 60_000 }, async () => {
    const bomb = zipSync({ ...filesOf(valid), "events.jsonl": new Uint8Array(64 * 1024 * 1024) }, { level: 9 });
    const r = await verifyZipBundle(patchSize(bomb, "events.jsonl", 1024), { trustedKeyHex: key });
    expect(r.status).toBe("malformed");
    expect(r.message).toMatch(/larger than declared/);
  });

  it("enforces entry, archive and expansion limits on the real archive", async () => {
    const zip = zipSync(filesOf(valid));
    expect((await verifyZipBundle(zip, { limits: { maxEntries: 3 } })).message).toMatch(/more than 3 entries/);
    expect((await verifyZipBundle(zip, { limits: { maxArchiveBytes: 100 } })).message).toMatch(/larger than 100 bytes/);
    expect((await verifyZipBundle(zip, { limits: { maxUncompressedBytes: 1000 } })).message).toMatch(/expands beyond 1000 bytes/);
    for (const l of [{ maxEntries: 3 }, { maxArchiveBytes: 100 }, { maxUncompressedBytes: 1000 }]) expect((await verifyZipBundle(zip, { limits: l })).status).toBe("unsupported");
  });

  it("rejects truncated archives and encrypted or lying entries", async () => {
    const zip = zipSync(filesOf(valid), { level: 0 });
    expect((await verifyZipBundle(zip.subarray(0, zip.length - 10))).status).toBe("malformed");
    const encrypted = zip.slice();
    const v = new DataView(encrypted.buffer);
    for (let i = 0; i + 4 <= encrypted.length; i++) if (v.getUint32(i, true) === 0x02014b50) v.setUint16(i + 8, v.getUint16(i + 8, true) | 1, true);
    expect((await verifyZipBundle(encrypted)).status).toBe("unsupported");
    expect((await verifyZipBundle(patchSize(zipSync(filesOf(valid)), "keys.json", 999_999))).message).toMatch(/shorter than declared/);
    expect((await verifyZipBundle(patchSize(zipSync(filesOf(valid), { level: 0 }), "keys.json", 999_999))).message).toMatch(/inconsistent sizes/);
  });

  it("reads exporter-style deflate archives", async () => {
    expect((await verifyZipBundle(zipSync(filesOf(valid), { level: 6 }), { trustedKeyHex: key })).status).toBe("independently_verified");
  });
});

describe("runtime capabilities, privacy and immutability", () => {
  const valid = byId("valid-full-trusted");
  afterEach(() => vi.restoreAllMocks());

  const without = (support: { sha256: boolean; ed25519: boolean }): CryptoProvider => ({ ...webCryptoProvider, detect: async () => ({ ...support, errors: [] }) });

  it("reports missing WebCrypto capabilities as unsupported, never as a verdict", async () => {
    expect((await runTs(valid, { crypto: without({ sha256: true, ed25519: false }) })).status).toBe("unsupported");
    expect((await runTs(valid, { crypto: without({ sha256: false, ed25519: true }) })).status).toBe("unsupported");
    expect((await runTs(byId("no-checkpoints-trusted"), { crypto: without({ sha256: true, ed25519: false }) })).status).toBe("incomplete");
  });

  it("makes no network request and leaves the input bytes unchanged", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const zip = zipSync(filesOf(valid));
    const before = await sha256Hex(zip.slice());
    expect((await verifyZipBundle(zip, { trustedKeyHex: valid.trusted_key as string })).status).toBe("independently_verified");
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(await sha256Hex(zip.slice())).toBe(before);
  });

  it("does not use Node-only APIs in the verifier sources", () => {
    const dir = resolve(dirname(fileURLToPath(import.meta.url)), "../../src/features/evidence/verify");
    for (const f of readdirSync(dir)) expect(readFileSync(join(dir, f), "utf8")).not.toMatch(/from "node:|require\(|\bBuffer\b|\bprocess\.|fetch\(/);
  });
});

// ---- outcome labels shown by the browser verification page (T-EV-22) ---------------------------

describe("outcome labels", () => {
  it("gives every state its own label", () => {
    expect(Object.fromEntries(Object.entries(OUTCOMES).map(([status, o]) => [status, o.title]))).toEqual({
      independently_verified: "Independently verified",
      integrity_verified: "Integrity passed but independently untrusted",
      incomplete: "Incomplete verification",
      failed: "Verification failed",
      malformed: "Malformed evidence",
      unsupported: "Unsupported verification",
    });
    expect(NOT_CHECKED.title).toBe("Not checked");
    const titles = [...Object.values(OUTCOMES), NOT_CHECKED].map((o) => o.title);
    expect(new Set(titles).size).toBe(titles.length);
  });

  it("labels a report Independently verified only when it meets every condition for that claim", () => {
    let independent = 0;
    for (const ok of [true, false])
      for (const contiguous of [true, false])
        for (const key_trust of ["independent", "bundle_supplied"] as const)
          for (const checkpoints of [0, 1, 2])
            for (let unmatched = 0; unmatched <= checkpoints; unmatched++) {
              const warnings = Array.from({ length: unmatched }, (_, i) => `checkpoint at seq ${i + 1} not matched to a bundled event`);
              const report: CompatReport = { ok, events: 3, checkpoints, first_failure: ok ? null : { seq: 2n, reason: "event hash mismatch" }, chained_unsigned: 0, contiguous, key_trust, warnings };
              const claim = OUTCOMES[classifyReport(report)].title === "Independently verified";
              const meets = ok && contiguous && key_trust === "independent" && checkpoints - unmatched >= 1;
              expect(claim, JSON.stringify({ ok, contiguous, key_trust, checkpoints, unmatched })).toBe(meets);
              if (claim) independent++;
            }
    expect(independent).toBe(3); // 1 of 1 matched, and 1 or 2 of 2 matched
  });

  it("does not describe exit code 0 as independent verification", () => {
    expect([0, 1, 2, null].map((c) => exitCodeLabel(c as 0 | 1 | 2 | null))).toEqual(["0 (no check failed)", "1 (verification failed)", "2 (malformed input)", "none (not checked)"]);
  });

  it("notes the unsigned tail under any passing result, with exact counts", () => {
    const base: CompatReport = { ok: true, events: 5, checkpoints: 1, first_failure: null, chained_unsigned: 2, contiguous: true, key_trust: "independent", warnings: [] };
    const bundleKey: CompatReport = { ...base, key_trust: "bundle_supplied" };
    expect(unsignedTailNote({ ...base, chained_unsigned: 0 })).toBeNull();
    expect(unsignedTailNote({ ...base, ok: false, first_failure: { seq: 2n, reason: "event hash mismatch" } })).toBeNull();
    const two = "The last 2 of 5 events are hash-chained but not covered by any signed checkpoint. Anyone holding this bundle could have changed or added them without the signing key.";
    expect([classifyReport(base), unsignedTailNote(base)]).toEqual(["independently_verified", two]);
    expect([classifyReport(bundleKey), unsignedTailNote(bundleKey)]).toEqual(["integrity_verified", two]);
    expect(unsignedTailNote({ ...base, chained_unsigned: 1 })).toBe(
      "The last 1 of 5 events is hash-chained but not covered by any signed checkpoint. Anyone holding this bundle could have changed or added it without the signing key.",
    );
  });

  it("says a supplied key is independent only if it came from outside this service", () => {
    const text = OUTCOMES.independently_verified.detail;
    expect(text).toContain("matches the key you supplied");
    expect(text).toContain("independent only if you got that key from outside this service");
    expect(text).toContain('copied it from this service (the Evidence page or GET /v1/evidence/status) or from the bundle, this result shows no more than "Integrity passed"');
    expect(OUTCOMES.failed.detail).not.toContain("you supplied");
  });

  it("never tells the user to press Verify while it cannot run, and explains a bad key", () => {
    const reasons = ["ready", "pending", "invalid_key", "unavailable"] as const;
    const details = reasons.map(notCheckedDetail);
    expect(new Set(details).size).toBe(reasons.length);
    expect(details.filter((d) => d.includes("Select Verify"))).toEqual([notCheckedDetail("ready")]);
    expect(keyErrorMessage("0xabc")).toBe("Enter exactly 64 hex characters (0-9, a-f) without 0x or spaces. You entered 5.");
  });
});

// ---- deflate stream completion (bounded work, fflate decides completion) ------------------------

type RawEntry = { name: string; method: 0 | 8; data: Uint8Array; crc: number; usize: number };

/** A minimal ZIP writer, so a test can place exact compressed bytes in an entry. */
function buildZip(entries: RawEntry[]): Uint8Array {
  const enc = new TextEncoder();
  const parts: Uint8Array[] = [];
  const central: Uint8Array[] = [];
  let offset = 0;
  for (const e of entries) {
    const name = enc.encode(e.name);
    const local = new Uint8Array(30 + name.length);
    const lv = new DataView(local.buffer);
    lv.setUint32(0, 0x04034b50, true);
    lv.setUint16(4, 20, true);
    lv.setUint16(8, e.method, true);
    lv.setUint32(14, e.crc, true);
    lv.setUint32(18, e.data.length, true);
    lv.setUint32(22, e.usize, true);
    lv.setUint16(26, name.length, true);
    local.set(name, 30);
    const cd = new Uint8Array(46 + name.length);
    const cv = new DataView(cd.buffer);
    cv.setUint32(0, 0x02014b50, true);
    cv.setUint16(4, 20, true);
    cv.setUint16(6, 20, true);
    cv.setUint16(10, e.method, true);
    cv.setUint32(16, e.crc, true);
    cv.setUint32(20, e.data.length, true);
    cv.setUint32(24, e.usize, true);
    cv.setUint16(28, name.length, true);
    cv.setUint32(42, offset, true);
    cd.set(name, 46);
    parts.push(local, e.data);
    central.push(cd);
    offset += local.length + e.data.length;
  }
  const cdSize = central.reduce((n, c) => n + c.length, 0);
  const end = new Uint8Array(22);
  const ev = new DataView(end.buffer);
  ev.setUint32(0, 0x06054b50, true);
  ev.setUint16(8, entries.length, true);
  ev.setUint16(10, entries.length, true);
  ev.setUint32(12, cdSize, true);
  ev.setUint32(16, offset, true);
  const all = [...parts, ...central, end];
  const out = new Uint8Array(all.reduce((n, a) => n + a.length, 0));
  let at = 0;
  for (const a of all) (out.set(a, at), (at += a.length));
  return out;
}

describe("deflate stream completion", () => {
  const valid = byId("valid-full-trusted");
  const key = valid.trusted_key as string;
  const files = filesOf(valid);
  const events = files["events.jsonl"] as Uint8Array;
  const stored = (name: string, data: Uint8Array): RawEntry => ({ name, method: 0, data, crc: crc32(data), usize: data.length });
  const withEvents = (data: Uint8Array, usize = events.length): Uint8Array =>
    buildZip(Object.entries(files).map(([n, d]) => (n === "events.jsonl" ? { name: n, method: 8, data, crc: crc32(events), usize } : stored(n, d))));
  const join = (...a: Uint8Array[]): Uint8Array => {
    const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0));
    let i = 0;
    for (const x of a) (o.set(x, i), (i += x.length));
    return o;
  };
  /** Empty stored deflate blocks (BFINAL 0, BTYPE 00, LEN 0, NLEN 0xffff): valid and output nothing. */
  const emptyBlocks = (n: number): Uint8Array => new Uint8Array(5 * n).map((_, i) => (i % 5 >= 3 ? 0xff : 0));
  const pushedBytes = (spy: { mock: { calls: [Uint8Array, boolean?][] } }): number => spy.mock.calls.reduce((n, [c]) => n + c.length, 0);
  const deflated = deflateSync(events);
  const junk = new Uint8Array(4 * 1024 * 1024);
  afterEach(() => vi.restoreAllMocks());

  it("ignores data after a complete stream, as Python's zipfile does, and stops feeding it", async () => {
    const spy = vi.spyOn(Inflate.prototype, "push");
    expect((await verifyZipBundle(withEvents(join(deflated, junk)), { trustedKeyHex: key })).status).toBe("independently_verified");
    expect(pushedBytes(spy)).toBeLessThanOrEqual(deflated.length + IDLE_LIMIT + 3 * 4096);
  });

  it("reports a stream that ends before the declared size as malformed, also with bounded input", async () => {
    const spy = vi.spyOn(Inflate.prototype, "push");
    const r = await verifyZipBundle(withEvents(join(deflated, junk), events.length + 100));
    expect([r.status, r.message]).toEqual(["malformed", "cannot read bundle: entry 'events.jsonl' is shorter than declared"]);
    expect(pushedBytes(spy)).toBeLessThanOrEqual(deflated.length + IDLE_LIMIT + 3 * 4096);
  });

  it("accepts valid deflate data that produces no output for a while", async () => {
    const r = await verifyZipBundle(withEvents(join(emptyBlocks(4000), deflated)), { trustedKeyHex: key });
    expect(r.status).toBe("independently_verified");
  });

  it("reports more than IDLE_LIMIT bytes without output as unsupported, not as a verdict", async () => {
    const r = await verifyZipBundle(withEvents(join(emptyBlocks(Math.ceil((IDLE_LIMIT + 32768) / 5)), deflated)), { trustedKeyHex: key });
    expect([r.status, r.message]).toEqual(["unsupported", `entry 'events.jsonl' has more than ${IDLE_LIMIT} bytes of deflate data without output`]);
  });

  it("reports a truncated stream as malformed", async () => {
    const r = await verifyZipBundle(withEvents(deflated.subarray(0, deflated.length - 2)), { trustedKeyHex: key });
    expect(r.status).toBe("malformed");
  });
});
