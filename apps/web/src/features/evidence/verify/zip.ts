/**
 * Bounded ZIP reading for evidence bundles (untrusted input). The central directory is parsed
 * here so every limit applies to the real archive: entry count, total size after decompression
 * (enforced while inflating, not taken from headers), overlapping or out-of-range entries,
 * duplicate names and CRC-32. Decompression uses fflate (approved in
 * docs/engineering/web-dependencies.md). Nothing is written to storage.
 *
 * Supported: stored (0) and deflate (8) entries, as written by the exporter. ZIP64, encryption
 * and other compression methods are reported as unsupported.
 */
import { Inflate } from "fflate";
import { MalformedBundleError, UnsupportedBundleError, type Limits } from "./types";

const EOCD = 0x06054b50;
const CENTRAL = 0x02014b50;
const LOCAL = 0x04034b50;
const ZIP64_LOCATOR = 0x07064b50;
const INFLATE_SLICE = 4096;
/** Deflate input accepted without any output before the stream is finished (bounded work). */
export const IDLE_LIMIT = 64 * 1024;

type Entry = { name: string; nameBytes: Uint8Array; flags: number; method: number; crc: number; csize: number; usize: number; offset: number };

export type ZipLimits = Pick<Limits, "maxArchiveBytes" | "maxEntries" | "maxUncompressedBytes">;

/**
 * Entries of a bundle archive, in archive order, as the reference verifier reads them: a
 * directory entry or a name containing "/" is rejected. Unlike the reference (which keeps the
 * last copy), a repeated name is rejected because it makes the archive ambiguous.
 */
export function readZipBundle(zip: Uint8Array, limits: ZipLimits): Map<string, Uint8Array<ArrayBuffer>> {
  if (zip.length > limits.maxArchiveBytes) throw new UnsupportedBundleError(`archive is larger than ${limits.maxArchiveBytes} bytes`);
  const view = new DataView(zip.buffer, zip.byteOffset, zip.byteLength);
  const entries = centralDirectory(zip, view, limits);
  const files = new Map<string, Uint8Array<ArrayBuffer>>();
  let budget = limits.maxUncompressedBytes;
  for (const e of entries) {
    if (e.name.endsWith("/") || e.name.includes("/")) throw new MalformedBundleError(`unexpected entry '${e.name}'`);
    if (e.usize > budget) throw new UnsupportedBundleError(`archive expands beyond ${limits.maxUncompressedBytes} bytes`);
    const data = entryData(zip, view, e);
    budget -= data.length;
    files.set(e.name, data);
  }
  return files;
}

function centralDirectory(zip: Uint8Array, view: DataView, limits: ZipLimits): Entry[] {
  const end = findEndRecord(view);
  if (end < 0) throw new MalformedBundleError("cannot read bundle: not a zip archive");
  if (end >= 20 && view.getUint32(end - 20, true) === ZIP64_LOCATOR) throw new UnsupportedBundleError("ZIP64 archives are not supported");
  const disk = view.getUint16(end + 4, true);
  const cdDisk = view.getUint16(end + 6, true);
  const onDisk = view.getUint16(end + 8, true);
  const count = view.getUint16(end + 10, true);
  const cdSize = view.getUint32(end + 12, true);
  const cdOffset = view.getUint32(end + 16, true);
  if (count === 0xffff || cdSize === 0xffffffff || cdOffset === 0xffffffff) throw new UnsupportedBundleError("ZIP64 archives are not supported");
  if (disk !== 0 || cdDisk !== 0 || onDisk !== count) throw new MalformedBundleError("cannot read bundle: multi-disk archives are not supported");
  if (count > limits.maxEntries) throw new UnsupportedBundleError(`archive has more than ${limits.maxEntries} entries`);
  if (cdOffset + cdSize !== end) throw new MalformedBundleError("cannot read bundle: central directory is not where the end record says");
  const entries: Entry[] = [];
  const names = new Set<string>();
  let p = cdOffset;
  for (let i = 0; i < count; i++) {
    if (p + 46 > end || view.getUint32(p, true) !== CENTRAL) throw new MalformedBundleError("cannot read bundle: damaged central directory");
    const nameLen = view.getUint16(p + 28, true);
    const extraLen = view.getUint16(p + 30, true);
    const commentLen = view.getUint16(p + 32, true);
    const next = p + 46 + nameLen + extraLen + commentLen;
    if (next > end) throw new MalformedBundleError("cannot read bundle: damaged central directory");
    const flags = view.getUint16(p + 8, true);
    const nameBytes = zip.subarray(p + 46, p + 46 + nameLen);
    const name = decodeName(nameBytes, flags);
    if (names.has(name)) throw new MalformedBundleError(`duplicate entry '${name}'`);
    names.add(name);
    const usize = view.getUint32(p + 24, true);
    const csize = view.getUint32(p + 20, true);
    const offset = view.getUint32(p + 42, true);
    if (usize === 0xffffffff || csize === 0xffffffff || offset === 0xffffffff) throw new UnsupportedBundleError("ZIP64 archives are not supported");
    entries.push({ name, nameBytes, flags, method: view.getUint16(p + 10, true), crc: view.getUint32(p + 16, true), csize, usize, offset });
    p = next;
  }
  if (p !== end) throw new MalformedBundleError("cannot read bundle: damaged central directory");
  checkNoOverlap(zip, view, entries, cdOffset);
  return entries;
}

