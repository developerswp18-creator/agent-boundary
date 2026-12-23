// Pure view-model helpers for the Overview metrics. The backend computes every
// number (CC-R04); these functions only order, label and format them. No
// percentiles or series are computed here.

export type StateTone = "pass" | "deny" | "hold" | "alert";

export type StateRow = {
  state: string;
  count: number;
  /** Share of calls_total in percent, one decimal, as text. Display only. */
  share: string;
  tone: StateTone;
};

export type StateModel = { total: number; max: number; rows: StateRow[] };

/** Known outcome order; unknown states follow alphabetically. */
export const STATE_ORDER = ["delivered", "executing", "held", "approved", "denied", "rejected", "failed", "timed_out", "withheld"] as const;

export function toneFor(state: string): StateTone {
  if (["delivered", "approved", "allow"].includes(state)) return "pass";
  if (["denied", "rejected", "failed", "timed_out", "withheld"].includes(state)) return "deny";
  if (["held", "pending", "executing"].includes(state)) return "hold";
  return "alert";
}

function rank(state: string): number {
  const i = (STATE_ORDER as readonly string[]).indexOf(state);
  return i === -1 ? STATE_ORDER.length : i;
}

/** Single model that feeds both the chart and its table alternative. */
export function buildStateModel(callsByState: Record<string, number>, callsTotal: number): StateModel {
  const rows = Object.entries(callsByState)
    .filter(([, n]) => Number.isFinite(n) && n >= 0)
    .sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b))
    .map(([state, count]) => ({
      state,
      count,
      share: callsTotal > 0 ? `${((count / callsTotal) * 100).toFixed(1)}%` : "0.0%",
      tone: toneFor(state),
    }));
  return { total: callsTotal, max: rows.reduce((m, r) => Math.max(m, r.count), 0), rows };
}

export const UNAVAILABLE = "unavailable";

/** The one place microseconds become milliseconds. null stays "unavailable". */
export function usToMs(us: number | null | undefined): string {
  if (us === null || us === undefined || !Number.isFinite(us)) return UNAVAILABLE;
  return `${(us / 1000).toFixed(1)} ms`;
}

export type LatencyInput = { samples: number; p50: number | null; p95: number | null; p99: number | null; basis: string };
export type GatewayInput = { scope: string; samples: number; p50_us: number | null; p95_us: number | null };
export type MetricCell = { label: string; text: string };

export function latencyCells(l: LatencyInput): MetricCell[] {
  return [
    { label: "p50", text: usToMs(l.p50) },
    { label: "p95", text: usToMs(l.p95) },
    { label: "p99", text: usToMs(l.p99) },
  ];
}

/** Gateway overhead is in-memory and process-scoped; kept apart from persisted latency. */
export function gatewayCells(g: GatewayInput): MetricCell[] {
  return [
    { label: "p50", text: usToMs(g.p50_us) },
    { label: "p95", text: usToMs(g.p95_us) },
  ];
}
