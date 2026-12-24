// NF-02 / T-CC-14: occurred_at-to-render latency (approximation), method in docs/operations/event-timing.md.
// Report: docs/performance/nf02-latency.md. Probes are real `POST /v1/agents` calls (task_issuer) that the
// backend records as `agent.registered` ledger events. They run only against a disposable loopback stack.
import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { readFileSync } from "node:fs";

const credFile = process.env.E2E_CREDENTIALS;
const disposable = process.env.CI === "true" || process.env.NF02_DISPOSABLE === "1";
const WARMUP = 5;
const SAMPLES = Number(process.env.NF02_SAMPLES ?? 100);
const PROBE_TIMEOUT_MS = 5000;
const TARGET_P95_MS = 1000;

test.skip(!credFile, "E2E_CREDENTIALS not set: the latency probe needs the compose stack");
test.skip(!disposable, "NF-02 probes write ledger events; run only in CI or with NF02_DISPOSABLE=1 on a disposable stack");

type Env = { seq: number; type: string; occurred_at: string; payload: { name?: string } };

function password(user: string): string {
  const rows = Object.fromEntries(readFileSync(credFile as string, "utf8").split("\n").filter(Boolean).map((l) => l.split("\t") as [string, string]));
  const pw = rows[user];
  if (!pw) throw new Error(`no credentials row for ${user}`);
  return pw;
}

async function login(page: Page, user: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(password(user));
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
}

/** occurred_at is ISO 8601 with microseconds and Z; returns epoch milliseconds with sub-ms fraction. */
function occurredAtMs(iso: string): number {
  const m = /^(.*T\d\d:\d\d:\d\d)\.(\d{3})(\d{0,3})Z$/.exec(iso);
  if (!m) throw new Error(`unexpected occurred_at format: ${iso}`);
  const base = Date.parse(`${m[1]}.${m[2]}Z`);
  if (Number.isNaN(base)) throw new Error(`unparseable occurred_at: ${iso}`);
  return base + Number((m[3] ?? "").padEnd(3, "0")) / 1000;
}

function percentile(sorted: number[], p: number): number {
  // Nearest-rank percentile on ascending samples.
  const rank = Math.ceil((p / 100) * sorted.length);
  return sorted[Math.min(sorted.length, Math.max(1, rank)) - 1]!;
}

/** Installs one observer before any probe: first DOM insertion time per data-seq, plus stream status changes. */
async function installObserver(page: Page) {
  await page.evaluate(() => {
    const w = window as unknown as { __nf02: { seen: Record<string, number>; dupes: number; statuses: string[] } };
    w.__nf02 = { seen: {}, dupes: 0, statuses: [] };
    const statusText = () => document.querySelector(".status-dot")?.parentElement?.querySelector("strong")?.textContent ?? "";
    let last = statusText();
    w.__nf02.statuses.push(last);
    const record = (el: Element) => {
      const s = el.getAttribute("data-seq");
      if (s === null) return;
      if (s in w.__nf02.seen) w.__nf02.dupes += 1;
      else w.__nf02.seen[s] = Date.now();
    };
    new MutationObserver((muts) => {
      const t = Date.now();
      for (const m of muts) {
        for (const n of Array.from(m.addedNodes)) {
          if (!(n instanceof Element)) continue;
          if (n.hasAttribute("data-seq")) record(n);
          n.querySelectorAll("[data-seq]").forEach(record);
        }
      }
      const now = statusText();
      if (now !== last) { w.__nf02.statuses.push(`${now}@${t}`); last = now; }
    }).observe(document.body, { childList: true, subtree: true, characterData: true });
  });
}

