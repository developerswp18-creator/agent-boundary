import { describe, expect, it } from "vitest";
import { eventTone, formatDurationUs, formatTime, shortId } from "../../src/lib/format";

describe("format", () => {
  it("shortens ids and formats durations without inventing values", () => {
    expect(shortId("12345678-aaaa")).toBe("12345678");
    expect(shortId(null)).toBe("");
    expect(formatDurationUs(null)).toBe("");
    expect(formatDurationUs(250)).toBe("250 µs");
    expect(formatDurationUs(12500)).toBe("12.5 ms");
  });
  it("formats timestamps in UTC and passes through unparseable input", () => {
    expect(formatTime("2026-12-18T05:16:39.463234Z")).toContain("2026-12-18 05:16:39");
    expect(formatTime("not a time")).toBe("not a time");
  });
  it("derives tone only from recorded event type and outcome", () => {
    expect(eventTone("policy.decided", { outcome: "deny" })).toBe("deny");
    expect(eventTone("policy.decided", { outcome: "allow" })).toBe("ok");
    expect(eventTone("policy.decided", { outcome: "require_approval" })).toBe("hold");
    expect(eventTone("approval.requested", {})).toBe("hold");
    expect(eventTone("schema.drift_detected", {})).toBe("alert");
    expect(eventTone("mcp.tools_listed", {})).toBe("info");
  });
});
