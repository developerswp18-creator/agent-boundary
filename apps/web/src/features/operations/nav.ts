import type { NavEntry } from "@/lib/nav";

/** Operations area navigation (owner: Atiya). */
export const operationsNav: readonly NavEntry[] = [
  { order: 10, href: "/app", label: "Overview", gate: ["GET", "/v1/metrics/summary"] },
  { order: 20, href: "/app/timeline", label: "Live timeline", gate: ["GET", "/v1/events/stream"] },
  { order: 30, href: "/app/tasks", label: "Tasks", gate: ["GET", "/v1/tasks"] },
  { order: 40, href: "/app/approvals", label: "Approvals", gate: ["GET", "/v1/approvals"] },
  { order: 50, href: "/app/policies", label: "Policies", gate: ["GET", "/v1/policies"] },
  { order: 60, href: "/app/registry", label: "Upstream registry", gate: ["GET", "/v1/upstreams"] },
  { order: 70, href: "/app/topology", label: "Topology", gate: ["GET", "/v1/topology"] },
  { order: 90, href: "/app/health", label: "Health and alerts", gate: ["GET", "/v1/alerts"] },
];
