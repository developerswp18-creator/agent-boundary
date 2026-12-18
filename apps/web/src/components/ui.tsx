import type { ReactNode } from "react";
import { ApiError } from "@/lib/api";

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
  const msg = error instanceof ApiError ? `${error.code}: ${error.message}` : String(error);
  return (
    <div className="empty err" role="alert">
      {msg} {retry && <button onClick={retry}>Retry</button>}
    </div>
  );
}

export function Json({ value }: { value: unknown }) {
  return <pre>{JSON.stringify(value, null, 2)}</pre>;
}