test("NF-02: occurred_at-to-render latency on the live timeline (approximation)", async ({ page, baseURL }, testInfo: TestInfo) => {
  const host = new URL(baseURL ?? "http://invalid").hostname;
  expect(["127.0.0.1", "localhost", "::1"], "same-host measurement only").toContain(host);
  test.setTimeout(60_000 + (WARMUP + SAMPLES) * (PROBE_TIMEOUT_MS + 1000));

  await login(page, "dev-issuer");
  await page.goto("/app/timeline");
  await expect(page.getByRole("heading", { name: "Live timeline" })).toBeVisible();
  await expect(page.getByText("Stream:")).toContainText("live");
  await installObserver(page);

  const csrf = ((await (await page.request.get("/v1/auth/me")).json()) as { csrf_token: string }).csrf_token;
  // Baseline after the page is live: every seq at or below it is backlog and is never sampled.
  const head = ((await (await page.request.get("/v1/metrics/summary")).json()) as { ledger_head: number }).ledger_head;
  const run = Date.now().toString(36);
  let cursor = head;
  const latencies: number[] = [];
  const failures: { probe: string; reason: string }[] = [];
  const usedSeqs = new Set<number>();

  for (let i = 0; i < WARMUP + SAMPLES; i++) {
    const name = `nf02-probe-${run}-${i}`;
    const res = await page.request.post("/v1/agents", { headers: { "X-CSRF-Token": csrf }, data: { name } });
    if (res.status() !== 201) { failures.push({ probe: name, reason: `POST /v1/agents ${res.status()}` }); continue; }
    // Find this probe's own event by its payload name, after the cursor; unrelated events are skipped.
    let ev: Env | undefined;
    const deadline = Date.now() + PROBE_TIMEOUT_MS;
    while (!ev && Date.now() < deadline) {
      const list = (await (await page.request.get(`/v1/events?type=agent.registered&after=${cursor}&limit=500`)).json()) as Env[];
      ev = list.find((e) => e.payload?.name === name);
      if (!ev) await page.waitForTimeout(25);
    }
    if (!ev) { failures.push({ probe: name, reason: "event not found in ledger" }); continue; }
    if (usedSeqs.has(ev.seq) || ev.seq <= head) { failures.push({ probe: name, reason: `seq ${ev.seq} reused or backlog` }); continue; }
    usedSeqs.add(ev.seq);
    cursor = Math.max(cursor, ev.seq - 1);
    const seen = await page
      .waitForFunction((s) => (window as unknown as { __nf02: { seen: Record<string, number> } }).__nf02.seen[String(s)] ?? null, ev.seq, { timeout: PROBE_TIMEOUT_MS, polling: 20 })
      .then((h) => h.jsonValue() as Promise<number>)
      .catch(() => null);
    if (seen === null) { failures.push({ probe: name, reason: `seq ${ev.seq} not rendered within ${PROBE_TIMEOUT_MS} ms` }); continue; }
    if (i >= WARMUP) latencies.push(seen - occurredAtMs(ev.occurred_at));
  }

  const state = await page.evaluate(() => (window as unknown as { __nf02: { dupes: number; statuses: string[] } }).__nf02);
  const reconnects = state.statuses.filter((s) => s.startsWith("disconnected")).length;
  const sorted = [...latencies].sort((a, b) => a - b);
  const r1 = (n: number) => Math.round(n * 10) / 10;
  const report = {
    metric: "occurred_at-to-render (approximation); not commit-to-render",
    method: "docs/operations/event-timing.md",
    probe: "POST /v1/agents -> agent.registered, timeline row [data-seq] first DOM insertion (MutationObserver, Date.now)",
    environment: { baseURL, browser: testInfo.project.name, ci: process.env.CI === "true", runner_os: process.env.RUNNER_OS ?? null, same_host: true },
    warmup: WARMUP,
    attempted: SAMPLES,
    samples: sorted.length,
    p50_ms: sorted.length ? r1(percentile(sorted, 50)) : null,
    p95_ms: sorted.length ? r1(percentile(sorted, 95)) : null,
    max_ms: sorted.length ? r1(sorted[sorted.length - 1]!) : null,
    min_ms: sorted.length ? r1(sorted[0]!) : null,
    negative_samples: sorted.filter((x) => x < 0).length,
    failures,
    duplicate_row_insertions: state.dupes,
    reconnects,
    target_p95_ms: TARGET_P95_MS,
    nf02_met: sorted.length > 0 ? percentile(sorted, 95) < TARGET_P95_MS : null,
    samples_ms: sorted.map(r1),
  };
  await testInfo.attach("nf02-latency.json", { body: JSON.stringify(report, null, 2), contentType: "application/json" });
  console.log(`NF02 ${JSON.stringify({ ...report, samples_ms: undefined })}`);
  testInfo.annotations.push({ type: "NF-02", description: `p50 ${report.p50_ms} ms, p95 ${report.p95_ms} ms, max ${report.max_ms} ms, n=${report.samples}, met=${report.nf02_met}` });

  // Measurement validity is asserted; the 1000 ms target is reported, not gated (see nf02-latency.md).
  expect(failures, "every probe is persisted and rendered").toEqual([]);
  expect(report.samples).toBe(SAMPLES);
  expect(state.dupes, "each event row is inserted once").toBe(0);
});
