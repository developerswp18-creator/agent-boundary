import { describe, expect, it } from "vitest";
import { allowedPath, can, navFor, NAV, visibleNav } from "@/lib/access";

const me = (access: Record<string, boolean> | undefined) => ({ access });

describe("access map", () => {
  it("grants nothing when the map is missing", () => {
    expect(can(me(undefined), ["GET", "/v1/tasks"])).toBe(false);
    expect(can(null, ["GET", "/v1/tasks"])).toBe(false);
    expect(visibleNav(me(undefined))).toEqual([]);
  });
  it("only grants what the server map says", () => {
    const m = me({ "GET /v1/tasks": true, "POST /v1/tasks": false });
    expect(can(m, ["GET", "/v1/tasks"])).toBe(true);
    expect(can(m, ["post", "/v1/tasks"])).toBe(false);
    expect(can(m, ["DELETE", "/v1/tasks"])).toBe(false);
  });
  it("hides navigation the server would refuse", () => {
    const m = me({ "GET /v1/metrics/summary": true, "GET /v1/upstreams": false, "GET /v1/tasks": true });
    expect(visibleNav(m).map((n) => n.label)).toEqual(["Overview", "Tasks"]);
  });
  it("maps nested paths to their section and denies direct visits to hidden ones", () => {
    expect(navFor("/app/tasks/abc")?.label).toBe("Tasks");
    expect(navFor("/app")?.label).toBe("Overview");
    const m = me({ "GET /v1/tasks": false });
    expect(allowedPath(m, "/app/tasks/abc")).toBe(false);
    expect(allowedPath(m, "/app/calls/xyz")).toBe(true); // not a nav section; the server decides
  });
  it("every nav item names a route key", () => {
    for (const n of NAV) expect(n.gate[1].startsWith("/v1/")).toBe(true);
  });
});
