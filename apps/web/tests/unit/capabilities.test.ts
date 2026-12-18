import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { CAPABILITIES } from "../../src/lib/capabilities.generated";

const source = JSON.parse(readFileSync(resolve(__dirname, "../../../../docs/product/capability-status.json"), "utf8")) as {
  modules: { id: string; name: string; status: string }[];
};

describe("narrative capability chips", () => {
  it("equal the repository's capability record, so the site cannot claim more", () => {
    expect(CAPABILITIES.map((m) => [m.id, m.name, m.status])).toEqual(source.modules.map((m) => [m.id, m.name, m.status]));
  });
  it("lists exactly twelve modules with a permitted status", () => {
    expect(CAPABILITIES).toHaveLength(12);
    for (const m of CAPABILITIES) expect(["planned", "in progress", "backend verified"]).toContain(m.status);
  });
  it("never marks an unbuilt module as verified", () => {
    for (const id of ["05", "07", "09", "12"]) expect(CAPABILITIES.find((m) => m.id === id)?.status).toBe("planned");
  });
});
