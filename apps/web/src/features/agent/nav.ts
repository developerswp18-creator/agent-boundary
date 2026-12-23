import type { NavEntry } from "@/lib/nav";

/** Agent runtime and security analyst navigation (owner: Hamza). */
export const agentNav: readonly NavEntry[] = [
  { order: 100, href: "/app/agent-runs", label: "AI agent", gate: ["GET", "/v1/agent-runs"] },
  { order: 110, href: "/app/investigations", label: "Security analyst", gate: ["GET", "/v1/investigations"] },
];
