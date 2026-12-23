import { describe, expect, it } from "vitest";
import { bytesToHex, detectWebCrypto, ed25519Verify, hexToBytes, sha256Hex } from "@/lib/webcrypto";

describe("webcrypto capability check", () => {
  it("hex helpers round-trip and reject bad input", () => {
    expect(bytesToHex(hexToBytes("00ff10"))).toBe("00ff10");
    expect(() => hexToBytes("abc")).toThrow();
    expect(() => hexToBytes("zz")).toThrow();
  });

  it("computes SHA-256 with the platform implementation", async () => {
    expect(await sha256Hex(new TextEncoder().encode("abc"))).toBe("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  });

  it("reports SHA-256 and Ed25519 support in this runtime", async () => {
    const r = await detectWebCrypto();
    expect(r.sha256).toBe(true);
    // Node 22 implements Ed25519 in WebCrypto; this proves the RFC 8032 vector path end to end.
    expect(r.ed25519, r.errors.join("; ")).toBe(true);
  });

  it("rejects a signature over a different message", async () => {
    const pub = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a";
    const sig = "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b";
    expect(await ed25519Verify(pub, sig, new TextEncoder().encode("x"))).toBe(false);
  });
});
