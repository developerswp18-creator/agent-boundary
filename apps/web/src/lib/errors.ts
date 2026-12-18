import { ApiError } from "./api";

export type Described = { kind: "unauthenticated" | "forbidden" | "notfound" | "conflict" | "invalid" | "server" | "network" | "unknown"; title: string; detail: string; code?: string; retryable: boolean };

const CONFLICT: Record<string, string> = {
  approval_not_pending: "Someone else already decided this request, or it expired. Refresh to see its current state.",
  self_approval_forbidden: "You cannot decide an approval for a task you created.",
};

/** Turns any thrown value into text that is safe to show: no raw backend codes as the headline. */
export function describeError(error: unknown): Described {
  if (error instanceof ApiError) {
    const { status, code } = error;
    if (status === 401) return { kind: "unauthenticated", title: "Your session has ended", detail: "Sign in again to continue.", code, retryable: false };
    if (status === 403) return { kind: "forbidden", title: "Not permitted", detail: "Your role does not allow this. Ask an administrator if you need access.", code, retryable: false };
    if (status === 404) return { kind: "notfound", title: "Not found", detail: "It may have been removed, or the link is wrong.", code, retryable: false };
    if (status === 409) return { kind: "conflict", title: "Out of date", detail: CONFLICT[code] ?? "The record changed since you loaded it. Refresh and try again.", code, retryable: true };
    if (status === 422 || status === 400) return { kind: "invalid", title: "The request was not accepted", detail: error.message || "Check the values and try again.", code, retryable: false };
    if (status >= 500) return { kind: "server", title: "The service had a problem", detail: "Nothing was changed by this failure that you need to undo. Try again in a moment.", code, retryable: true };
    return { kind: "unknown", title: "Something went wrong", detail: error.message, code, retryable: true };
  }
  if (error instanceof TypeError) return { kind: "network", title: "Cannot reach the service", detail: "Check your connection and try again.", retryable: true };
  return { kind: "unknown", title: "Something went wrong", detail: error instanceof Error ? error.message : "Unknown error", retryable: true };
}

/** React Query retry policy: never retry authentication or permission failures. */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false;
  return failureCount < 1;
}
