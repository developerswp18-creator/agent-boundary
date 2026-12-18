export function shortId(id: string | null | undefined): string {
  return id ? id.slice(0, 8) : "";
}

export function formatTime(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toISOString().replace("T", " ").replace("Z", " UTC");
}

export function formatDurationUs(us: number | null | undefined): string {
  if (us === null || us === undefined) return "";
  return us >= 1000 ? `${(us / 1000).toFixed(1)} ms` : `${us} µs`;
}

/** Outcome class for styling. Derived from the recorded event type and payload only. */
export function eventTone(type: string, payload: Record<string, unknown>): "ok" | "deny" | "hold" | "info" | "alert" {
  if (type === "toolcall.denied" || type === "toolcall.failed") return "deny";
  if (type === "approval.requested" || type === "toolcall.held") return "hold";
  if (type === "alert.raised" || type === "schema.drift_detected") return "alert";
  if (type === "policy.decided") {
    const outcome = payload["outcome"];
    return outcome === "deny" ? "deny" : outcome === "require_approval" ? "hold" : "ok";
  }
  if (type === "toolcall.completed") return "ok";
  return "info";
}
