import { describe, expect, it } from "vitest";
import { buildStateModel, chartLayout, gatewayCells, latencyCells, orNa, toneFor, UNAVAILABLE, usToMs } from "@/lib/operationMetrics";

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

describe("orNa", () => {
  it("shows n/a for missing identifiers and keeps real values", () => {
    expect(orNa(null)).toBe("n/a");
    expect(orNa(undefined)).toBe("n/a");
    expect(orNa("")).toBe("n/a");
    expect(orNa("abc")).toBe("abc");
    expect(orNa("0123456789abcdef0123", 16)).toBe("0123456789abcdef");
  });
});

describe("chartLayout", () => {
  const CHAR_PX = 8; // conservative width of a 13px mono or sans glyph
  const label = "timed_out".length * CHAR_PX;
  const value = "99999 (100.0%)".length * CHAR_PX;
  for (const w of [320, 360, 390]) {
    it(`stacks at ${w}px without overlap or overflow`, () => {
      const l = chartLayout(w, 3);
      expect(l.narrow).toBe(true);
      expect(l.width).toBe(w);
      for (const b of l.bars) {
        expect(b.barX).toBe(0);
        expect(b.barX + b.barW).toBeLessThanOrEqual(w);
        expect(b.valueAnchor).toBe("end");
        expect(b.valueX).toBeLessThanOrEqual(w);
        expect(b.labelX + label).toBeLessThan(b.valueX - value);
        expect(b.barY).toBeGreaterThan(b.labelY);
      }
    });
  }
  it("uses label, bar and value columns at desktop width", () => {
    const l = chartLayout(1000, 2);
    expect(l.narrow).toBe(false);
    for (const b of l.bars) {
      expect(b.barX).toBeGreaterThanOrEqual(label);
      expect(b.valueX).toBeGreaterThanOrEqual(b.barX + b.barW);
      expect(b.valueX + value).toBeLessThanOrEqual(l.width);
    }
  });
  it("rows never overlap vertically", () => {
    for (const w of [320, 1000]) {
      const l = chartLayout(w, 4);
      for (let i = 1; i < l.bars.length; i++) expect(l.bars[i]!.labelY).toBeGreaterThan(l.bars[i - 1]!.barY + l.bars[i - 1]!.barH);
      expect(l.height).toBeGreaterThan(l.bars[3]!.barY + l.bars[3]!.barH);
    }
  });
});