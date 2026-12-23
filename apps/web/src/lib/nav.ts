/**
 * Navigation registry (P-2). Each area contributes entries from a file it owns:
 *   features/operations/nav.ts  (Atiya)     features/evidence/nav.ts  (Gulshair)
 *   features/agent/nav.ts       (Hamza)
 * Entries are sorted by `order`, so areas never edit a shared list. An entry is shown only when
 * the server's access map allows its gate route (see lib/access.ts); add an entry only for a page
 * that exists and works.
 */
import { agentNav } from "@/features/agent/nav";
import { evidenceNav } from "@/features/evidence/nav";
import { operationsNav } from "@/features/operations/nav";

/** A route key the page needs: [HTTP method, route template exactly as declared on the server]. */
export type Gate = readonly [method: string, route: string];

export type NavItem = { href: string; label: string; gate: Gate };

/** Area entry. `order` decides the sidebar position; leave gaps (10, 20, ...) for later entries. */
export type NavEntry = NavItem & { order: number };

function assemble(...areas: readonly (readonly NavEntry[])[]): readonly NavItem[] {
  const all = areas.flat();
  const hrefs = new Set<string>();
  for (const e of all) {
    if (hrefs.has(e.href)) throw new Error(`duplicate navigation entry ${e.href}`);
    hrefs.add(e.href);
  }
  return [...all].sort((a, b) => a.order - b.order || a.href.localeCompare(b.href)).map(({ href, label, gate }) => ({ href, label, gate }));
}

export const NAV: readonly NavItem[] = assemble(operationsNav, evidenceNav, agentNav);
