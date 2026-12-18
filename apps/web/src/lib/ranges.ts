export const RANGES = [
  { key: "15m", label: "Last 15 minutes" },
  { key: "1h", label: "Last hour" },
  { key: "6h", label: "Last 6 hours" },
  { key: "24h", label: "Last 24 hours" },
  { key: "7d", label: "Last 7 days" },
] as const;
export type RangeKey = (typeof RANGES)[number]["key"];
export const DEFAULT_RANGE: RangeKey = "1h";
export const STORAGE_KEY = "ab.dashboard.range";

export function parseRange(v: string | null | undefined): RangeKey {
  return RANGES.some((r) => r.key === v) ? (v as RangeKey) : DEFAULT_RANGE;
}
