import type { NavEntry } from "@/lib/nav";

/** Evidence area navigation (owner: Gulshair). Orders 80 to 89 are reserved for this area. */
export const evidenceNav: readonly NavEntry[] = [
  { order: 80, href: "/app/evidence", label: "Evidence", gate: ["GET", "/v1/evidence/status"] },
];
