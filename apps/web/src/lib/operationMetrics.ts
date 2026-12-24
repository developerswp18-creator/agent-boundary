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

/** Missing identifiers are shown as "n/a", never as blank or "null". */
export function orNa(v: string | null | undefined, max?: number): string {
  if (v === null || v === undefined || v === "") return "n/a";
  return max === undefined ? v : v.slice(0, max);
}

/** Below this container width the chart stacks label and value above a full-width bar. */
export const NARROW_CHART_PX = 480;

export type BarLayout = {
  labelX: number; labelY: number;
  valueX: number; valueY: number; valueAnchor: "start" | "end";
  barX: number; barY: number; barW: number; barH: number;
};
export type ChartLayout = { width: number; height: number; narrow: boolean; bars: BarLayout[] };

/**
 * Geometry in CSS pixels for a viewBox equal to the measured container width, so 13px text
 * stays 13px at any width. Wide: label | bar | value columns. Narrow: label left and value
 * right on one line, bar underneath.
 */
export function chartLayout(width: number, rowCount: number): ChartLayout {
  const w = Math.max(240, Math.floor(width));
  const narrow = w < NARROW_CHART_PX;
  const bars: BarLayout[] = [];
  if (narrow) {
    const ROW = 44;
    for (let i = 0; i < rowCount; i++) {
      const y = i * ROW + 4;
      bars.push({ labelX: 0, labelY: y + 14, valueX: w, valueY: y + 14, valueAnchor: "end", barX: 0, barY: y + 20, barW: w, barH: 16 });
    }
    return { width: w, height: rowCount * ROW + 8, narrow, bars };
  }
  const ROW = 32, LABEL_W = 110, VALUE_W = 120;
  for (let i = 0; i < rowCount; i++) {
    const y = i * ROW + 4;
    bars.push({ labelX: 0, labelY: y + 18, valueX: w - VALUE_W + 8, valueY: y + 18, valueAnchor: "start", barX: LABEL_W, barY: y, barW: w - LABEL_W - VALUE_W, barH: ROW - 8 });
  }
  return { width: w, height: rowCount * ROW + 8, narrow, bars };
}
