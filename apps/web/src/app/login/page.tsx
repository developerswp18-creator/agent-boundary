"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError, setCsrf, type Me } from "@/lib/api";

type LoginResult = { username: string; roles: string[]; csrf_token: string };

export default function LoginPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [expired, setExpired] = useState(false);
  useEffect(() => setExpired(new URLSearchParams(window.location.search).get("expired") === "1"), []);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    try {
      const res = await api<LoginResult>("/v1/auth/login", {
        json: { username: String(form.get("username")), password: String(form.get("password")) },
      });
      setCsrf(res.csrf_token);
      router.replace("/app");
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? "Invalid username or password."
          : err instanceof ApiError && err.status === 429
            ? "Too many sign-in attempts. Wait a few minutes, then try again."
            : "Sign-in failed. The service may be unavailable.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <main id="main" className="card login">
      <p className="login-brand">
        <svg width="20" height="20" viewBox="0 0 26 26" aria-hidden="true" focusable="false">
          <path d="M13 1v24" stroke="#5ef2ff" strokeWidth="2" />
          <path d="M1 6h8m-8 7h8m-8 7h8" stroke="#93a2b5" strokeWidth="2" />
          <path d="M17 13h8" stroke="#5ef2ff" strokeWidth="2" />
        </svg>
        Agent Boundary
      </p>
      <h1>Sign in</h1>
      <p className="muted">Operator access to the Agent Boundary control plane.</p>
      {expired && <p role="status" data-testid="session-expired">Your session ended. Sign in again to continue.</p>}
      <form onSubmit={submit}>
        <label htmlFor="username">Username</label>
        <input id="username" name="username" autoComplete="username" required minLength={3} />
        <label htmlFor="password">Password</label>
        <input id="password" name="password" type="password" autoComplete="current-password" required />
        <div className="row" style={{ marginTop: "1rem" }}>
          <button className="primary" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </div>
        {error && (
          <p className="err" role="alert">
            {error}
          </p>
        )}
      </form>
    </main>
  );
}

export type { Me };
