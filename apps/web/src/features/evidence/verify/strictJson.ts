/**
 * JSON parsing that reads evidence the way the Python reference does (`json.loads`), without the
 * silent conversions of `JSON.parse`:
 * - integers stay exact (`bigint`); numbers with a fraction or exponent become `JsonFloat`, so
 *   `1.0` is still recognisably a float and `9007199254740993` is not rounded;
 * - `NaN`, `Infinity` and `-Infinity` are accepted as floats, as Python's json accepts them;
 * - a duplicated object key keeps its last value, as a Python dict built from the pairs does;
 * - an integer with more digits than `maxIntegerDigits` is a syntax error, matching Python's
 *   default 4300-digit limit on int conversion;
 * - nesting deeper than `maxDepth` is reported as a limit, not parsed.
 */
import { JsonFloat, type JsonObject, type JsonValue } from "./types";

export class JsonParseError extends Error {
  override readonly name = "JsonParseError";
  constructor(
    message: string,
    /** `syntax`: not JSON as Python reads it. `limit`: a resource limit of this verifier. */
    readonly kind: "syntax" | "limit",
  ) {
    super(message);
  }
}

export type ParseLimits = { readonly maxDepth: number; readonly maxIntegerDigits: number };

const WS = new Set([0x20, 0x09, 0x0a, 0x0d]);
const ESCAPES: Readonly<Record<string, string>> = { '"': '"', "\\": "\\", "/": "/", b: "\b", f: "\f", n: "\n", r: "\r", t: "\t" };
const NUMBER = /-?(?:0|[1-9][0-9]*)(\.[0-9]+)?([eE][-+]?[0-9]+)?/y;

/** Parse one JSON text. Throws `JsonParseError`. */
export function parseJson(text: string, limits: ParseLimits): JsonValue {
  const p = new Parser(text, limits);
  p.skipWs();
  const value = p.value(0);
  p.skipWs();
  if (p.pos !== text.length) p.fail("extra data");
  return value;
}

class Parser {
  pos = 0;
  constructor(
    private readonly s: string,
    private readonly limits: ParseLimits,
  ) {}

  fail(what: string): never {
    throw new JsonParseError(`${what} at character ${this.pos}`, "syntax");
  }

  skipWs(): void {
    while (this.pos < this.s.length && WS.has(this.s.charCodeAt(this.pos))) this.pos++;
  }

  value(depth: number): JsonValue {
    const c = this.s[this.pos];
    if (c === "{" || c === "[") {
      if (depth >= this.limits.maxDepth) throw new JsonParseError(`nesting deeper than ${this.limits.maxDepth} levels`, "limit");
      return c === "{" ? this.object(depth + 1) : this.array(depth + 1);
    }
    if (c === '"') return this.string();
    if (this.literal("true")) return true;
    if (this.literal("false")) return false;
    if (this.literal("null")) return null;
    if (this.literal("NaN")) return new JsonFloat("NaN", Number.NaN);
    if (this.literal("Infinity")) return new JsonFloat("Infinity", Number.POSITIVE_INFINITY);
    if (this.literal("-Infinity")) return new JsonFloat("-Infinity", Number.NEGATIVE_INFINITY);
    return this.number();
  }

  private literal(word: string): boolean {
    if (!this.s.startsWith(word, this.pos)) return false;
    this.pos += word.length;
    return true;
  }

  private number(): JsonValue {
    NUMBER.lastIndex = this.pos;
    const m = NUMBER.exec(this.s);
    if (!m) this.fail("expecting value");
    const token = m[0];
    this.pos += token.length;
    if (m[1] === undefined && m[2] === undefined) {
      const digits = token.startsWith("-") ? token.length - 1 : token.length;
      if (digits > this.limits.maxIntegerDigits) {
        this.pos -= token.length;
        this.fail(`integer with more than ${this.limits.maxIntegerDigits} digits`);
      }
      return BigInt(token);
    }
    return new JsonFloat(token, Number(token));
  }

  private string(): string {
    this.pos++; // opening quote
    let out = "";
    let start = this.pos;
    for (;;) {
      if (this.pos >= this.s.length) this.fail("unterminated string");
      const code = this.s.charCodeAt(this.pos);
      if (code === 0x22) {
        out += this.s.slice(start, this.pos);
        this.pos++;
        return out;
      }
      if (code < 0x20) this.fail("invalid control character");
      if (code !== 0x5c) {
        this.pos++;
        continue;
      }
      out += this.s.slice(start, this.pos);
      const e = this.s[this.pos + 1];
      if (e === "u") {
        const hex = this.s.slice(this.pos + 2, this.pos + 6);
        if (!/^[0-9a-fA-F]{4}$/.test(hex)) this.fail("invalid \\uXXXX escape");
        out += String.fromCharCode(parseInt(hex, 16)); // a lone surrogate is kept, as Python keeps it
        this.pos += 6;
      } else if (e !== undefined && Object.hasOwn(ESCAPES, e)) {
        out += ESCAPES[e];
        this.pos += 2;
      } else {
        this.fail("invalid escape");
      }
      start = this.pos;
    }
  }

  private array(depth: number): JsonValue {
    this.pos++;
    const items: JsonValue[] = [];
    this.skipWs();
    if (this.s[this.pos] === "]") {
      this.pos++;
      return items;
    }
    for (;;) {
      this.skipWs();
      items.push(this.value(depth));
      this.skipWs();
      const c = this.s[this.pos++];
      if (c === "]") return items;
      if (c !== ",") {
        this.pos--;
        this.fail("expecting ',' delimiter");
      }
    }
  }

  private object(depth: number): JsonObject {
    this.pos++;
    const entries = new Map<string, JsonValue>();
    this.skipWs();
    if (this.s[this.pos] === "}") {
      this.pos++;
      return entries;
    }
    for (;;) {
      this.skipWs();
      if (this.s[this.pos] !== '"') this.fail("expecting property name enclosed in double quotes");
      const key = this.string();
      this.skipWs();
      if (this.s[this.pos] !== ":") this.fail("expecting ':' delimiter");
      this.pos++;
      this.skipWs();
      entries.set(key, this.value(depth)); // a repeated key keeps its first position and last value
      this.skipWs();
      const c = this.s[this.pos++];
      if (c === "}") return entries;
      if (c !== ",") {
        this.pos--;
        this.fail("expecting ',' delimiter");
      }
    }
  }
}

/**
 * Split JSON Lines text where Python's `str.splitlines()` splits, except at U+0085, U+2028 and
 * U+2029. Those three may appear unescaped inside a JSON string (the exporter writes
 * `ensure_ascii=False`), so splitting there breaks valid records. The reference verifier does
 * split there; see `packages/verifier/tests/vectors/README.md`. Every other break character is
 * a control character that cannot occur unescaped inside a JSON string, so splitting on it never
 * cuts a valid record.
 */
export function splitJsonLines(text: string): string[] {
  const lines: string[] = [];
  let start = 0;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    if (c === 0x0a || c === 0x0d || c === 0x0b || c === 0x0c || (c >= 0x1c && c <= 0x1e)) {
      lines.push(text.slice(start, i));
      if (c === 0x0d && text.charCodeAt(i + 1) === 0x0a) i++;
      start = i + 1;
    }
  }
  if (start < text.length) lines.push(text.slice(start));
  return lines;
}

const PY_SPACE = /^[\t\n\v\f\r\x1c-\x1f \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]*$/;

/** True when Python's `line.strip()` would be empty (its whitespace set, not JSON's). */
export function isBlankLine(line: string): boolean {
  return PY_SPACE.test(line);
}
