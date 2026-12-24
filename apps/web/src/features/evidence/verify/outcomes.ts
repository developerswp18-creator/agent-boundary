/**
 * Labels for in-browser verification outcomes (T-EV-22). Each state has its own label, so the page
 * never states more than the verifier found. "Independently verified" belongs to the
 * independently_verified status only, which `classifyReport` returns only when a caller-supplied
 * key matched every checkpoint key of a contiguous export and at least one signed checkpoint matched
 * a bundled event. The page cannot know where a typed key came from, so the copy says when the
 * result is independent.
 */
import type { CompatReport, VerificationStatus } from "./types";

export type OutcomeTone = "ok" | "deny" | "hold" | "info";

export type Outcome = { readonly title: string; readonly tone: OutcomeTone; readonly detail: string };

export const OUTCOMES: Readonly<Record<VerificationStatus, Outcome>> = {
  independently_verified: {
    title: "Independently verified",
    tone: "ok",
    detail:
      "Every check passed, and every checkpoint signature matches the key you supplied. This is independent only if you got that key from outside this service. If you copied it from this service (the Evidence page or GET /v1/evidence/status) or from the bundle, this result shows no more than \"Integrity passed\".",
  },
  integrity_verified: {
    title: "Integrity passed but independently untrusted",
    tone: "hold",
    detail: "The bundle is consistent, but it was checked only with the public key it carries itself. Enter a key you obtained outside this service to verify it independently.",
  },
  incomplete: {
    title: "Incomplete verification",
    tone: "hold",
    detail: "Every check that ran passed, but no signed checkpoint links the bundled events: none matched a bundled event, or the export is not contiguous.",
  },
  failed: {
    title: "Verification failed",
    tone: "deny",
    detail: "A check failed: the bundle does not match its own hashes or signatures, or its checkpoints were signed by a different key than the one entered. The first failure below says which.",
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

/** Why a chosen file cannot be checked yet; only "ready" tells the user to press Verify. */
export type NotCheckedReason = "ready" | "pending" | "invalid_key" | "unavailable";

const NOT_CHECKED_DETAILS: Readonly<Record<NotCheckedReason, string>> = {
  ready: NOT_CHECKED.detail,
  pending: "Waiting for the browser capability check to finish.",
  invalid_key: "Correct the public key, or clear it, before this file can be checked.",
  unavailable: "This browser cannot check this file. Use the offline verifier below.",
};

export function notCheckedDetail(reason: NotCheckedReason): string {
  return NOT_CHECKED_DETAILS[reason];
}

/**
 * The events after the last signed checkpoint are hash-chained but signed by nothing, so a passing
 * result says nothing about them. Null when the report failed or every event is covered.
 */
export function unsignedTailNote(report: CompatReport): string | null {
  const n = report.chained_unsigned;
  if (!report.ok || n === 0) return null;
  const subject = `The last ${n} of ${report.events} events ${n === 1 ? "is" : "are"}`;
  return `${subject} hash-chained but not covered by any signed checkpoint. Anyone holding this bundle could have changed or added ${n === 1 ? "it" : "them"} without the signing key.`;
}

/** Shown when a typed key is not a public key; says what is wrong and how long the input is. */
export function keyErrorMessage(typed: string): string {
  return `Enter exactly 64 hex characters (0-9, a-f) without 0x or spaces. You entered ${typed.length}.`;
}

const EXIT_CODES = { 0: "0 (no check failed)", 1: "1 (verification failed)", 2: "2 (malformed input)" } as const;

/** The exit code `ab-verify` gives for the same input; 0 alone does not mean independently verified. */
export function exitCodeLabel(code: 0 | 1 | 2 | null): string {
  return code === null ? "none (not checked)" : EXIT_CODES[code];
}
