import { describe, expect, it } from "vitest";
import type { Envelope } from "../../src/lib/api";
import { mergeEvents } from "../../src/lib/events";

const ev = (seq: number): Envelope => ({
  id: `id-${seq}`, seq, type: "test", occurred_at: "2026-01-01T00:00:00.000000Z",
  task_id: null, call_id: null, trace_id: "0".repeat(32), actor: { kind: "system", id: "t" }, payload: {},
});

describe("mergeEvents", () => {
  it("keeps ascending order and removes duplicates by sequence number", () => {
    const merged = mergeEvents([ev(3), ev(1)], [ev(2), ev(3), ev(4)]);
    expect(merged.map((e) => e.seq)).toEqual([1, 2, 3, 4]);
  });
  it("is idempotent when a stream replays events after a reconnect", () => {
    const once = mergeEvents([], [ev(1), ev(2)]);
    expect(mergeEvents(once, [ev(1), ev(2)])).toEqual(once);
  });
  it("bounds the window to the most recent events", () => {
    const many = Array.from({ length: 50 }, (_, i) => ev(i + 1));
    const merged = mergeEvents([], many, 10);
    expect(merged.map((e) => e.seq)).toEqual(Array.from({ length: 10 }, (_, i) => i + 41));
  });
});
