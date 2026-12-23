/**
 * Agent runtime view model (owner: Hamza). Types mirror the /v1/agent-runs responses
 * (apps/api/src/agent_boundary/api/routers/agent.py); the helpers here are pure so they are
 * unit tested. Nothing here invents data: every label is derived from a server field.
 */

export type RunState =
  | "queued"
  | "awaiting_model"
  | "awaiting_tool"
  | "awaiting_approval"
  | "completed"
  | "denied"
  | "cancelled"
  | "expired"
  | "failed"
  | "outcome_unknown";

export type AgentConfig = {
  enabled: boolean;
  configured: boolean;
  provider: string;
  model: string | null;
  endpoint_host: string | null;
  reason: string | null;
  limits: Record<string, number>;
};

export type AgentRun = {
  id: string;
  task_id: string;
  agent_id: string;
  agent: string;
  created_by: string;
  created_by_username: string;
  objective: string;
  state: RunState;
  code: string | null;
  provider: string;
  model: string;
  limits: { max_model_requests: number; max_tool_calls: number };
  usage: { model_requests: number; tool_calls: number; prompt_tokens: number | null; completion_tokens: number | null };
  cancel_requested: boolean;
  approval_id: string | null;
  final_answer: string | null;
  deadline_at: string | null;
  created_at: string | null;
  updated_at: string | null;
  finished_at: string | null;
  task: { state: string; budget: number; calls_used: number; expires_at: string | null };
  recoveries: number;
  terminal: boolean;
};

export type RunStep = {
  seq: number;
  kind: "objective" | "model" | "tool" | "approval" | "final" | "error";
  status: string;
  detail: Record<string, unknown>;
  call_id: string | null;
  created_at: string;
  updated_at: string;
};

export type TaskChoice = {
  task_id: string;
  agent: string;
  objective: string;
  budget: number;
  calls_used: number;
  remaining: number;
  expires_at: string;
  tools: { name: string; available: boolean; status: string; description: string | null }[];
  has_live_run: boolean;
};

export type Tone = "ok" | "deny" | "hold" | "info" | "alert";

const STATE_TEXT: Record<RunState, string> = {
  queued: "Queued",
  awaiting_model: "Waiting for the model",
  awaiting_tool: "Running a tool call",
  awaiting_approval: "Waiting for approval",
  completed: "Completed",
  denied: "Denied",
  cancelled: "Cancelled",
  expired: "Expired",
  failed: "Failed",
  outcome_unknown: "Outcome unknown",
};

export function stateLabel(state: string): string {
  return STATE_TEXT[state as RunState] ?? state;
}

export function runTone(state: string): Tone {
  if (state === "completed") return "ok";
  if (state === "denied" || state === "failed") return "deny";
  if (state === "outcome_unknown") return "alert";
  if (state === "awaiting_approval" || state === "awaiting_tool" || state === "awaiting_model" || state === "queued") return "hold";
  return "info";
}

/** Short explanations for the run end codes the server can return. Unknown codes are shown as-is. */
const CODE_TEXT: Record<string, string> = {
  cancelled_by_operator: "An operator cancelled the run.",
  task_expired: "The task expired.",
  run_deadline: "The run reached its time limit.",
  budget_exhausted: "The task's call budget is used up.",
  task_revoked: "The task was revoked.",
  task_not_active: "The task is no longer active.",
  model_request_budget_exhausted: "The run reached its model request limit.",
  tool_call_outcome_unknown: "A tool call was interrupted; whether it ran is unknown. It was not retried.",
  worker_lost_during_tool_call: "The worker stopped during a tool call; whether it ran is unknown. It was not retried.",
  worker_lost: "The worker stopped repeatedly while waiting for the model.",
  gateway_unreachable: "The runner could not reach the governed gateway.",
  provider_not_configured: "The model provider is not configured.",
  provider_auth_failed: "The model provider rejected the configured API key.",
  model_or_endpoint_not_found: "The configured model or endpoint does not exist.",
  rate_limited: "The model provider rate-limited the run.",
  provider_timeout: "The model provider did not answer in time.",
  provider_unreachable: "The model provider could not be reached.",
  provider_unavailable: "The model provider returned server errors.",
  malformed_response: "The model provider returned a reply that could not be read.",
  empty_response: "The model returned an empty reply.",
  response_too_large: "The model reply exceeded the size limit.",
  invalid_tool_call_generated: "The model kept producing invalid tool calls.",
  request_rejected: "The model provider rejected the request.",
  request_too_large: "The conversation exceeded the provider's request size.",
  unexpected_redirect: "The provider endpoint redirected; redirects are not followed.",
  unsupported_tool_type: "The model asked for a provider-hosted tool, which is not allowed.",
  approval_state_missing: "The approval for this run could not be found.",
  runtime_error: "The runner failed unexpectedly.",
};

