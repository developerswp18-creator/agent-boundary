/**
 * Permission-aware rendering. The server is the only authority: `/v1/auth/me` returns, for the
 * signed-in operator, which declared routes the server will accept (computed from the same
 * declarations that enforce authorization). The UI binds to those route keys and keeps no
 * role lists of its own. Every request is still checked by the server.
 */
import type { Me } from "./api";

export type Gate = readonly [method: string, route: string];

export function can(me: Pick<Me, "access"> | null | undefined, gate: Gate): boolean {
  const access = me?.access;
  if (!access) return false; // unknown means not shown, never granted
  return access[`${gate[0].toUpperCase()} ${gate[1]}`] === true;
}

export type NavItem = { href: string; label: string; gate: Gate };

/** The route each page needs in order to be useful. */
export const NAV: readonly NavItem[] = [
  { href: "/app", label: "Overview", gate: ["GET", "/v1/metrics/summary"] },
  { href: "/app/timeline", label: "Live timeline", gate: ["GET", "/v1/events/stream"] },
  { href: "/app/tasks", label: "Tasks", gate: ["GET", "/v1/tasks"] },
  { href: "/app/approvals", label: "Approvals", gate: ["GET", "/v1/approvals"] },
  { href: "/app/policies", label: "Policies", gate: ["GET", "/v1/policies"] },
  { href: "/app/registry", label: "Upstream registry", gate: ["GET", "/v1/upstreams"] },
  { href: "/app/topology", label: "Topology", gate: ["GET", "/v1/topology"] },
  { href: "/app/evidence", label: "Evidence", gate: ["GET", "/v1/evidence/status"] },
  { href: "/app/health", label: "Health and alerts", gate: ["GET", "/v1/alerts"] },
];

export function visibleNav(me: Pick<Me, "access"> | null | undefined): NavItem[] {
  return NAV.filter((n) => can(me, n.gate));
}

/** The nav item that governs a path, longest prefix first, or undefined for unknown paths. */
export function navFor(path: string): NavItem | undefined {
  return [...NAV].sort((a, b) => b.href.length - a.href.length).find((n) => (n.href === "/app" ? path === "/app" : path === n.href || path.startsWith(`${n.href}/`)));
}

export function allowedPath(me: Pick<Me, "access"> | null | undefined, path: string): boolean {
  const n = navFor(path);
  return n ? can(me, n.gate) : true;
}
