"use client";

import { useEffect, useRef, useState } from "react";
import type { Envelope } from "./api";

export const MAX_WINDOW = 2000;

/** Merge incoming events into an ascending list, de-duplicating by seq and bounding the window. */
export function mergeEvents(existing: Envelope[], incoming: Envelope[], max = MAX_WINDOW): Envelope[] {
  const bySeq = new Map<number, Envelope>();
  for (const e of existing) bySeq.set(e.seq, e);
  for (const e of incoming) bySeq.set(e.seq, e);
  const merged = [...bySeq.values()].sort((a, b) => a.seq - b.seq);
  return merged.length > max ? merged.slice(merged.length - max) : merged;
}

export type StreamStatus = "connecting" | "live" | "disconnected";

/**
 * Subscribes to the persisted event stream with cursor resume (CC-01).
 * The browser's EventSource resends the last event id on reconnect; we also track the cursor.
 */
export function useEventStream(after: number | null, taskId?: string) {
  const [events, setEvents] = useState<Envelope[]>([]);
  const [status, setStatus] = useState<StreamStatus>("connecting");
  const cursor = useRef<number>(after ?? 0);

  useEffect(() => {
    if (after === null) return;
    cursor.current = after;
    let es: EventSource | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let backoff = 1000;
    let closed = false;

    const connect = () => {
      const qs = new URLSearchParams({ after: String(cursor.current) });
      if (taskId) qs.set("task_id", taskId);
      es = new EventSource(`/v1/events/stream?${qs.toString()}`);
      es.onopen = () => {
        backoff = 1000;
        setStatus("live");
      };
      es.addEventListener("ab", (msg) => {
        const env = JSON.parse((msg as MessageEvent<string>).data) as Envelope;
        cursor.current = Math.max(cursor.current, env.seq);
        setEvents((prev) => mergeEvents(prev, [env]));
      });
      es.onerror = () => {
        es?.close();
        setStatus("disconnected");
        if (!closed) {
          timer = setTimeout(connect, backoff + Math.random() * 300);
          backoff = Math.min(backoff * 2, 30000);
        }
      };
    };
    connect();
    return () => {
      closed = true;
      es?.close();
      if (timer) clearTimeout(timer);
    };
  }, [after, taskId]);

  return { events, status };
}
