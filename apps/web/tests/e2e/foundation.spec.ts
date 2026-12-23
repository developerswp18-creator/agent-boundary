import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

// Phase 005.1 shared front-end foundation: navigation registry, self-hosted Monaco with the
// server's policy schema, the diff editor, WebCrypto and fflate against a real bundle.
const credFile = process.env.E2E_CREDENTIALS;
test.skip(!credFile, "E2E_CREDENTIALS not set: needs the compose stack");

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

test("the navigation registry keeps the existing order and gating", async ({ page }) => {
  await login(page, "admin");
  const labels = await page.getByRole("navigation", { name: "Main" }).getByRole("link").allInnerTexts();
  expect(labels).toEqual(["Overview", "Live timeline", "Tasks", "Approvals", "Policies", "Upstream registry", "Topology", "Evidence", "Health and alerts"]);
});

test("Monaco loads from this origin, validates against the server schema, and the diff editor renders", async ({ page }) => {
  const violations: string[] = [];
  const foreign: string[] = [];
  const workerUrls: string[] = [];
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("request", (r) => { const u = new URL(r.url()); if (u.hostname !== "127.0.0.1" && u.protocol.startsWith("http")) foreign.push(r.url()); });
  page.on("worker", (w) => workerUrls.push(w.url()));
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (e) => {
      (window as unknown as { __csp: string[] }).__csp = [...((window as unknown as { __csp?: string[] }).__csp ?? []), `${e.violatedDirective} ${e.blockedURI}`];
    });
  });
  await login(page, "admin");
  const monacoRequests: string[] = [];
  page.on("request", (r) => { if (r.url().includes("/monaco/vs/")) monacoRequests.push(r.url()); });
  const res = await page.goto("/app/diagnostics");
  expect(res?.status()).toBe(200);
  await expect(page.getByTestId("monaco-json").locator(".monaco-editor")).toBeVisible({ timeout: 30_000 });
  // The sample has an unknown rule property; the schema must flag it through the JSON worker.
  await expect(page.getByTestId("monaco-markers")).toContainText(/extra_field/i, { timeout: 30_000 });
  await expect(page.getByTestId("monaco-diff").locator(".monaco-diff-editor")).toBeVisible({ timeout: 30_000 });
  // A controlled value update reaches the editor and clears the schema marker.
  await page.getByRole("button", { name: "Load a valid document" }).click();
  await expect(page.getByTestId("monaco-markers-count"), await page.getByTestId("monaco-markers").innerText()).toHaveText("0 marker(s)", { timeout: 30_000 });
  // Keyboard edits flow back through onChange and are validated: replacing everything with "["
  // gives "[]" (Monaco closes the bracket), which the schema rejects because a policy is an object.
  await page.getByTestId("monaco-json").locator(".view-lines").click();
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.type("[");
  const focused = await page.evaluate(() => {
    const m = (window as unknown as { monaco?: { editor: { getModels(): { uri: { toString(): string }; getValue(): string }[] } } }).monaco;
    const models = m ? m.editor.getModels().map((x) => `${x.uri.toString()}=${JSON.stringify(x.getValue().slice(0, 30))}`) : ["no window.monaco"];
    return `${document.activeElement?.tagName}.${document.activeElement?.className} in json editor: ${!!document.activeElement?.closest("[data-testid=monaco-json]")}; models: ${models.join(" | ")}`;
  });
  await expect(page.getByTestId("monaco-length"), `focused element: ${focused}`).toHaveText("2");
  await expect(page.getByTestId("monaco-markers")).toContainText(/object/i, { timeout: 30_000 });
  const csp = await page.evaluate(() => (window as unknown as { __csp?: string[] }).__csp ?? []);
  violations.push(...csp);
  console.log(`MONACO requests=${monacoRequests.length} workers=${JSON.stringify(workerUrls)} csp=${JSON.stringify(violations)} errors=${JSON.stringify(errors.slice(0, 5))}`);
  expect(monacoRequests.length).toBeGreaterThan(0);
  expect(monacoRequests.every((u) => new URL(u).origin === new URL(page.url()).origin)).toBe(true);
  expect(foreign).toEqual([]);
  expect(violations).toEqual([]);
  expect(workerUrls.length).toBeGreaterThan(0);
  await page.screenshot({ path: "test-results/screens/foundation-monaco.png", fullPage: true });
});

test("WebCrypto SHA-256 and Ed25519 are available, and fflate reads a real exported bundle", async ({ page }) => {
  await login(page, "auditor");
  await page.goto("/app/diagnostics");
  await expect(page.getByTestId("wc-sha256")).toHaveText("true");
  const ed = await page.getByTestId("wc-ed25519").innerText();
  console.log(`WEBCRYPTO chromium ed25519=${ed}`);
  expect(ed).toBe("true");
  await page.getByRole("button", { name: "Check an exported bundle" }).click();
  await expect(page.getByTestId("bundle-result")).toHaveText("All files match manifest.json", { timeout: 30_000 });
  await expect(page.getByRole("table", { name: "Bundle files" }).locator("tbody tr")).toHaveCount(3);
});
