import { configNotice, type AgentConfig } from "./model";

/** The provider state as the server reports it. Never shows or asks for credentials. */
export function ConfigNotice({ cfg }: { cfg: AgentConfig | undefined }) {
  const n = configNotice(cfg);
  return (
    <section className={`ag-notice${n.ready ? " ag-ready" : ""}`} aria-label="Agent configuration" data-testid="agent-config">
      <strong>{n.title}</strong>
      {n.detail && <p>{n.detail}</p>}
      {cfg && !cfg.configured && (
        <p className="muted">
          The server owner enables the runtime with AB_AGENT_ENABLED and configures the provider endpoint, model and API key on the server (see docs/engineering/agent-runtime.md). Keys are never entered in this browser.
        </p>
      )}
      {cfg?.configured && (
        <p className="muted mono">
          Limits per run: {cfg.limits.max_model_requests} model requests, {cfg.limits.max_tool_calls} tool calls, {cfg.limits.max_duration_s} s.
        </p>
      )}
    </section>
  );
}
