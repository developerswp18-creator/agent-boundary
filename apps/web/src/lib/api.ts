export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

let csrfToken = "";
export function setCsrf(token: string): void {
  csrfToken = token;
}

type Init = Omit<RequestInit, "body"> & { json?: unknown; headers?: Record<string, string> };

/** Same-origin call to the operator API. Throws ApiError with the backend's error code. */
export async function api<T>(path: string, init: Init = {}): Promise<T> {
  const method = (init.method ?? (init.json !== undefined ? "POST" : "GET")).toUpperCase();
  const headers = new Headers(init.headers);
  if (method !== "GET") headers.set("X-CSRF-Token", csrfToken);
  let body: BodyInit | undefined;
  if (init.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json);
  }
  const res = await fetch(path, { ...init, method, headers, body, credentials: "same-origin", cache: "no-store" });
  if (!res.ok) {
    let code = "error";
    let message = res.statusText;
    try {
      const b = (await res.json()) as { detail?: { code?: string; detail?: string } | string };
      const d = typeof b.detail === "object" && b.detail ? b.detail : {};
      code = d.code ?? code;
      message = d.detail || d.code || (typeof b.detail === "string" ? b.detail : message);
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, code, message);
  }
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("json") ? await res.json() : await res.blob()) as T;
}

export type Envelope = {
  id: string;
  seq: number;
  type: string;
  occurred_at: string;
  task_id: string | null;
  call_id: string | null;
  trace_id: string;
  actor: { kind: string; id: string };
  payload: Record<string, unknown>;
};

export type Me = {
  id: string;
  username: string;
  roles: string[];
  csrf_token: string;
  /** "METHOD /route/template" -> whether the server will accept it for this operator. */
  access?: Record<string, boolean>;
};
export type Task = {
  id: string;
  agent: string;
  state: string;
  budget: number;
  calls_used: number;
  created_at: string;
  expires_at: string;
  objective: string;
  grant?: unknown;
  grant_hash?: string;
  revoke_reason?: string | null;
};
export type Approval = {
  id: string;
  origin_call_id: string;
  task_id: string;
  tool: string;
  arguments: Record<string, unknown>;
  rule_ids: string[];
  state: string;
  requested_at: string;
  expires_at: string;
  decided_by: string | null;
  decided_at?: string | null;
  note: string | null;
  agent?: string | null;
  task_state?: string | null;
  decided_by_username?: string | null;
  seconds_remaining?: number | null;
  policy_decision?: { outcome: string; reasons: unknown; policy_version_id: string | null; ir_hash: string | null } | null;
  consumed_at?: string | null;
  consumed_by_call_id?: string | null;
};