function findEndRecord(view: DataView): number {
  const min = Math.max(0, view.byteLength - 22 - 0xffff);
  for (let i = view.byteLength - 22; i >= min; i--) {
    if (view.getUint32(i, true) === EOCD && i + 22 + view.getUint16(i + 20, true) === view.byteLength) return i;
  }
  return -1;
}

function decodeName(bytes: Uint8Array, flags: number): string {
  if (bytes.includes(0) || bytes.includes(0x5c)) throw new MalformedBundleError("cannot read bundle: entry name contains NUL or backslash");
  if (flags & 0x800) {
    try {
      return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch {
      throw new MalformedBundleError("cannot read bundle: entry name is not valid UTF-8");
    }
  }
  let name = ""; // legacy (non-UTF-8) names: only ASCII ones can match a bundle file
  for (const b of bytes) name += String.fromCharCode(b);
  return name;
}

function localHeader(zip: Uint8Array, view: DataView, e: Entry): number {
  const p = e.offset;
  if (p + 30 > zip.length || view.getUint32(p, true) !== LOCAL) throw new MalformedBundleError(`cannot read bundle: bad local header for '${e.name}'`);
  const nameLen = view.getUint16(p + 26, true);
  const extraLen = view.getUint16(p + 28, true);
  const local = zip.subarray(p + 30, p + 30 + nameLen);
  if (local.length !== e.nameBytes.length || local.some((b, i) => b !== e.nameBytes[i])) {
    throw new MalformedBundleError(`cannot read bundle: file name in directory and header differ for '${e.name}'`);
  }
  return p + 30 + nameLen + extraLen;
}

function checkNoOverlap(zip: Uint8Array, view: DataView, entries: Entry[], cdOffset: number): void {
  const spans = entries.map((e) => ({ start: e.offset, end: localHeader(zip, view, e) + e.csize, name: e.name })).sort((a, b) => a.start - b.start);
  let last = 0;
  for (const s of spans) {
    if (s.start < last || s.end > cdOffset) throw new MalformedBundleError(`cannot read bundle: overlapping or out-of-range entry '${s.name}'`);
    last = s.end;
  }
}

function entryData(zip: Uint8Array, view: DataView, e: Entry): Uint8Array<ArrayBuffer> {
  if (e.flags & 0x1) throw new UnsupportedBundleError(`entry '${e.name}' is encrypted`);
  const start = localHeader(zip, view, e);
  const raw = zip.subarray(start, start + e.csize);
  let data: Uint8Array<ArrayBuffer>;
  if (e.method === 0) {
    if (e.csize !== e.usize) throw new MalformedBundleError(`cannot read bundle: stored entry '${e.name}' has inconsistent sizes`);
    data = raw.slice();
  } else if (e.method === 8) {
    data = inflateExactly(raw, e);
  } else {
    throw new UnsupportedBundleError(`entry '${e.name}' uses compression method ${e.method}`);
  }
  if (crc32(data) !== e.crc) throw new MalformedBundleError(`cannot read bundle: Bad CRC-32 for file '${e.name}'`);
  return data;
}

/**
 * Inflate in small input slices, so output beyond the declared size stops the work at once.
 * Completion is fflate's decision: a final push throws "unexpected EOF" (code 0) unless the deflate
 * stream has ended. Bytes after the end of the stream are ignored, as Python's zipfile ignores
 * them. fflate keeps input it has not consumed and copies it on every push, so input that yields
 * no output is bounded by IDLE_LIMIT; past it, the next slice is pushed as the final one. If fflate
 * then still needs input, the entry is unsupported (not a verdict): the stream may be valid.
 */
function inflateExactly(raw: Uint8Array, e: Entry): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(new ArrayBuffer(e.usize));
  let written = 0;
  const inflater = new Inflate((chunk) => {
    if (written + chunk.length > e.usize) throw new MalformedBundleError(`cannot read bundle: entry '${e.name}' is larger than declared`);
    out.set(chunk, written);
    written += chunk.length;
  });
  let pos = 0;
  let idle = 0;
  let stopped = false;
  try {
    while (pos < raw.length) {
      if (idle > IDLE_LIMIT) {
        stopped = true;
        break;
      }
      const end = Math.min(pos + INFLATE_SLICE, raw.length);
      const before = written;
      inflater.push(raw.subarray(pos, end), end === raw.length);
      idle = written === before ? idle + (end - pos) : 0;
      pos = end;
    }
    // A final push with no bytes returns early, so the stopping push carries the next real slice.
    if (stopped) inflater.push(raw.subarray(pos, Math.min(pos + INFLATE_SLICE, raw.length)), true);
    else if (raw.length === 0) inflater.push(raw, true);
  } catch (err) {
    if (err instanceof MalformedBundleError) throw err;
    if (stopped && flateErrorCode(err) === 0) throw new UnsupportedBundleError(`entry '${e.name}' has more than ${IDLE_LIMIT} bytes of deflate data without output`);
    throw new MalformedBundleError(`cannot read bundle: invalid deflate data in '${e.name}'`);
  }
  if (written !== e.usize) throw new MalformedBundleError(`cannot read bundle: entry '${e.name}' is shorter than declared`);
  return out;
}

function flateErrorCode(err: unknown): unknown {
  return typeof err === "object" && err !== null && "code" in err ? err.code : undefined;
}

const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

/** CRC-32 (ISO 3309), the ZIP integrity check. Not a security measure; the manifest's SHA-256 is. */
export function crc32(data: Uint8Array): number {
  let c = 0xffffffff;
  for (let i = 0; i < data.length; i++) c = (CRC_TABLE[(c ^ (data[i] as number)) & 0xff] as number) ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}
