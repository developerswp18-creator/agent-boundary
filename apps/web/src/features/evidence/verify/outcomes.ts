/**
 * Labels for in-browser verification outcomes (T-EV-22). Each state has its own label, so the page
 * never states more than the verifier found. "Independently verified" belongs to the
 * independently_verified status only, which `classifyReport` returns only when a caller-supplied
 * key matched every checkpoint key of a contiguous export and at least one signed checkpoint matched
 * a bundled event.
 */
import type { VerificationStatus } from "./types";

export type OutcomeTone = "ok" | "deny" | "hold" | "info";

export type Outcome = { readonly title: string; readonly tone: OutcomeTone; readonly detail: string };

export const OUTCOMES: Readonly<Record<VerificationStatus, Outcome>> = {
  independently_verified: {
    title: "Independently verified",
    tone: "ok",
    detail: "Every check passed, and every checkpoint is signed by the key you supplied.",
  },
  integrity_verified: {
    title: "Integrity passed but independently untrusted",
    tone: "hold",
    detail: "The bundle is consistent, but it was checked only with the public key it carries itself. Enter a key you obtained separately to verify it independently.",
  },
  incomplete: {
    title: "Incomplete verification",
    tone: "hold",
    detail: "Every check that ran passed, but no signed checkpoint links the bundled events: none matched a bundled event, or the export is not contiguous.",
  },
  failed: {
    title: "Verification failed",
    tone: "deny",
    detail: "The bundle does not match its own hashes, its signatures or the key you supplied.",
  },
  malformed: { title: "Malformed evidence", tone: "deny", detail: "The file is not a readable evidence bundle." },
  unsupported: {
    title: "Unsupported verification",
    tone: "info",
    detail: "This browser cannot check this file, so nothing is claimed about the evidence. Use the offline verifier below.",
  },
};

/** A file is chosen but has not been checked with the current file and key. */
export const NOT_CHECKED: Outcome = {
  title: "Not checked",
  tone: "info",
  detail: "Select Verify in this browser to check this file.",
};

const EXIT_CODES = { 0: "0 (no check failed)", 1: "1 (verification failed)", 2: "2 (malformed input)" } as const;

/** The exit code `ab-verify` gives for the same input; 0 alone does not mean independently verified. */
export function exitCodeLabel(code: 0 | 1 | 2 | null): string {
  return code === null ? "none (not checked)" : EXIT_CODES[code];
}