export function codeText(code: string | null | undefined): string | null {
  if (!code) return null;
  return CODE_TEXT[code] ?? code;
}

/** What the operator should know about the provider setup. */
export function configNotice(cfg: AgentConfig | undefined): { ready: boolean; title: string; detail: string } {
  if (!cfg) return { ready: false, title: "Checking configuration", detail: "" };
  if (cfg.configured) {
    return { ready: true, title: `Model ${cfg.model ?? "?"} via ${cfg.endpoint_host ?? cfg.provider}`, detail: `Provider type: ${cfg.provider}.` };
  }
  return {
    ready: false,
    title: cfg.enabled ? "Agent runtime is not fully configured" : "Agent runtime is turned off",
    detail: cfg.reason ?? "The server did not report a reason.",
  };
}

export type TimelineItem = {
  seq: number;
  kind: RunStep["kind"];
  title: string;
  tone: Tone;
  status: string;
  lines: string[];
  callId: string | null;
  approvalId: string | null;
  at: string;
};

const TOOL_STATUS: Record<string, [string, Tone]> = {
  pending: ["queued", "hold"],
  in_flight: ["sent to the gateway", "hold"],
  ok: ["allowed and executed", "ok"],
  error: ["refused or failed", "deny"],
  rejected: ["not sent: invalid request", "deny"],
  awaiting_approval: ["held for approval", "hold"],
  approved: ["approved, repeated below", "ok"],
  expired: ["approval expired", "deny"],
  outcome_unknown: ["outcome unknown", "alert"],
  not_started: ["not started", "info"],
};

function str(v: unknown): string | null {
  return typeof v === "string" && v ? v : null;
}

/** One timeline row per stored step. Text comes from the step payloads only. */
export function timeline(steps: RunStep[]): TimelineItem[] {
  return steps.map((s) => {
    const d = s.detail;
    const base = { seq: s.seq, kind: s.kind, status: s.status, callId: s.call_id, approvalId: null as string | null, at: s.created_at };
    if (s.kind === "objective") return { ...base, title: "Objective", tone: "info" as Tone, lines: [str(d.objective) ?? ""] };
    if (s.kind === "model") {
      const calls = Array.isArray(d.tool_calls) ? (d.tool_calls as string[]) : [];
      const lines: string[] = [];
      const content = str(d.content);
      if (content) lines.push(content);
      if (calls.length) lines.push(`Requested: ${calls.join(", ")}`);
      const meta = [
        typeof d.prompt_tokens === "number" ? `${d.prompt_tokens} prompt tokens` : null,
        typeof d.completion_tokens === "number" ? `${d.completion_tokens} completion tokens` : null,
        typeof d.duration_ms === "number" ? `${d.duration_ms} ms` : null,
        typeof d.attempts === "number" && d.attempts > 1 ? `${d.attempts} attempts` : null,
      ].filter(Boolean);
      if (meta.length) lines.push(meta.join(" · "));
      return { ...base, title: s.status === "answer" ? "Model answered" : "Model requested tools", tone: "info" as Tone, lines };
    }
    if (s.kind === "tool") {
      const [label, tone] = TOOL_STATUS[s.status] ?? [s.status, "info" as Tone];
      const lines: string[] = [];
      if (d.arguments !== undefined) lines.push(JSON.stringify(d.arguments));
      const code = str(d.code);
      if (code) lines.push(`Code: ${code}${str(d.where) ? ` at ${String(d.where)}` : ""}`);
      if (typeof d.duration_ms === "number") lines.push(`${d.duration_ms} ms`);
      return { ...base, title: `${str(d.tool) ?? "tool"}: ${label}`, tone, lines, approvalId: str(d.approval_id) ?? str(d.retry_after_approval) };
    }
    const code = str(d.code);
    return {
      ...base,
      title: s.kind === "final" ? "Run completed" : `Run ended: ${stateLabel(String(d.state ?? s.status))}`,
      tone: s.kind === "final" ? "ok" : runTone(String(d.state ?? s.status)),
      lines: code ? [codeText(code) ?? code] : [],
    };
  });
}

/** Whether the signed-in operator may cancel this run (the server checks again). */
export function canCancel(run: AgentRun, me: { id: string; roles: string[] }): boolean {
  return !run.terminal && !run.cancel_requested && (run.created_by === me.id || me.roles.includes("admin"));
}

export function usageText(run: AgentRun): string {
  const u = run.usage;
  const tokens = u.prompt_tokens === null && u.completion_tokens === null ? "tokens not reported" : `${u.prompt_tokens ?? 0} + ${u.completion_tokens ?? 0} tokens`;
  return `${u.model_requests}/${run.limits.max_model_requests} model requests · ${u.tool_calls}/${run.limits.max_tool_calls} tool calls · ${tokens}`;
}
