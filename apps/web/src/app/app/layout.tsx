"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError, setCsrf, type Me } from "@/lib/api";
import { Denied, Loading } from "@/components/ui";
import { allowedPath, navFor, visibleNav } from "@/lib/access";

import { SessionContext } from "@/lib/session";
import "@/features/operations/operations.css";
import "@/features/evidence/evidence.css";

/** Kept for existing pages that import it from "../layout". New code: import from "@/lib/session". */
export { useSession } from "@/lib/session";

export default function AppLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/v1/auth/me") });
  // Below 52rem the navigation is a disclosure (globals.css); it closes on every navigation.
  const [navOpen, setNavOpen] = useState(false);
  useEffect(() => setNavOpen(false), [path]);

  useEffect(() => {
    if (me.data) setCsrf(me.data.csrf_token);
    if (me.error instanceof ApiError && me.error.status === 401) router.replace("/login");
  }, [me.data, me.error, router]);

  if (!me.data) return <main id="main" className="content">{me.error && !(me.error instanceof ApiError && me.error.status === 401) ? <p className="err" role="alert">The service is unavailable.</p> : <Loading what="session" />}</main>;

  async function logout() {
    try {
      await api("/v1/auth/logout", { method: "POST" });
    } catch {
      /* the session may already be gone; leave either way */
    }
    router.replace("/login");
  }
  const nav = visibleNav(me.data);
  const allowed = allowedPath(me.data, path);
  // The section that governs this path, so detail pages (/app/tasks/<id>) mark their section.
  const current = navFor(path)?.href;

  return (
    <SessionContext.Provider value={me.data}>
      <div className="shell">
        <aside className="side" data-nav={navOpen ? "open" : "closed"} onKeyDown={(e) => { if (e.key === "Escape" && navOpen) setNavOpen(false); }}>
          <div className="side-top">
          <div className="brand">
            <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true" focusable="false">
              <path d="M13 1v24" stroke="#5ef2ff" strokeWidth="2" />
              <path d="M1 6h8m-8 7h8m-8 7h8" stroke="#93a2b5" strokeWidth="2" />
              <path d="M17 13h8" stroke="#5ef2ff" strokeWidth="2" />
            </svg>
            Agent Boundary
          </div>
            <button type="button" className="nav-toggle" aria-expanded={navOpen} aria-controls="main-nav" onClick={() => setNavOpen((v) => !v)}>
              <span className="bars" aria-hidden="true"><span /><span /><span /></span>
              Menu
            </button>
          </div>
          <nav id="main-nav" className="nav" aria-label="Main">
            {nav.map(({ href, label }) => (
              <Link key={href} href={href} aria-current={current === href ? "page" : undefined}>
                {label}
              </Link>
            ))}
          </nav>
          <div className="who">
            <div>{me.data.username}</div>
            <div className="mono">{me.data.roles.join(", ")}</div>
            <button onClick={logout} style={{ marginTop: "0.6rem" }}>
              Sign out
            </button>
          </div>
        </aside>
        <main id="main" className="content">
          {allowed ? children : <Denied what={navFor(path)?.label ?? "this page"} />}
        </main>
      </div>
    </SessionContext.Provider>
  );
}
