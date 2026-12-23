import Link from "next/link";
import { Badge } from "@/components/ui";
import { formatTime } from "@/lib/format";
import { timeline, type RunStep } from "./model";

/** The stored steps of a run, in order. Model text is what the model returned as visible
 *  content; private reasoning is never requested or stored. */
export function RunTimeline({ steps }: { steps: RunStep[] }) {
  const items = timeline(steps);
  return (
    <ol className="ag-timeline" aria-label="Run steps">
      {items.map((it) => (
        <li key={it.seq} className="ag-step" data-testid="agent-step" data-kind={it.kind}>
          <span className="ag-step-n">#{it.seq}</span>
          <div>
            <div className="ag-step-t">
              <span>{it.title}</span>
              <Badge tone={it.tone}>{it.status}</Badge>
              <span className="muted mono">{formatTime(it.at)}</span>
            </div>
            {it.lines.map((l, i) => <p key={i} className={`ag-step-l${it.kind === "tool" ? " mono" : ""}`}>{l}</p>)}
            {(it.callId || it.approvalId) && (
              <div className="ag-step-links">
                {it.callId && <Link href={`/app/calls/${it.callId}`}>Gateway call record</Link>}
                {it.approvalId && <Link href="/app/approvals">Approvals</Link>}
              </div>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}
