import { describe, expect, it } from "vitest";
import { buildStateModel, gatewayCells, latencyCells, toneFor, UNAVAILABLE, usToMs } from "@/lib/operationMetrics";

describe("buildStateModel", () => {
  it("orders known states first, then unknown alphabetically", () => {
    const m = buildStateModel({ zeta: 1, denied: 2, delivered: 5, alpha: 1, held: 3 }, 12);
    expect(m.rows.map((r) => r.state)).toEqual(["delivered", "held", "denied", "alpha", "zeta"]);
  });
  it("uses the backend total, not a browser sum, and keeps counts unchanged", () => {
    const m = buildStateModel({ delivered: 3, denied: 1 }, 4);
    expect(m.total).toBe(4);
    expect(m.max).toBe(3);
    expect(m.rows.map((r) => [r.state, r.count, r.share])).toEqual([["delivered", 3, "75.0%"], ["denied", 1, "25.0%"]]);
  });
  it("handles an empty range without dividing by zero", () => {
    const m = buildStateModel({ delivered: 0 }, 0);
    expect(m.rows[0]).toMatchObject({ count: 0, share: "0.0%" });
    expect(buildStateModel({}, 0)).toEqual({ total: 0, max: 0, rows: [] });
  });
  it("maps states to semantic tones", () => {
    expect([toneFor("delivered"), toneFor("denied"), toneFor("held"), toneFor("other")]).toEqual(["pass", "deny", "hold", "alert"]);
  });
});

describe("usToMs", () => {
  it("converts microseconds to milliseconds once", () => {
    expect(usToMs(1500)).toBe("1.5 ms");
    expect(usToMs(0)).toBe("0.0 ms");
    expect(usToMs(123456)).toBe("123.5 ms");
  });
  it("shows unavailable for null or non-finite values", () => {
    expect(usToMs(null)).toBe(UNAVAILABLE);
    expect(usToMs(undefined)).toBe(UNAVAILABLE);
    expect(usToMs(Number.NaN)).toBe(UNAVAILABLE);
  });
});

describe("latency and gateway cells", () => {
  it("shows API p50/p95/p99 as given", () => {
    expect(latencyCells({ samples: 3, p50: 2000, p95: null, p99: 9000, basis: "b" })).toEqual([
      { label: "p50", text: "2.0 ms" }, { label: "p95", text: UNAVAILABLE }, { label: "p99", text: "9.0 ms" },
    ]);
  });
  it("keeps gateway overhead separate with only its own fields", () => {
    expect(gatewayCells({ scope: "this process", samples: 1, p50_us: 40, p95_us: null })).toEqual([
      { label: "p50", text: "0.0 ms" }, { label: "p95", text: UNAVAILABLE },
    ]);
  });
});
