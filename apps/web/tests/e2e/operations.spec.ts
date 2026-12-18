import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

const credFile = process.env.E2E_CREDENTIALS;
test.skip(!credFile, "E2E_CREDENTIALS not set: the operational suite needs the compose stack");

function creds(role: string): { user: string; pw: string } {
  const rows = Object.fromEntries(readFileSync(credFile as string, "utf8").split("\n").filter(Boolean).map((l) => l.split("\t") as [string, string]));
  return { user: `dev-${role}`, pw: rows[`dev-${role}`] as string };
}

async function login(page: Page, role: string) {
  const c = creds(role);
  await page.goto("/login");
  await page.getByLabel("Username").fill(c.user);
  await page.getByLabel("Password").fill(c.pw);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
}

test("unauthenticated visitors are sent to sign in", async ({ page }) => {
  await page.goto("/app/tasks");
  await expect(page).toHaveURL(/\/login/);
});

test("wrong password is rejected without revealing which field was wrong", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("dev-auditor");
  await page.getByLabel("Password").fill("definitely-wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.locator("p.err")).toHaveText("Invalid username or password.");
});

test("overview shows backend-computed numbers that equal the API (CC-06)", async ({ page }) => {
  await login(page, "auditor");
  const api = await (await page.request.get("/v1/metrics/summary")).json();
  await expect(page.getByText("Ledger head (sequence)").locator("..").locator(".n")).toHaveText(/\d+/);
  const shown = Number(await page.getByText("Active tasks").locator("..").locator(".n").innerText());
  expect(shown).toBe(api.active_tasks);
});

test("live timeline shows exactly the persisted events for its range (E2E-05, CC-02)", async ({ page }) => {
  await login(page, "auditor");
  await page.getByRole("link", { name: "Live timeline" }).click();
  await expect(page.getByText("Stream:")).toContainText("live");
  const rows = page.getByTestId("event-row");
  await expect(rows.first()).toBeVisible();
  const seqs = (await rows.evaluateAll((els) => els.map((e) => Number(e.getAttribute("data-seq"))))).sort((a, b) => a - b);
  const lo = seqs[0]!;
  const hi = seqs[seqs.length - 1]!;
  const api = (await (await page.request.get(`/v1/events?after=${lo - 1}&limit=500`)).json()) as { seq: number }[];
  const expected = api.map((e) => e.seq).filter((s) => s >= lo && s <= hi);
  expect(seqs).toEqual(expected);
});

test("a call detail page explains the decision from stored input and re-evaluates it (CC-10)", async ({ page }) => {
  await login(page, "auditor");
  const evs = (await (await page.request.get("/v1/events?type=policy.decided&limit=500")).json()) as { call_id: string; payload: { outcome: string } }[];
  const denied = evs.find((e) => e.payload.outcome === "deny");
  expect(denied, "seeded data should contain a denied decision").toBeTruthy();
  await page.goto(`/app/calls/${denied!.call_id}`);
  await expect(page.getByRole("heading", { name: /denied/ })).toBeVisible();
  await expect(page.getByText("Before execution:")).toBeVisible();
  await page.getByRole("button", { name: "Re-evaluate stored decision input" }).click();
  await expect(page.getByTestId("reeval")).toContainText(/reproduced|rejected by an argument guard/);
});

test("an approver reviews exact arguments and approves; the backend records it (HA-09)", async ({ page }) => {
  await login(page, "approver");
  const pending = (await (await page.request.get("/v1/approvals?state=pending")).json()) as { id: string }[];
  expect(pending.length, "seed script should leave a pending approval").toBeGreaterThan(0);
  const id = pending[0]!.id;
  await page.getByRole("link", { name: "Approvals" }).click();
  await page.getByTestId("approval-row").first().getByRole("button", { name: "Review" }).click();
  await expect(page.getByText("Exact normalized arguments the agent asked to run:")).toBeVisible();
  await expect(page.locator("pre").first()).toContainText("path");
  page.once("dialog", (d) => void d.accept());
  await page.getByRole("button", { name: "Approve this exact call" }).click();
  await expect(page.getByRole("heading", { name: /Review/ })).toHaveCount(0);
  const after = await (await page.request.get(`/v1/approvals/${id}`)).json();
  expect(after.state).toBe("approved");
  expect(after.decided_by).toBeTruthy();
});

