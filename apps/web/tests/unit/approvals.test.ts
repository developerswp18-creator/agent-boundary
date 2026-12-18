import { describe, expect, it } from "vitest";
import { explain, formatRemaining, remaining } from "@/lib/approvals";

describe("approvals helpers", () => {
  it("counts down from the server figure, not the client clock", () => {
    expect(remaining({ state: "pending", seconds_remaining: 100 }, 1_000, 31_000)).toBe(70);
    expect(remaining({ state: "pending", seconds_remaining: 5 }, 0, 60_000)).toBe(0);
  });
  it("has no countdown for finished approvals", () => {
    expect(remaining({ state: "rejected", seconds_remaining: 100 }, 0, 0)).toBeNull();
  });
  it("formats", () => {
    expect(formatRemaining(0)).toBe("expired");
    expect(formatRemaining(45)).toBe("45 s");
    expect(formatRemaining(125)).toBe("2 min 5 s");
    expect(formatRemaining(3720)).toBe("1 h 2 min");
  });
  it("explains each state and warns when the task has ended", () => {
    expect(explain({ state: "rejected" })).toContain("no upstream");
    expect(explain({ state: "approved", task_state: "revoked" })).toContain("refused");
    expect(explain({ state: "weird" })).toContain("weird");
  });
});
