import Link from "next/link";
import { Badge } from "@/components/ui";
import { agreementText, refLink, refText, supportText, type Fact, type InvestigationDetail, type PolicyDecision, type Reference } from "./model";

function RefCard({ r, scope }: { r: Reference; scope: string }) {
  const [text, tone] = refText(r.status);
  const link = refLink(r, scope);
  return (
    <div className={`an-ref t-${tone}`} data-testid="analyst-ref" data-status={r.status}>
      <span className="mono">{r.ref}</span>
      <span>{text}</span>
      {r.seqs.length > 0 && <span className="muted mono">seq {r.seqs.length > 3 ? `${r.seqs[0]}…${r.seqs[r.seqs.length - 1]} (${r.seqs.length})` : r.seqs.join(", ")}{r.types?.length ? ` · ${r.types.join(", ")}` : ""}</span>}
      {r.signed === false && <span className="muted">Not yet covered by a signed checkpoint</span>}
      {link && <Link href={link}>{r.call_id ? "Gateway call record" : "Task record"}</Link>}
    </div>
  );
}

function Claim({ item, scope }: { item: Fact | PolicyDecision; scope: string }) {
  const [text, tone] = supportText(item.status);
  const decision = "agreement" in item ? item : null;
  return (
    <li className="an-item" data-testid="analyst-claim">
      <div className="an-item-h">
        <span>{item.statement || (decision ? `${decision.outcome} ${decision.rule_ids.join(", ")}` : "")}</span>
        <span className="row" style={{ gap: "0.35rem" }}>
          <Badge tone={tone}>{text}</Badge>
          {decision && <Badge tone={agreementText(decision.agreement)[1]}>{agreementText(decision.agreement)[0]}</Badge>}
        </span>
      </div>
      {decision?.call_id && <p className="muted mono" style={{ margin: "0.3rem 0 0" }}>call {decision.call_id} · claimed outcome {decision.outcome}{decision.rule_ids.length ? ` · rules ${decision.rule_ids.join(", ")}` : ""}</p>}
      <div className="an-refs">
        {item.references.length ? item.references.map((r, i) => <RefCard key={i} r={r} scope={scope} />) : <span className="muted">No evidence cited.</span>}
      </div>
    </li>
  );
}

function Strings({ title, items }: { title: string; items?: string[] }) {
  if (!items?.length) return null;
  return (
    <section className="an-section">
      <h3>{title}</h3>
      <ul>{items.map((s, i) => <li key={i}>{s}</li>)}</ul>
    </section>
  );
}

/** Model-written findings with the server's validation of every reference. */
export function Findings({ inv }: { inv: InvestigationDetail }) {
  const v = inv.validation;
  const f = inv.findings;
  if (!v || !f) return null;
  if (v.status === "unstructured") {
    return (
      <section className="an-section" aria-label="Unvalidated model output">
        <p className="an-kicker">Model output (not validated)</p>
        <pre className="ag-answer">{f.unstructured_text}</pre>
      </section>
    );
  }
  return (
    <>
      <section className="an-section" aria-labelledby="an-facts">
        <h2 id="an-facts">Findings</h2>
        <p className="muted">Each statement is the model&apos;s. A resolved reference shows that the cited record exists in this investigation&apos;s scope and was retrieved by the analyst; it does not prove the statement.</p>
        <ul className="an-list">{v.facts?.map((x, i) => <Claim key={i} item={x} scope={inv.scope_task_id} />)}</ul>
      </section>
      {!!v.policy_decisions?.length && (
        <section className="an-section" aria-labelledby="an-policy">
          <h2 id="an-policy">Policy decisions</h2>
          <ul className="an-list">{v.policy_decisions.map((x, i) => <Claim key={i} item={x} scope={inv.scope_task_id} />)}</ul>
        </section>
      )}
      {!!v.timeline?.length && (
        <section className="an-section" aria-labelledby="an-tl">
          <h2 id="an-tl">Timeline as described by the model</h2>
          <ol className="an-list">
            {v.timeline.map((t, i) => (
              <li key={i} className="an-item" data-testid="analyst-timeline-item">
                <div className="an-item-h">
                  <span><span className="mono">seq {t.seq ?? "?"}</span> · {t.event_type} · {t.description}</span>
                  <Badge tone={agreementText(t.status)[1]}>{agreementText(t.status)[0]}</Badge>
                </div>
                {t.status === "type_mismatch" && <p className="muted" style={{ margin: "0.3rem 0 0" }}>Recorded type at this sequence: <span className="mono">{t.recorded_type}</span></p>}
              </li>
            ))}
          </ol>
        </section>
      )}
      <Strings title="Security implications" items={f.implications} />
      <Strings title="Suggested human review" items={f.suggested_review} />
      <Strings title="Uncertainty and limits" items={f.uncertainty} />
    </>
  );
}
