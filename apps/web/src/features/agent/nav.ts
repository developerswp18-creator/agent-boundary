import type { NavEntry } from "@/lib/nav";

/** Agent runtime navigation (owner: Hamza). */
export const agentNav: readonly NavEntry[] = [
  { order: 100, href: "/app/agent-runs", label: "AI agent", gate: ["GET", "/v1/agent-runs"] },
];
