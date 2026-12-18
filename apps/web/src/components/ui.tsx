import type { ReactNode } from "react";
import { describeError } from "@/lib/errors";

export function Badge({ tone = "info", children }: { tone?: "ok" | "deny" | "hold" | "info" | "alert"; children: ReactNode }) {
  return <span className={`badge t-${tone}`}>{children}</span>;
}

export function stateTone(state: string): "ok" | "deny" | "hold" | "info" | "alert" {
  if (["active", "delivered", "approved", "allow", "ready", "consumed", "backend verified", "published"].includes(state)) return "ok";
  if (["denied", "revoked", "rejected", "failed", "timed_out", "withheld", "down", "quarantined"].includes(state)) return "deny";
  if (["held", "pending", "executing", "in progress", "degraded", "draft"].includes(state)) return "hold";
  return "info";
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function Loading({ what }: { what: string }) {
  return (
    <p className="muted" role="status">
      Loading {what}…
    </p>
  );
}

export function ErrorBox({ error, retry }: { error: unknown; retry?: () => void }) {
  const d = describeError(error);
  return (
    <div className="empty err" role="alert">
      <strong>{d.title}.</strong> {d.detail}
      {retry && d.retryable && <button onClick={retry} style={{ marginLeft: "0.6rem" }}>Try again</button>}
      {d.kind === "unauthenticated" && <a href="/login" style={{ marginLeft: "0.6rem" }}>Sign in</a>}
      {d.code && d.code !== "error" && <div className="muted mono">Reference: {d.code}</div>}
    </div>
  );
}

export function Denied({ what }: { what: string }) {
  return (
    <section aria-labelledby="denied-h" className="empty" data-testid="permission-denied">
      <h1 id="denied-h">You do not have access to {what}</h1>
      <p>Your role does not include this area. The pages you can use are listed in the navigation.</p>
    </section>
  );
}

export function Json({ value }: { value: unknown }) {
  return <pre>{JSON.stringify(value, null, 2)}</pre>;
}
