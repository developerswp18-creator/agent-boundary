/**
 * Types for the independent TypeScript evidence verifier (T-EV-21).
 *
 * The verifier repeats the checks of the Python reference verifier
 * (`packages/verifier/src/ab_verifier/verify.py`) in the same order, and its report has the same
 * fields as `ab-verify --json`, so both can be compared on the shared vectors in
 * `packages/verifier/tests/vectors/`. Browser-safe: no Node APIs, no network, no storage.
 */

/** A number token with a fraction or exponent, or NaN/Infinity. Python's json reads these as float. */
export class JsonFloat {
  constructor(
    readonly text: string,
    readonly value: number,
  ) {}
}

/**
 * Parsed JSON that keeps the distinctions Python's json makes: integers are exact bigints, floats
 * keep their token, objects keep the last value of a duplicated key (as Python's dict does).
 */
export type JsonValue = null | boolean | string | bigint | JsonFloat | JsonArray | JsonObject;
export type JsonArray = readonly JsonValue[];
export type JsonObject = ReadonlyMap<string, JsonValue>;

export type KeyTrust = "bundle_supplied" | "independent";

export type Failure = { readonly seq: bigint | null; readonly reason: string };

/** Same fields and meaning as the reference report printed by `ab-verify --json`. */
export type CompatReport = {
  readonly ok: boolean;
  readonly events: number;
  readonly checkpoints: number;
  readonly first_failure: Failure | null;
  readonly chained_unsigned: number;
  readonly contiguous: boolean;
  readonly key_trust: KeyTrust;
  readonly warnings: readonly string[];
};

/**
 * Overall outcome, strongest claim first.
 * - independently_verified: every check passed, a caller-supplied key matched every checkpoint key,
 *   and at least one signed checkpoint matched a bundled event of a contiguous export.
 * - integrity_verified: as above, but the public key came from the bundle itself.
 * - incomplete: every check passed, but no signed checkpoint links the bundled events
 *   (no checkpoint matched an event, or the export is not contiguous).
 * - failed: a check failed (reference exit code 1).
 * - malformed: the input is not a readable bundle (reference exit code 2).
 * - unsupported: this runtime or verifier cannot check the input (missing WebCrypto capability,
 *   unsupported archive feature, or a limit only this verifier has). Nothing is claimed about the
 *   evidence. Limits the reference shares (JSON nesting, integer digits) are malformed input.
 */
export type VerificationStatus =
  | "independently_verified"
  | "integrity_verified"
  | "incomplete"
  | "failed"
  | "malformed"
  | "unsupported";

export type VerificationResult =
  | {
      readonly status: "independently_verified" | "integrity_verified" | "incomplete" | "failed";
      readonly exitCode: 0 | 1;
      readonly report: CompatReport;
      readonly message: string;
    }
  | { readonly status: "malformed"; readonly exitCode: 2; readonly report: null; readonly message: string }
  | { readonly status: "unsupported"; readonly exitCode: null; readonly report: null; readonly message: string };

/** Resource limits. Bundles are untrusted input; every limit is enforced on actual bytes, not declared sizes. */
export type Limits = {
  /** Size of the ZIP archive itself. */
  readonly maxArchiveBytes: number;
  /** Entries in the ZIP central directory. */
  readonly maxEntries: number;
  /** Total bytes after decompression, across all entries. */
  readonly maxUncompressedBytes: number;
  /** Nesting of arrays and objects in one JSON document. */
  readonly maxJsonDepth: number;
  /** Digits in an integer token. Python's json refuses more than 4300 by default, so this matches it. */
  readonly maxIntegerDigits: number;
};

export const DEFAULT_LIMITS: Limits = {
  maxArchiveBytes: 128 * 1024 * 1024,
  maxEntries: 64,
  maxUncompressedBytes: 128 * 1024 * 1024,
  maxJsonDepth: 128,
  maxIntegerDigits: 4300,
};

export type CryptoSupport = { readonly sha256: boolean; readonly ed25519: boolean; readonly errors: readonly string[] };

/** The cryptographic operations the verifier needs. The default implementation is `@/lib/webcrypto`. */
export interface CryptoProvider {
  detect(): Promise<CryptoSupport>;
  /** Lowercase hex SHA-256. */
  sha256Hex(data: Uint8Array<ArrayBuffer>): Promise<string>;
  /** Ed25519 verification of `message`. May throw on an unusable key; the verifier treats that as an invalid signature. */
  ed25519Verify(publicKeyHex: string, signatureHex: string, message: Uint8Array<ArrayBuffer>): Promise<boolean>;
}

export type VerifyOptions = {
  /** Hex Ed25519 public key obtained independently of the bundle and of the live service. */
  readonly trustedKeyHex?: string;
  readonly crypto?: CryptoProvider;
  readonly limits?: Partial<Limits>;
};

/** The bundle could not be read (reference exit code 2). */
export class MalformedBundleError extends Error {
  override readonly name = "MalformedBundleError";
}

/** The verifier will not process this input (feature or resource limit); not a judgement of validity. */
export class UnsupportedBundleError extends Error {
  override readonly name = "UnsupportedBundleError";
}
