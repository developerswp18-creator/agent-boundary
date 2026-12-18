import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api";
import { describeError, shouldRetry } from "@/lib/errors";

describe("error descriptions", () => {
  it("separates 401 from 403", () => {
    const a = describeError(new ApiError(401, "unauthenticated", "x"));
    const b = describeError(new ApiError(403, "forbidden", "forbidden"));
    expect(a.kind).toBe("unauthenticated");
    expect(b.kind).toBe("forbidden");
    expect(b.title).not.toMatch(/forbidden: forbidden/);
    expect(b.retryable).toBe(false);
    expect(a.retryable).toBe(false);
  });
  it("explains conflicts and server errors", () => {
    expect(describeError(new ApiError(409, "approval_not_pending", "approval is approved")).detail).toMatch(/already decided/);
    expect(describeError(new ApiError(503, "x", "boom")).retryable).toBe(true);
  });
  it("describes network failures", () => {
    expect(describeError(new TypeError("fetch failed")).kind).toBe("network");
  });
  it("never retries client errors", () => {
    expect(shouldRetry(0, new ApiError(403, "forbidden", ""))).toBe(false);
    expect(shouldRetry(0, new ApiError(401, "x", ""))).toBe(false);
    expect(shouldRetry(0, new ApiError(500, "x", ""))).toBe(true);
    expect(shouldRetry(1, new ApiError(500, "x", ""))).toBe(false);
  });
});
