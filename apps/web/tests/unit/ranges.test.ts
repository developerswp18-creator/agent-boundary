import { describe, expect, it } from "vitest";
import { DEFAULT_RANGE, parseRange, RANGES } from "@/lib/ranges";

describe("dashboard ranges", () => {
  it("offers exactly the server-validated ranges", () => {
    expect(RANGES.map((r) => r.key)).toEqual(["15m", "1h", "6h", "24h", "7d"]);
  });
  it("falls back to the default for unknown or missing values", () => {
    expect(parseRange("3y")).toBe(DEFAULT_RANGE);
    expect(parseRange(null)).toBe(DEFAULT_RANGE);
    expect(parseRange("6h")).toBe("6h");
  });
});
