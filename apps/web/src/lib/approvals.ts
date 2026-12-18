import type { Approval } from "./api";

export const STATE_TEXT: Record<string, string> = {
  pending: "Waiting for an authorized reviewer. The agent's call was held and nothing has run.",
  approved: "Approved. The agent may retry this exact call once before it expires.",
  consumed: "Approved and used. The retried call ran once; this approval cannot be used again.",
  rejected: "Rejected. The call was not run and no upstream received it.",
  expired: "Expired before it was used. The agent must ask again.",
  revoked: "Withdrawn because the task lost its authority.",
};

export function explain(a: Pick<Approval, "state" | "task_state">): string {
  const base = STATE_TEXT[a.state] ?? `State: ${a.state}.`;
  if (a.state === "approved" && a.task_state && a.task_state !== "active") return `${base} The task is ${a.task_state}, so the call will be refused.`;
  return base;
}

/** Remaining seconds now, from the server's figure at fetch time, so client clock skew does not matter. */
export function remaining(a: Pick<Approval, "seconds_remaining" | "state">, fetchedAtMs: number, nowMs: number): number | null {
  if (a.seconds_remaining === null || a.seconds_remaining === undefined) return null;
  if (a.state !== "pending" && a.state !== "approved") return null;
  return Math.max(0, Math.floor(a.seconds_remaining - (nowMs - fetchedAtMs) / 1000));
}

export function formatRemaining(s: number | null): string {
  if (s === null) return "";
  if (s <= 0) return "expired";
  const m = Math.floor(s / 60);
  return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : m > 0 ? `${m} min ${s % 60} s` : `${s} s`;
}

export const isOpen = (a: Pick<Approval, "state">): boolean => a.state === "pending";
