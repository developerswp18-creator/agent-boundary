import Link from "next/link";
import { CAPABILITIES, CAPABILITIES_UPDATED } from "@/lib/capabilities.generated";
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

export default function Home() {
  const chips = CAPABILITIES.map((m) => ({ id: m.id, status: m.status }));
  return (
    <>
      <SceneHost modules={chips} />
      <main id="main" className="story">
        <header className="hero">
          <p className="eyebrow">Agent Boundary</p>
          <h1>Control what autonomous agents are allowed to do, and prove what they did.</h1>
          <p className="lede">An MCP-native execution control plane with task-scoped authority, deterministic enforcement and independently verifiable evidence.</p>
          <p><Link className="cta" href="/login">Operator sign in</Link> <a className="cta ghost" href="https://github.com/developerswp18-creator/agent-boundary" rel="noopener noreferrer">Source</a></p>
        </header>
        {BEATS.map((b) => (
          <section key={b.id} className="beat" aria-labelledby={`${b.id}-h`}>
            <h2 id={`${b.id}-h`}>{b.title}</h2>
            <p>{b.body}</p>
          </section>
        ))}
        <section className="beat wide" aria-labelledby="modules-h">
          <h2 id="modules-h">Twelve capabilities, labeled with what is actually verified.</h2>
          <p className="muted">Status is generated from the repository&apos;s capability record (updated {CAPABILITIES_UPDATED}). &ldquo;Backend verified&rdquo; means automated tests passed for that module&apos;s backend; it does not mean the module is finished.</p>
          <ul className="modules">
            {CAPABILITIES.map((m) => (
              <li key={m.id} data-status={m.status}>
                <span className="num">{m.id}</span>
                <strong>{m.name}</strong>
                <span className="chip">{m.status}</span>
                <span className="note">{m.note}</span>
              </li>
            ))}
          </ul>
        </section>
        <footer className="beat"><p className="muted">No security guarantee is claimed beyond the tests and limits recorded in the repository. This page makes no request to the operational API.</p></footer>
      </main>
    </>
  );
}
