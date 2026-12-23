/**
 * Security analyst view model (owner: Hamza). Types mirror /v1/investigations
 * (apps/api/src/agent_boundary/api/routers/analyst.py). Helpers are pure and unit tested.
 * Nothing here scores or invents findings: every label comes from a server field.
 */
import type { Tone } from "@/features/agent/model";

export const LABEL = "AI-generated analysis. Non-authoritative. Review the referenced evidence.";

export type Readiness = {
  ready: boolean;
  provider: { configured: boolean; model: string | null; endpoint_host: string | null; provider: string; reason: string | null };
  evidence_tools_missing: string[];
  policy_allows_evidence: boolean;
  reasons: string[];
  limits: Record<string, number>;
  label: string;
};

export type TargetChoice = {
  task_id: string;
  agent: string;
  state: string;
  objective: string;
  created_at: string;
  calls_used: number;
  budget: number;
  events: number;
  agent_runs: { id: string; state: string; created_at: string }[];
};

export type RefStatus = "resolved" | "resolved_not_retrieved" | "unresolved" | "after_snapshot" | "invalid_format" | "invalid_range";

export type Reference = { ref: string; status: RefStatus; seqs: number[]; types?: string[]; signed: boolean | null; call_id: string | null };

export type SupportStatus = "references_resolved" | "partially_resolved" | "unsupported";

export type Fact = { statement: string; citations: string[]; status: SupportStatus; references: Reference[] };
export type TimelineEntry = { seq: number | null; event_type: string; description: string; status: "matches_record" | "type_mismatch" | "unresolved"; recorded_type: string | null; signed?: boolean };
export type PolicyDecision = { call_id: string | null; outcome: string; rule_ids: string[]; statement: string; citations: string[]; status: SupportStatus; agreement: "matches_record" | "mismatch" | "unresolved" | "not_checked"; references: Reference[] };

export type Validation = {
  status: "validated" | "unstructured";
  facts?: Fact[];
  timeline?: TimelineEntry[];
  policy_decisions?: PolicyDecision[];
  reference_counts: Record<string, number>;
  unsupported_items: number;
  coverage?: { signed_through_seq: number; cited_unsigned_seqs: number[] };
};

export type Findings = {
  summary?: string;
  implications?: string[];
  suggested_review?: string[];
  uncertainty?: string[];
  unstructured_text?: string;
};

export type Investigation = {
  id: string;
  run_id: string;
  requested_by: string;
  requested_by_username: string;
  target: { kind: "task" | "agent_run"; id: string };
  scope_task_id: string;
  analyst_task_id: string;
  through_seq: number;
  validation: Validation | null;
  created_at: string;
  completed_at: string | null;
  state: string;
  code: string | null;
  question: string;
  model: string;
  provider: string;
  usage: { model_requests: number; max_model_requests: number; tool_calls: number; max_tool_calls: number; prompt_tokens: number | null; completion_tokens: number | null };
  cancel_requested: boolean;
  summary: string | null;
  finished_at: string | null;
  terminal: boolean;
  label: string;
};

export type RecordedEvent = { seq: number; id: string; type: string; call_id: string | null; occurred_at: string | null; event_hash: string; signed: boolean };

export type InvestigationDetail = Investigation & { findings: Findings | null; recorded: { events: RecordedEvent[]; limit: number; signed_through_seq: number } };

const REF_TEXT: Record<RefStatus, [string, Tone]> = {
  resolved: ["Record found in scope and seen by the analyst", "ok"],
  resolved_not_retrieved: ["Record exists, but the analyst never retrieved it", "hold"],
  unresolved: ["No such record in this investigation's scope", "deny"],
  after_snapshot: ["After the investigation's evidence snapshot", "deny"],
  invalid_format: ["Not a valid evidence reference", "deny"],
  invalid_range: ["Invalid or too wide sequence range", "deny"],
};

export function refText(status: string): [string, Tone] {
  return REF_TEXT[status as RefStatus] ?? [status, "info"];
}

const SUPPORT_TEXT: Record<SupportStatus, [string, Tone]> = {
  references_resolved: ["All references resolved", "ok"],
  partially_resolved: ["Some references did not resolve", "hold"],
  unsupported: ["Unsupported: no resolved reference", "deny"],
};

export function supportText(status: string): [string, Tone] {
  return SUPPORT_TEXT[status as SupportStatus] ?? [status, "info"];
}

export function agreementText(a: string): [string, Tone] {
  if (a === "matches_record") return ["Matches the recorded decision", "ok"];
  if (a === "mismatch" || a === "type_mismatch") return ["Disagrees with the record", "deny"];
  if (a === "unresolved") return ["Not found in scope", "deny"];
  return ["Not checked", "info"];
}

/** Where an operator can look at a reference. Only routes that exist in this app. */
export function refLink(r: Reference, scopeTaskId: string): string | null {
  if (r.call_id) return `/app/calls/${r.call_id}`;
  if (r.seqs.length && r.status !== "unresolved") return `/app/tasks/${scopeTaskId}`;
  return null;
}

/** Short counts for the header: how much of the analysis is backed by resolved references. */
export function coverageLine(v: Validation | null): string {
  if (!v) return "No findings yet.";
  if (v.status === "unstructured") return "The model did not return structured findings; nothing was validated.";
  const c = v.reference_counts;
  const total = Object.values(c).reduce((a, b) => a + b, 0);
  const ok = c.resolved ?? 0;
  const parts = [`${ok} of ${total} references resolved`];
  if (v.unsupported_items) parts.push(`${v.unsupported_items} unsupported ${v.unsupported_items === 1 ? "item" : "items"}`);
  const unsigned = v.coverage?.cited_unsigned_seqs.length ?? 0;
  if (unsigned) parts.push(`${unsigned} cited ${unsigned === 1 ? "event is" : "events are"} not yet covered by a signed checkpoint`);
  return parts.join(" · ");
}

export function canCancel(inv: Investigation, me: { id: string; roles: string[] }): boolean {
  return !inv.terminal && !inv.cancel_requested && (inv.requested_by === me.id || me.roles.includes("admin"));
}

/** Starting points for a question; the operator edits or replaces them. */
export const EXAMPLE_QUESTIONS = [
  "Why was this tool call denied?",
  "What did this agent actually execute?",
  "Which actions required human approval, and how were they decided?",
  "Did the agent exceed its granted authority?",
  "What happened after the task was revoked?",
  "Which execution failures require review?",
];
