/**
 * Browser cryptography capability check (shared, owner: Hamza). Uses only the platform's
 * WebCrypto implementation; no algorithm is implemented here.
 *
 * Ed25519 support is proven with the RFC 8032 section 7.1 TEST 1 vector (empty message): a
 * correct verification must succeed and a modified signature must fail.
 */

const RFC8032_PUBLIC = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a";
const RFC8032_SIGNATURE =
  "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b";
const SHA256_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";

export type WebCryptoSupport = {
  /** WebCrypto is only exposed in secure contexts (https or localhost). */
  secureContext: boolean;
  sha256: boolean;
  ed25519: boolean;
  /** Present when a check failed, for display; never contains key material. */
  errors: string[];
};

export function hexToBytes(hex: string): Uint8Array<ArrayBuffer> {
  if (!/^(?:[0-9a-f]{2})*$/i.test(hex)) throw new Error("invalid hex");
  const out = new Uint8Array(new ArrayBuffer(hex.length / 2));
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  return out;
}

export function bytesToHex(bytes: ArrayBuffer | Uint8Array): string {
  return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export async function sha256Hex(data: Uint8Array<ArrayBuffer> | ArrayBuffer): Promise<string> {
  return bytesToHex(await crypto.subtle.digest("SHA-256", data));
}

/** Verify an Ed25519 signature with WebCrypto. Throws if the platform lacks Ed25519. */
export async function ed25519Verify(publicKeyHex: string, signatureHex: string, message: Uint8Array<ArrayBuffer>): Promise<boolean> {
  const key = await crypto.subtle.importKey("raw", hexToBytes(publicKeyHex), { name: "Ed25519" }, false, ["verify"]);
  return crypto.subtle.verify({ name: "Ed25519" }, key, hexToBytes(signatureHex), message);
}

export async function detectWebCrypto(): Promise<WebCryptoSupport> {
  const errors: string[] = [];
  const secureContext = typeof globalThis.isSecureContext === "boolean" ? globalThis.isSecureContext : true;
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) return { secureContext, sha256: false, ed25519: false, errors: ["crypto.subtle is unavailable"] };
  let sha256 = false;
  try {
    sha256 = (await sha256Hex(new TextEncoder().encode("abc"))) === SHA256_ABC;
  } catch (e) {
    errors.push(`SHA-256: ${String(e)}`);
  }
  let ed25519 = false;
  try {
    const empty = new Uint8Array(new ArrayBuffer(0));
    const good = await ed25519Verify(RFC8032_PUBLIC, RFC8032_SIGNATURE, empty);
    const tampered = `${RFC8032_SIGNATURE.slice(0, -2)}${RFC8032_SIGNATURE.endsWith("0b") ? "0c" : "0b"}`;
    const bad = await ed25519Verify(RFC8032_PUBLIC, tampered, empty);
    ed25519 = good && !bad;
    if (!ed25519) errors.push("Ed25519: RFC 8032 vector did not verify as expected");
  } catch (e) {
    errors.push(`Ed25519: ${String(e)}`);
  }
  return { secureContext, sha256, ed25519, errors };
}