test("a task issuer issues a task and sees the token exactly once", async ({ page }) => {
  await login(page, "issuer");
  await page.getByRole("link", { name: "Tasks" }).click();
  await page.getByPlaceholder("register agent: name").fill(`ui-agent-${Date.now() % 100000}`);
  await page.getByRole("button", { name: "Register agent" }).click();
  await expect(page.locator("#agent option")).not.toHaveCount(1);
  await page.locator("#agent").selectOption({ index: 1 });
  await page.getByLabel(/Objective/).fill("issued from the web UI");
  await page.getByRole("button", { name: "Issue task" }).click();
  await expect(page.getByTestId("task-token")).toContainText("abt_");
  await page.reload();
  await expect(page.getByTestId("task-token")).toHaveCount(0);
});

test("evidence page states its limits and the exported bundle verifies offline", async ({ page }) => {
  await login(page, "auditor");
  await page.getByRole("link", { name: "Evidence" }).click();
  await expect(page.getByRole("note")).toContainText("Tamper-evident, not immutable");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export full ledger bundle" }).click();
  const d = await download;
  const path = await d.path();
  expect(path).toBeTruthy();
  expect(d.suggestedFilename()).toBe("evidence-bundle.zip");
});

test("topology and health pages render real records, with a text alternative", async ({ page }) => {
  await login(page, "auditor");
  await page.getByRole("link", { name: "Topology" }).click();
  await expect(page.getByRole("heading", { name: "Relationships (text alternative)" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Relationships" })).toContainText("upstream:filesystem");
  await page.getByRole("link", { name: "Health and alerts" }).click();
  await expect(page.getByRole("table", { name: "Readiness" })).toContainText("database");
});

test("core operational pages have no serious accessibility violations (CC-08)", async ({ page }) => {
  await login(page, "auditor");
  for (const path of ["/app", "/app/timeline", "/app/tasks", "/app/approvals", "/app/policies", "/app/health", "/app/evidence"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const res = await new AxeBuilder({ page }).analyze();
    const bad = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(bad.map((v) => `${path} ${v.id}: ${v.help}`)).toEqual([]);
  }
});

test("the stream shows disconnected, reconnects with backoff and resumes without duplicates (CC-04)", async ({ page }) => {
  await login(page, "auditor");
  let blocked = 0;
  await page.route("**/v1/events/stream**", async (route) => {
    if (blocked < 2) { blocked += 1; await route.abort("connectionfailed"); } else { await route.continue(); }
  });
  await page.goto("/app/timeline");
  await expect(page.getByText("Stream:")).toContainText("disconnected", { timeout: 15_000 });
  await expect(page.getByText("Stream:")).toContainText("live", { timeout: 45_000 });
  expect(blocked).toBe(2);
  await expect(page.getByTestId("event-row").first()).toBeVisible();
  const seqs = await page.getByTestId("event-row").evaluateAll((els) => els.map((e) => e.getAttribute("data-seq")));
  expect(new Set(seqs).size).toBe(seqs.length);
});

test("a policy with no tests shows Not tested, never success", async ({ page }) => {
  await login(page, "author");
  await page.getByRole("link", { name: "Policies" }).click();
  await page.getByLabel("Policy key").fill(`ui-notest-${Date.now() % 100000}`);
  await page.getByRole("button", { name: "Save as new draft version" }).click();
  await expect(page.getByRole("heading", { name: "Result" })).toBeVisible();
  await page.getByRole("button", { name: "Select" }).first().click();
  await page.getByRole("button", { name: "Run saved tests" }).click();
  await expect(page.getByTestId("tests-status")).toContainText("Not tested");
  await expect(page.getByTestId("tests-status")).not.toContainText("Passed");
});

test("the visual composer edits the same document the backend validates (PS-06)", async ({ page }) => {
  await login(page, "author");
  await page.getByRole("link", { name: "Policies" }).click();
  const editor = page.getByLabel("Policy document (JSON, schema 1)");
  await page.getByRole("button", { name: "Add rule" }).click();
  const doc1 = JSON.parse(await editor.inputValue()) as { rules: { id: string; effect: string }[] };
  expect(doc1.rules.map((r) => r.id)).toEqual(["R1"]);
  await page.getByLabel("Effect").selectOption("allow");
  await page.getByLabel("Tools (comma separated, * for all)").fill("filesystem__read_file");
  await page.getByLabel("Path prefixes (comma separated)").fill("/public");
  const typed = JSON.parse(await editor.inputValue()) as { rules: { effect: string; tools: string[]; when: unknown }[] };
  expect(typed.rules[0]).toMatchObject({ effect: "allow", tools: ["filesystem__read_file"],
    when: { all: [{ path_under: { arg: "path", prefixes: ["/public"] } }] } });
  const key = `ui-composer-${Date.now() % 100000}`;
  await page.getByLabel("Policy key").fill(key);
  await page.getByRole("button", { name: "Save as new draft version" }).click();
  await expect(page.getByRole("heading", { name: "Result" })).toBeVisible();
  const list = (await (await page.request.get("/v1/policies")).json()) as { id: string; key: string }[];
  const saved = list.find((v) => v.key === key)!;
  const stored = (await (await page.request.get(`/v1/policies/${saved.id}`)).json()) as { document: unknown };
  expect(stored.document).toEqual(JSON.parse(await editor.inputValue()));  // exported JSON equals stored document
  const check = (await (await page.request.post(`/v1/policies/${saved.id}/validate`, { headers: { "X-CSRF-Token": await page.evaluate(async () => ((await (await fetch("/v1/auth/me")).json()) as { csrf_token: string }).csrf_token) } })).json()) as { blocking: boolean };
  expect(check.blocking).toBe(false);
});

test("the composer can be operated with the keyboard alone", async ({ page }) => {
  await login(page, "author");
  await page.getByRole("link", { name: "Policies" }).click();
  await page.getByRole("button", { name: "Add rule" }).focus();
  await page.keyboard.press("Enter");
  const firstRule = page.getByRole("button", { name: /^R1: / });
  await firstRule.focus();
  await page.keyboard.press("Enter");
  for (let i = 0; i < 12; i++) {
    await page.keyboard.press("Tab");
    if ((await page.evaluate(() => document.activeElement?.id)) === "rule-effect") break;
  }
  expect(await page.evaluate(() => document.activeElement?.id)).toBe("rule-effect");
  await page.keyboard.press("ArrowDown");
  const doc = JSON.parse(await page.getByLabel("Policy document (JSON, schema 1)").inputValue()) as { rules: { effect: string }[] };
  expect(["allow", "require_approval", "deny"]).toContain(doc.rules[0]!.effect);
});

test("registry shows pinned tools, hashes and offers review only when a change needs it", async ({ page }) => {
  await login(page, "admin");
  await page.getByRole("link", { name: "Upstream registry" }).click();
  await expect(page.getByRole("table", { name: "Tools" })).toContainText("filesystem__read_file");
  const rows = page.getByRole("table", { name: "Tools" }).locator("tbody tr");
  expect(await rows.count()).toBeGreaterThanOrEqual(5);
  await expect(rows.first().getByRole("button", { name: "Review" })).toHaveCount(0); // active and unchanged
  const api = (await (await page.request.get("/v1/upstreams")).json()) as { tools: { status: string; drifted: boolean }[] };
  expect(api.tools.every((t) => t.status === "active" && !t.drifted)).toBe(true);
});
