/**
 * RFC 8785 (JCS) canonical JSON for parsed evidence, byte-compatible with the `jcs` 0.3.0 library
 * used by the service (`evidence/canonical.py`) and the Python reference verifier.
 *
 * - Object keys are sorted by UTF-16 code units; strings use the JSON.stringify escaping that
 *   RFC 8785 section 3.2.2.2 prescribes. A lone surrogate cannot be encoded and is refused.
 * - Numbers use the ECMAScript Number-to-String algorithm. An integer is accepted only if it is
 *   exactly an IEEE 754 double whose canonical text reads back as the same integer; others are
 *   refused, never rounded (RFC 8785 section 3.1). NaN and Infinity are refused.
 */
import { JsonFloat, type JsonValue } from "./types";

export class CanonicalizationError extends Error {
  override readonly name = "CanonicalizationError";
}

const EXACT_INT_LIMIT = 2n ** 53n;
const encoder = new TextEncoder();

/** Canonical UTF-8 bytes of `value`. Throws `CanonicalizationError`. */
export function canonicalBytes(value: JsonValue): Uint8Array<ArrayBuffer> {
  return encoder.encode(canonicalText(value));
}

export function canonicalText(value: JsonValue): string {
  if (value === null) return "null";
  if (value === true) return "true";
  if (value === false) return "false";
  if (typeof value === "string") return canonicalString(value);
  if (typeof value === "bigint") return canonicalInteger(value);
  if (value instanceof JsonFloat) return canonicalFloat(value.value);
  if (Array.isArray(value)) return `[${value.map(canonicalText).join(",")}]`;
  if (value instanceof Map) {
    const keys = [...value.keys()].sort(); // default sort compares UTF-16 code units
    return `{${keys.map((k) => `${canonicalString(k)}:${canonicalText(value.get(k) as JsonValue)}`).join(",")}}`;
  }
  throw new CanonicalizationError("unsupported value");
}

/** The canonical text of an integer, or a `CanonicalizationError` where `jcs` raises. */
export function canonicalInteger(v: bigint): string {
  if (v >= -EXACT_INT_LIMIT && v <= EXACT_INT_LIMIT) return v.toString();
  const f = Number(v); // nearest double, ties to even, as Python's float(int)
  if (!Number.isFinite(f)) throw new CanonicalizationError("integer outside the IEEE 754 double range");
  const es6 = String(f);
  if (BigInt(f) !== v || (!es6.includes("e") && BigInt(es6) !== v)) {
    throw new CanonicalizationError("integer not exactly representable in canonical JSON");
  }
  return es6;
}

function canonicalFloat(f: number): string {
  if (!Number.isFinite(f)) throw new CanonicalizationError("NaN and Infinity have no canonical JSON form");
  return String(f); // ECMAScript formatting; String(-0) is "0" as RFC 8785 requires
}

function canonicalString(s: string): string {
  if (hasLoneSurrogate(s)) throw new CanonicalizationError("string contains a lone surrogate");
  return JSON.stringify(s);
}

export function hasLoneSurrogate(s: string): boolean {
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c >= 0xd800 && c <= 0xdbff) {
      const d = s.charCodeAt(i + 1);
      if (d >= 0xdc00 && d <= 0xdfff) i++;
      else return true;
    } else if (c >= 0xdc00 && c <= 0xdfff) {
      return true;
    }
  }
  return false;
}

/** True if any value inside `v` is a float token (the reference's `_has_float`). */
export function containsFloat(v: JsonValue): boolean {
  if (v instanceof JsonFloat) return true;
  if (Array.isArray(v)) return v.some(containsFloat);
  if (v instanceof Map) return [...v.values()].some(containsFloat);
  return false;
}

/** True if any integer inside `v` has no exact canonical form (the reference's `_non_canonical_int`). */
export function containsNonCanonicalInteger(v: JsonValue): boolean {
  if (typeof v === "bigint") {
    try {
      canonicalInteger(v);
      return false;
    } catch (e) {
      if (e instanceof CanonicalizationError) return true;
      throw e;
    }
  }
  if (Array.isArray(v)) return v.some(containsNonCanonicalInteger);
  if (v instanceof Map) return [...v.values()].some(containsNonCanonicalInteger);
  return false;
}
