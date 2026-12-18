"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type Envelope } from "@/lib/api";
import { useEventStream } from "@/lib/events";
import { eventTone, formatTime, shortId } from "@/lib/format";
import { Badge, Empty, Json, Loading } from "@/components/ui";

export default function Timeline() {
  const head = useQuery({ queryKey: ["head"], queryFn: () => api<{ ledger_head: number }>("/v1/metrics/summary") });
  const after = head.data ? Math.max(0, head.data.ledger_head - 150) : null;
  const { events, status } = useEventStream(after);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<Envelope | null>(null);
  const [announce, setAnnounce] = useState("");

  const shown = useMemo(
    () => events.filter((e) => !filter || e.type.includes(filter) || (e.task_id ?? "").startsWith(filter)).slice().reverse(),
    [events, filter],
  );

  useEffect(() => {
    const t = setInterval(() => setAnnounce(`${events.length} events loaded`), 5000);
    return () => clearInterval(t);
  }, [events.length]);

  if (head.isLoading) return <Loading what="ledger position" />;
  return (
    <>
      <h1>Live timeline</h1>
      <p className="muted">
        <span className={`status-dot ${status}`} aria-hidden="true" />
        Stream: <strong>{status}</strong>. Events are read from the persisted ledger; reconnects resume from the last sequence number.
      </p>
      <div className="sr" role="status" aria-live="polite">{announce}</div>
      <label htmlFor="filter">Filter by event type or task id prefix</label>
      <input id="filter" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="e.g. policy.decided" />
      <h2>Events (newest first)</h2>
      {shown.length === 0 ? (
        <Empty>{status === "live" ? "No events match yet. Events appear here as agents act." : "Waiting for the stream."}</Empty>
      ) : (
        <div className="table-wrap" style={{ maxHeight: "28rem" }}>
          <table aria-label="Ledger events">
            <thead><tr><th>Seq</th><th>Time</th><th>Type</th><th>Task</th><th>Call</th><th>Detail</th></tr></thead>
            <tbody>
              {shown.map((e) => (
                <tr key={e.seq} className={selected?.seq === e.seq ? "sel" : ""} data-testid="event-row" data-seq={e.seq}>
                  <td className="mono">{e.seq}</td>
                  <td className="mono">{formatTime(e.occurred_at)}</td>
                  <td><Badge tone={eventTone(e.type, e.payload)}>{e.type}</Badge></td>
                  <td className="mono">{e.task_id ? <Link href={`/app/tasks/${e.task_id}`}>{shortId(e.task_id)}</Link> : ""}</td>
                  <td className="mono">{e.call_id ? <Link href={`/app/calls/${e.call_id}`}>{shortId(e.call_id)}</Link> : ""}</td>
                  <td><button onClick={() => setSelected(e)} aria-label={`Show event ${e.seq}`}>Open</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {selected && (<><h2>Event {selected.seq}</h2><Json value={selected} /></>)}
    </>
  );
}
