import { describe, expect, it } from "vitest";
import { canCancel, codeText, configNotice, runTone, stateLabel, timeline, usageText, type AgentConfig, type AgentRun, type RunStep } from "@/features/agent/model";

const cfg = (over: Partial<AgentConfig>): AgentConfig => ({ enabled: false, configured: false, provider: "groq", model: null, endpoint_host: null, reason: "The agent runtime is disabled (AB_AGENT_ENABLED is not true).", limits: {}, ...over });

const run = (over: Partial<AgentRun> = {}): AgentRun => ({
  id: "r1", task_id: "t1", agent_id: "a1", agent: "agent", created_by: "op1", created_by_username: "dev-issuer", objective: "o", state: "awaiting_approval", code: null,
  provider: "groq", model: "openai/gpt-oss-120b", limits: { max_model_requests: 8, max_tool_calls: 6 },
  usage: { model_requests: 2, tool_calls: 1, prompt_tokens: null, completion_tokens: null }, cancel_requested: false, approval_id: null, final_answer: null,
  deadline_at: null, created_at: null, updated_at: null, finished_at: null, task: { state: "active", budget: 10, calls_used: 1, expires_at: null }, recoveries: 0, terminal: false, ...over,
});

const step = (seq: number, kind: RunStep["kind"], status: string, detail: Record<string, unknown>, call_id: string | null = null): RunStep => ({ seq, kind, status, detail, call_id, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" });

describe("agent runtime view model", () => {
  it("reports the server's configuration honestly", () => {
    expect(configNotice(undefined).ready).toBe(false);
    const off = configNotice(cfg({}));
    expect(off.ready).toBe(false);
    expect(off.title).toBe("Agent runtime is turned off");
    expect(off.detail).toContain("AB_AGENT_ENABLED");
    expect(configNotice(cfg({ enabled: true, reason: "No provider API key is configured" })).title).toBe("Agent runtime is not fully configured");
    const on = configNotice(cfg({ enabled: true, configured: true, model: "openai/gpt-oss-120b", endpoint_host: "api.groq.com", reason: null }));
    expect(on).toMatchObject({ ready: true, title: "Model openai/gpt-oss-120b via api.groq.com" });
  });

  it("labels every run state and gives terminal failures a deny or alert tone", () => {
    for (const s of ["queued", "awaiting_model", "awaiting_tool", "awaiting_approval", "completed", "denied", "cancelled", "expired", "failed", "outcome_unknown"]) {
      expect(stateLabel(s)).not.toBe(s);
    }
    expect(runTone("completed")).toBe("ok");
    expect(runTone("denied")).toBe("deny");
    expect(runTone("outcome_unknown")).toBe("alert");
    expect(runTone("awaiting_approval")).toBe("hold");
    expect(codeText("worker_lost_during_tool_call")).toContain("not retried");
    expect(codeText("something_new")).toBe("something_new");
    expect(codeText(null)).toBeNull();
  });

  it("builds the timeline from stored steps only", () => {
    const items = timeline([
      step(1, "objective", "recorded", { objective: "Write a note" }),
      step(2, "model", "tool_request", { content: "", tool_calls: ["filesystem__write_file"], prompt_tokens: 10, completion_tokens: 4, duration_ms: 300, attempts: 1 }),
      step(3, "tool", "awaiting_approval", { tool: "filesystem__write_file", arguments: { path: "/scratch/a" }, code: "approval_required", approval_id: "ap1" }, "c1"),
      step(4, "tool", "rejected", { tool: "shell__exec", code: "unknown_tool", where: "" }),
      step(5, "error", "cancelled", { state: "cancelled", code: "cancelled_by_operator" }),
    ]);
    expect(items.map((i) => i.title)).toEqual(["Objective", "Model requested tools", "filesystem__write_file: held for approval", "shell__exec: not sent: invalid request", "Run ended: Cancelled"]);
    expect(items[1]?.lines).toEqual(["Requested: filesystem__write_file", "10 prompt tokens · 4 completion tokens · 300 ms"]);
    expect(items[2]).toMatchObject({ callId: "c1", approvalId: "ap1", tone: "hold" });
    expect(items[2]?.lines[0]).toBe('{"path":"/scratch/a"}');
    expect(items[4]?.lines).toEqual(["An operator cancelled the run."]);
  });

  it("offers cancel only to the run's operator or an admin, and only while live", () => {
    expect(canCancel(run(), { id: "op1", roles: ["task_issuer"] })).toBe(true);
    expect(canCancel(run(), { id: "op2", roles: ["task_issuer"] })).toBe(false);
    expect(canCancel(run(), { id: "op2", roles: ["admin"] })).toBe(true);
    expect(canCancel(run({ terminal: true, state: "completed" }), { id: "op1", roles: ["task_issuer"] })).toBe(false);
    expect(canCancel(run({ cancel_requested: true }), { id: "op1", roles: ["task_issuer"] })).toBe(false);
  });

  it("describes usage without inventing token counts", () => {
    expect(usageText(run())).toBe("2/8 model requests · 1/6 tool calls · tokens not reported");
    expect(usageText(run({ usage: { model_requests: 1, tool_calls: 0, prompt_tokens: 20, completion_tokens: 5 } }))).toContain("20 + 5 tokens");
  });
});
