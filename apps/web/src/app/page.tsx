import Link from "next/link";
import { CAPABILITIES } from "@/lib/capabilities.generated";
import { SceneHost } from "@/components/scene/SceneHost";
import "@/features/story/story.css";

const BEATS = [
  {
    id: "problem",
    title: "Agents act. Something has to be able to say no.",
    body: "Autonomous agents call tools that read data and change systems. A prompt is advice to a model, and a standing role is wider than any single task. Neither stops an injected or confused agent.",
  },
  {
    id: "boundary",
    title: "A boundary that is computed, not requested.",
    body: "Every tool call passes one gateway. A deterministic policy evaluator decides allow, deny or hold for approval from the call, the task's grant and the active policy. A model never makes that decision.",
  },
  {
    id: "authority",
    title: "Authority that belongs to one task and expires with it.",
    body: "A grant names the tools, the argument limits and a call budget. It cannot exceed the policy, it can be revoked, and an approval applies to exactly the arguments a human reviewed.",
  },
  {
    id: "evidence",
    title: "Evidence you can check without trusting the operator.",
    body: "Each decision becomes an event in a hash chain with signed checkpoints. A standalone verifier checks an exported bundle offline. The ledger is tamper-evident, not immutable, and the limits are published.",
  },
] as const;

const FEATURES = [
  { tag: "GATEWAY", name: "MCP & Tool Execution Gateway", body: "Intercepts every agent tool call over Streamable HTTP with task-scoped capability grants and strict call budgets." },
  { tag: "POLICY", name: "Deterministic Policy Engine & Studio", body: "Evaluates allow, deny, and require_approval rules deterministically with versioned JSON-schema policies and live diffing." },
  { tag: "GUARDRAILS", name: "Runtime Guardrails & Credential Scrubbing", body: "Blocks unauthorized paths and SQL targets while redacting secrets before data leaves the boundary." },
  { tag: "APPROVALS", name: "Single-Use Human-in-the-Loop Approvals", body: "Pauses high-risk mutations in an operator approval queue and enforces one-time execution upon sign-off." },
  { tag: "LEDGER", name: "Tamper-Evident Cryptographic Ledger", body: "Chains every decision with RFC 8785 canonical SHA-256 hashes and Ed25519 signed checkpoints in an append-only store." },
  { tag: "VERIFIER", name: "Offline Independent Bundle Verifier", body: "Export signed .zip audit bundles and verify mathematical integrity anywhere via CLI (ab-verify) or in-browser WebCrypto." },
  { tag: "ANALYST", name: "Network-Isolated AI Security Analyst", body: "Investigates evidence trails through read-only gateway tools with validated citations and zero direct database access." },
  { tag: "TELEMETRY", name: "Real-Time Operations & Telemetry", body: "Live command center tracking task lifecycles, call latency probes, policy decisions, and agent topology." },
] as const;

export default function Home() {
  // The scene's node colours still follow the capability record; the cards below are product copy.
  const chips = CAPABILITIES.map((m) => ({ id: m.id, status: m.status }));
  return (
    <>
      <SceneHost modules={chips} />
      <main id="main" className="story">
        <header className="hero">
          <p className="eyebrow">Agent Boundary</p>
          <h1>Control what autonomous agents are allowed to do, and prove what they did.</h1>
          <p className="lede">An MCP-native execution control plane with task-scoped authority, deterministic enforcement and independently verifiable evidence.</p>
          <p><Link className="cta" href="/login">Operator sign in</Link> <Link className="cta ghost" href="/app/evidence/verify">Verify Evidence</Link></p>
        </header>
        {BEATS.map((b) => (
          <section key={b.id} className="beat" aria-labelledby={`${b.id}-h`}>
            <h2 id={`${b.id}-h`}>{b.title}</h2>
            <p>{b.body}</p>
          </section>
        ))}
        <section className="beat wide" aria-labelledby="modules-h">
          <h2 id="modules-h">One boundary. Every capability an agent platform needs to be trusted.</h2>
          <ul className="modules">
            {FEATURES.map((f) => (
              <li key={f.tag} data-tag={f.tag}>
                <span className="chip">{f.tag}</span>
                <strong>{f.name}</strong>
                <span className="note">{f.body}</span>
              </li>
            ))}
          </ul>
        </section>
        <footer className="beat closing" aria-labelledby="closing-h">
          <h2 id="closing-h">Put a verifiable boundary around your agents.</h2>
          <p><Link className="cta" href="/login">Operator sign in</Link> <Link className="cta ghost" href="/app/evidence/verify">Verify Evidence Offline</Link></p>
        </footer>
      </main>
    </>
  );
}
