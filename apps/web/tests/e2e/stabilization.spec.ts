import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";

const credFile = process.env.E2E_CREDENTIALS;
test.skip(!credFile, "E2E_CREDENTIALS not set: the stabilization suite needs the compose stack");

const ROLES = ["admin", "author", "publisher", "issuer", "approver", "auditor"] as const;
type Role = (typeof ROLES)[number];

function creds(role: string) {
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
const csrf = (page: Page) => page.evaluate(async () => ((await (await fetch("/v1/auth/me")).json()) as { csrf_token: string }).csrf_token);
const me = async (page: Page) => (await (await page.request.get("/v1/auth/me")).json()) as { access: Record<string, boolean>; roles: string[] };
async function createPolicy(page: Page, key: string, name: string, rules: unknown[] = []) {
  const r = await page.request.post("/v1/policies", { headers: { "X-CSRF-Token": await csrf(page) }, data: { key, document: { schema: 1, name, rules } } });
  expect(r.status()).toBe(201);
  return (await r.json()) as { id: string; version: number };
}
const stamp = () => `${Date.now() % 1000000}`;
const shots = (name: string) => { mkdirSync("test-results/screens", { recursive: true }); return `test-results/screens/${name}.png`; };

// ---- ST-03: permission-aware navigation ---------------------------------------------------
const EXPECT_HIDDEN: Record<Role, string[]> = {
  admin: [],
  author: ["Approvals", "Upstream registry"],
  publisher: ["Approvals", "Upstream registry"],
  issuer: [],
  approver: ["Upstream registry"],
  auditor: [],
};

for (const role of ROLES) {
  test(`navigation for ${role} matches the server's authorization map`, async ({ page }) => {
    await login(page, role);
    const m = await me(page);
    const nav = page.getByRole("navigation", { name: "Main" });
    const labels = await nav.getByRole("link").allInnerTexts();
    // the UI shows exactly what the server says is readable
    expect(m.access["GET /v1/tasks"] === true).toBe(labels.includes("Tasks"));
    expect(m.access["GET /v1/upstreams"] === true).toBe(labels.includes("Upstream registry"));
    expect(m.access["GET /v1/approvals"] === true).toBe(labels.includes("Approvals"));
    for (const hidden of EXPECT_HIDDEN[role]) expect(labels).not.toContain(hidden);
    await page.screenshot({ path: shots(`nav-${role}`) });
  });
}

test("a direct visit to a section the role cannot use shows a clear permission page, and the API refuses too", async ({ page }) => {
  await login(page, "author");
  await page.goto("/app/registry");
  await expect(page.getByTestId("permission-denied")).toBeVisible();
  await expect(page.getByTestId("permission-denied")).toContainText("do not have access");
  await expect(page.locator("body")).not.toContainText("forbidden: forbidden");
  expect((await page.request.get("/v1/upstreams")).status()).toBe(403);
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Policies" })).toBeVisible();
});

test("an ended session sends the operator to sign in with an explanation, not an error wall", async ({ page, context }) => {
  await login(page, "auditor");
  await context.clearCookies();
  await page.getByRole("link", { name: "Tasks" }).click();
  await expect(page).toHaveURL(/\/login\?expired=1/);
  await expect(page.getByTestId("session-expired")).toBeVisible();
});

test("an operator without export permission sees why, and the API refuses", async ({ page }) => {
  await login(page, "approver");
  await page.goto("/app/evidence");
  await expect(page.getByTestId("export-denied")).toBeVisible();
  const r = await page.request.post("/v1/evidence/exports", { headers: { "X-CSRF-Token": await csrf(page) }, data: {} });
  expect(r.status()).toBe(403);
});

// ---- ST-02: policy editor identity ---------------------------------------------------------
test("the editor keeps the loaded key as the destination, requires explicit Save As, and protects unsaved work", async ({ page }) => {
  await login(page, "author");
  const a = `st-a-${stamp()}`;
  const b = `st-b-${stamp()}`;
  await createPolicy(page, a, "alpha");
  await createPolicy(page, b, "beta");
  await page.getByRole("link", { name: "Policies" }).click();

  await page.getByRole("button", { name: new RegExp(`Select ${a} version 1`) }).click();
  await page.getByRole("button", { name: "Open in editor" }).click();
  await expect(page.getByTestId("editor-source")).toContainText(`${a}`);
  await expect(page.getByTestId("dest-key")).toHaveText(a);

  await page.getByRole("button", { name: new RegExp(`Select ${b} version 1`) }).click();
  await page.getByRole("button", { name: "Open in editor" }).click();
  await expect(page.getByTestId("dest-key")).toHaveText(b);

  // unsaved changes: switching prompts, dismissing keeps the edit and the source
  const editor = page.getByLabel("Policy document (JSON, schema 1)");
  await editor.fill(JSON.stringify({ schema: 1, name: "beta-edited", rules: [] }));
  await expect(page.getByTestId("dirty-state")).toContainText("Unsaved changes");
  await page.getByRole("button", { name: new RegExp(`Select ${a} version 1`) }).click();
  let prompted = "";
  page.once("dialog", (d) => { prompted = d.message(); void d.dismiss(); });
  await page.getByRole("button", { name: "Open in editor" }).click();
  expect(prompted).toContain("unsaved changes");
  await expect(page.getByTestId("dest-key")).toHaveText(b);
  expect(JSON.parse(await editor.inputValue()).name).toBe("beta-edited");

  // saving writes a new version of the loaded key only
  await page.getByRole("button", { name: "Save as new draft version" }).click();
  await expect(page.getByRole("heading", { name: "Result" })).toBeVisible();
  const list = (await (await page.request.get("/v1/policies")).json()) as { key: string; version: number }[];
  expect(list.filter((v) => v.key === b).map((v) => v.version).sort()).toEqual([1, 2]);
  expect(list.filter((v) => v.key === a).map((v) => v.version)).toEqual([1]);
  await expect(page.getByTestId("dirty-state")).toContainText("No unsaved changes");

  // Save As: explicit, and only then a different key
  await page.getByRole("button", { name: "Save as a different key…" }).click();
  const c = `st-c-${stamp()}`;
  await page.getByLabel("New policy key (Save As)").fill(c);
  await page.getByRole("button", { name: "Save as new policy" }).click();
  await expect(page.getByTestId("dest-key")).toHaveText(c);
  const after = (await (await page.request.get("/v1/policies")).json()) as { key: string; version: number }[];
  expect(after.filter((v) => v.key === c)).toHaveLength(1);
  expect(after.filter((v) => v.key === b)).toHaveLength(2);
  await page.screenshot({ path: shots("policy-editor"), fullPage: true });
});

test("invalid JSON blocks saving with a reason and recovers when fixed; unsupported fields survive", async ({ page }) => {
  await login(page, "author");
  await page.getByRole("link", { name: "Policies" }).click();
  const editor = page.getByLabel("Policy document (JSON, schema 1)");
  await page.getByLabel("Policy key").fill(`st-j-${stamp()}`);
  await editor.fill("{ not json");
  await expect(page.getByTestId("save-blocked")).toContainText("valid JSON");
  await expect(page.getByRole("button", { name: "Save as new draft version" })).toBeDisabled();
  const doc = { schema: 1, name: "keep", future_field: { a: [1, 2] }, rules: [{ id: "R1", effect: "deny", tools: ["*"], extra_flag: true, when: { all: [] } }] };
  await editor.fill(JSON.stringify(doc));
  await expect(page.getByRole("button", { name: "Save as new draft version" })).toBeEnabled();
  await page.getByLabel("Effect").selectOption("allow"); // composer edit
  const out = JSON.parse(await editor.inputValue());
  expect(out.future_field).toEqual({ a: [1, 2] });
  expect(out.rules[0].extra_flag).toBe(true);
  expect(out.rules[0].effect).toBe("allow");
});

test("a publisher cannot see the editor", async ({ page }) => {
  await login(page, "publisher");
  await page.getByRole("link", { name: "Policies" }).click();
  await expect(page.getByRole("heading", { name: "Editor" })).toHaveCount(0);
});

test("an author cannot publish", async ({ page }) => {
  await login(page, "author");
  await page.getByRole("link", { name: "Policies" }).click();
  await page.getByRole("button", { name: /^Select / }).first().click();
  await expect(page.getByRole("button", { name: "Publish" })).toHaveCount(0);
});

// ---- ST-04: composer layout ----------------------------------------------------------------
async function boxes(page: Page) {
  return page.locator('[data-testid^="rule-node-"], [data-testid="policy-node"]').evaluateAll((els) => els.map((e) => { const r = e.getBoundingClientRect(); return { id: e.getAttribute("data-testid"), x: r.x, y: r.y, w: r.width, h: r.height }; }));
}
const overlapping = (b: { x: number; y: number; w: number; h: number }[]) => {
  for (let i = 0; i < b.length; i++) for (let j = i + 1; j < b.length; j++) {
    const a = b[i]!, c = b[j]!;
    if (a.x < c.x + c.w - 0.5 && c.x < a.x + a.w - 0.5 && a.y < c.y + c.h - 0.5 && c.y < a.y + a.h - 0.5) return [a, c];
  }
  return null;
};

for (const [label, n] of [["four rules", 4], ["twenty-five rules", 25]] as const) {
  test(`composer with ${label}: no overlapping nodes, visible edges, working zoom`, async ({ page }) => {
    await login(page, "author");
    await page.getByRole("link", { name: "Policies" }).click();
    const rules = Array.from({ length: n }, (_, i) => ({ id: `R${i + 1}`, effect: ["allow", "deny", "require_approval"][i % 3], tools: [`filesystem__tool_with_a_rather_long_name_${i}`], when: { all: [{ path_under: { arg: "path", prefixes: ["/public/"] } }, { label_in: { labels: ["pii", "secret"] } }] } }));
    await page.getByLabel("Policy document (JSON, schema 1)").fill(JSON.stringify({ schema: 1, name: "layout", rules }));
    await expect(page.getByTestId("rule-node-0")).toBeVisible();
    await page.getByRole("button", { name: "Fit graph to view" }).click();
    await page.waitForTimeout(400);
    const b = await boxes(page);
    expect(b.length).toBeGreaterThanOrEqual(Math.min(n, 4)); // rendered nodes (large graphs may virtualize)
    expect(overlapping(b)).toBeNull();
    expect(await page.locator(".react-flow__edge-path").count()).toBeGreaterThan(0);
    const t0 = await page.locator(".react-flow__viewport").getAttribute("style");
    await page.getByRole("button", { name: "Zoom in" }).click();
    await page.waitForTimeout(300);
    expect(await page.locator(".react-flow__viewport").getAttribute("style")).not.toBe(t0);
    await page.getByRole("button", { name: "Zoom out" }).click();
    await page.getByRole("button", { name: "Reset zoom to 100%" }).click();
    await page.waitForTimeout(400);
    await page.screenshot({ path: shots(`composer-${n}`), fullPage: false });
  });
}

test("composer: selecting a rule highlights its node; empty policy renders", async ({ page }) => {
  await login(page, "author");
  await page.getByRole("link", { name: "Policies" }).click();
  await page.getByLabel("Policy document (JSON, schema 1)").fill(JSON.stringify({ schema: 1, name: "empty", rules: [] }));
  await expect(page.getByTestId("policy-node")).toBeVisible();
  await page.getByRole("button", { name: "Add rule" }).click();
  await page.getByRole("button", { name: "Add rule" }).click();
  await page.getByRole("button", { name: /^R2: / }).click();
  await expect(page.getByTestId("rule-node-1")).toHaveAttribute("data-selected", "true");
  await expect(page.getByTestId("rule-node-0")).not.toHaveAttribute("data-selected", "true");
});

// ---- ST-05: topology -----------------------------------------------------------------------
test("topology: filters, legend, details and a table that agrees with the graph", async ({ page }) => {
  await login(page, "auditor");
  await page.getByRole("link", { name: "Topology" }).click();
  await expect(page.getByRole("region", { name: "Legend" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Fit graph to view" })).toBeVisible();
  const topo = (await (await page.request.get("/v1/topology")).json()) as { nodes: { id: string; kind: string }[]; edges: unknown[] };
  const rel = page.getByRole("table", { name: "Relationships" });
  await expect(rel.locator("tbody tr")).toHaveCount(topo.edges.length);
  await expect(page.getByRole("table", { name: "Nodes" }).locator("tbody tr")).toHaveCount(topo.nodes.length);
  expect(topo.nodes.some((n) => n.kind === "agent")).toBe(true);
  expect(topo.nodes.some((n) => n.kind === "task")).toBe(true);
  // filter by outcome narrows the table and "Clear filters" restores it
  await page.getByLabel("Outcome").selectOption("denied");
  const filtered = await rel.locator("tbody tr").count();
  expect(filtered).toBeLessThanOrEqual(topo.edges.length);
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(rel.locator("tbody tr")).toHaveCount(topo.edges.length);
  // details panel
  await page.getByRole("table", { name: "Nodes" }).getByRole("button").first().click();
  await expect(page.getByRole("complementary", { name: "Details" })).toContainText("Kind");
  const engine = await page.getByText(/Layout engine:/).innerText();
  console.log(`TOPOLOGY ${engine}`);
  // keyboard: zoom control is reachable and operable
  await page.getByRole("button", { name: "Zoom in" }).focus();
  await page.keyboard.press("Enter");
  await page.waitForTimeout(300);
  await page.screenshot({ path: shots("topology"), fullPage: true });
});

test("topology graph nodes do not overlap", async ({ page }) => {
  await login(page, "auditor");
  await page.getByRole("link", { name: "Topology" }).click();
  await page.waitForSelector('[data-testid^="topo-node-"]');
  await page.getByRole("button", { name: "Fit graph to view" }).click();
  await page.waitForTimeout(400);
  const b = await page.locator('[data-testid^="topo-node-"]').evaluateAll((els) => els.map((e) => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; }));
  expect(b.length).toBeGreaterThan(3);
  expect(overlapping(b)).toBeNull();
});

// ---- ST-06 approvals page ------------------------------------------------------------------
test("approvals shows context for requests and a history with the deciding operator", async ({ page }) => {
  await login(page, "auditor");
  await page.getByRole("link", { name: "Approvals" }).click();
  await expect(page.getByRole("heading", { name: /^History/ })).toBeVisible();
  const all = (await (await page.request.get("/v1/approvals")).json()) as { state: string; agent: string }[];
  expect(all.every((a) => "agent" in a)).toBe(true);
  const hist = page.getByRole("table", { name: "Approval history" });
  if (all.some((a) => a.state !== "pending")) await expect(hist.locator("tbody tr")).toHaveCount(all.filter((a) => a.state !== "pending").length);
  await page.screenshot({ path: shots("approvals"), fullPage: true });
});

test("an auditor can read approvals but is not offered a decision", async ({ page }) => {
  await login(page, "auditor");
  const m = await me(page);
  expect(m.access["POST /v1/approvals/{approval_id}/decision"]).toBe(false);
  await page.getByRole("link", { name: "Approvals" }).click();
  await expect(page.getByRole("button", { name: "Approve this exact call" })).toHaveCount(0);
});

// ---- ST-07 dashboard ranges ----------------------------------------------------------------
test("dashboard range is validated by the server, labelled, and remembered", async ({ page }) => {
  await login(page, "auditor");
  const bad = await page.request.get("/v1/metrics/summary?range=3y");
  expect(bad.status()).toBe(422);
  const req = page.waitForRequest((r) => r.url().includes("/v1/metrics/summary?range=24h"));
  await page.getByLabel("Time range").selectOption("24h");
  await req;
  await expect(page.getByTestId("range-label")).toContainText("last 24 hours");
  await expect(page.getByTestId("range-label")).toContainText("UTC");
  await page.reload();
  await expect(page.getByLabel("Time range")).toHaveValue("24h");
  await expect(page.getByRole("heading", { name: "Right now" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Gateway overhead" })).toBeVisible();
  await page.screenshot({ path: shots("overview"), fullPage: true });
});

// ---- ST-08 global usability ----------------------------------------------------------------
const VIEWPORTS = [
  { name: "1366x768", width: 1366, height: 768 },
  { name: "1440x900", width: 1440, height: 900 },
  { name: "1920x1080", width: 1920, height: 1080 },
  { name: "tablet", width: 820, height: 1180 },
  { name: "mobile", width: 390, height: 844 },
];
const PAGES = ["/app", "/app/timeline", "/app/tasks", "/app/approvals", "/app/policies", "/app/registry", "/app/topology", "/app/evidence", "/app/health"];

for (const vp of VIEWPORTS) {
  test(`no page overflows horizontally and sign-out stays reachable at ${vp.name}`, async ({ page }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await login(page, "admin");
    for (const path of PAGES) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(over, `${path} overflows by ${over}px at ${vp.name}`).toBeLessThanOrEqual(1);
    }
    const out = page.getByRole("button", { name: "Sign out" });
    await out.scrollIntoViewIfNeeded();
    await expect(out).toBeInViewport();
    if (vp.width > 900) { // sticky sidebar: sign-out is visible without scrolling the page
      await page.goto("/app/timeline");
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      await expect(out).toBeInViewport();
    }
    await page.goto("/app/topology");
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: shots(`topology-${vp.name}`) });
  });
}

test("at 200% zoom the layout reflows without horizontal scrolling", async ({ browser }) => {
  // 200% browser zoom is a 640 CSS pixel viewport at the same physical size
  const ctx = await browser.newContext({ viewport: { width: 683, height: 384 }, deviceScaleFactor: 2, baseURL: `http://127.0.0.1:${process.env.WEB_PORT ?? 3000}` });
  const page = await ctx.newPage();
  await login(page, "admin");
  for (const path of ["/app", "/app/policies", "/app/topology", "/app/approvals"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);
  }
  await page.screenshot({ path: shots("zoom-200") });
  await ctx.close();
});

test("the timeline has no nested scroll region", async ({ page }) => {
  await login(page, "auditor");
  await page.getByRole("link", { name: "Live timeline" }).click();
  await expect(page.getByTestId("event-row").first()).toBeVisible();
  const nested = await page.evaluate(() => [...document.querySelectorAll(".table-wrap")].filter((e) => e.scrollHeight > e.clientHeight + 1 && getComputedStyle(e).overflowY !== "visible" && getComputedStyle(e).overflowY !== "hidden" && e.clientHeight < 600).length);
  expect(nested).toBe(0);
});

test("new surfaces have no serious accessibility violations", async ({ page }) => {
  await login(page, "author");
  for (const path of ["/app", "/app/policies", "/app/topology"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(r.violations.filter((v) => v.impact === "serious" || v.impact === "critical"), path).toEqual([]);
  }
});
