import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { randomUUID } from "node:crypto";

const credentials = process.env.E2E_CREDENTIALS;
test.skip(!credentials, "Needs an isolated Compose stack with E2E_CREDENTIALS");

async function login(page: Page) {
  const rows = readFileSync(credentials as string, "utf8").split(/\r?\n/);
  const pair = rows.find((row) => row.startsWith("dev-author\t"));
  if (!pair) throw new Error("Missing policy author in the test credentials");
  await page.goto("/login");
  await page.getByLabel("Username").fill("dev-author");
  await page.getByLabel("Password").fill(pair.split("\t")[1] as string);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
}

async function checkAccessibility(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  const important = violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(important.map((v) => [v.id, v.help, v.nodes.map((n) => n.target)])).toEqual([]);
}

test("PS-08: the shared schema flags errors and changing modes preserves dirty text", async ({ page }) => {
  await login(page);
  await page.goto("/app/policies");
  const plain = page.getByLabel("Policy document (JSON, schema 1)");
  const draft = JSON.stringify({ schema: 1, name: "edited", rules: [], extra_field: true });
  await plain.fill(draft);
  await page.getByRole("button", { name: "Monaco with schema" }).click();
  await expect(page.getByTestId("policy-monaco").locator(".monaco-editor")).toBeVisible();
  await expect(page.getByTestId("policy-markers")).toContainText(/extra_field/i, { timeout: 20000 });
  await expect(page.getByTestId("dirty-state")).toContainText("Unsaved changes");
  await checkAccessibility(page);
  await page.getByRole("button", { name: "Plain JSON" }).click();
  await expect(plain).toHaveValue(draft);
});

async function createVersions(page: Page) {
  await login(page);
  const key = "ps08-" + randomUUID();
  const me = await page.request.get("/v1/auth/me");
  expect(me.ok()).toBeTruthy();
  const headers = { "X-CSRF-Token": ((await me.json()) as { csrf_token: string }).csrf_token };
  const saveDraft = async (name: string) => {
    const result = await page.request.post("/v1/policies", {
      headers, data: { key, document: { schema: 1, name, rules: [] } },
    });
    expect(result.status()).toBe(201);
    return (await result.json()) as { id: string; version: number };
  };
  const original = await saveDraft("first");
  const selected = await saveDraft("second");
  return { key, original, selected, headers };
}

test("PS-08: compare saved versions without losing edits and clear stale server results", async ({ page }) => {
  const { key, original, selected } = await createVersions(page);
  await page.goto("/app/policies");
  const choose = (v: number) => page.getByRole("button", { name: `Select ${key} version ${v}`, exact: true }).click();
  await choose(selected.version);
  const input = page.getByLabel("Policy document (JSON, schema 1)");
  const dirty = JSON.stringify({ schema: 1, name: "local", rules: [] });
  await input.fill(dirty);
  await page.getByLabel("Compare with another saved version").selectOption(original.id);
  const diff = page.getByTestId("policy-diff");
  await expect(diff.locator(".monaco-diff-editor")).toBeVisible({ timeout: 20000 });
  await diff.getByText("Read both saved documents as text").click();
  await expect(diff.locator("pre").nth(0)).toContainText('"first"');
  await expect(diff.locator("pre").nth(1)).toContainText('"second"');
  await expect(input).toHaveValue(dirty);
  await page.getByRole("button", { name: "Validate and analyze" }).click();
  await expect(page.getByTestId("server-validation")).toContainText("Validation passed");

  await checkAccessibility(page);
  await choose(original.version);
  await expect(page.getByTestId("server-validation")).toHaveCount(0);
  await expect(diff).toHaveCount(0);
  await page.getByRole("button", { name: "Run saved tests" }).click();
  await expect(page.getByTestId("tests-status")).toContainText("Not tested");
  await expect(input).toHaveValue(dirty);
});

test("PS-08: show a saved case’s expected and actual outcomes from the real evaluator", async ({ page }) => {
  const { key, original, selected, headers } = await createVersions(page);
  const add = await page.request.post(`/v1/policies/${selected.id}/tests`, {
    headers, data: {
      name: "read-case", expected_outcome: "deny",
      input: { tool: "filesystem__read_file", arguments: { path: "/public/example.txt" } },
    },
  });
  expect(add.status()).toBe(201);
  await page.goto("/app/policies");
  const choose = (v: number) => page.getByRole("button", { name: `Select ${key} version ${v}`, exact: true }).click();
  await choose(selected.version);
  const input = page.getByLabel("Policy document (JSON, schema 1)");
  const dirty = JSON.stringify({ schema: 1, name: "local", rules: [] });
  await input.fill(dirty);
  const diff = page.getByTestId("policy-diff");
  await page.getByLabel("Compare with another saved version").selectOption(original.id);
  await expect(diff.locator(".monaco-diff-editor")).toBeVisible({ timeout: 20000 });
  const response = page.waitForResponse((r) =>
    r.url().endsWith(`/v1/policies/${selected.id}/run-tests`) && r.request().method() === "POST");
  await page.getByRole("button", { name: "Run saved tests" }).click();
  const run = await response;
  expect(run.ok()).toBeTruthy();
  const report = (await run.json()) as {
    results: { name: string; expected: string; actual: string; passed: boolean }[];
  };
  expect(report.results).toHaveLength(1);
  const table = page.getByRole("table", { name: "Saved policy test results" });
  for (const item of report.results) {
    const row = table.getByRole("row").filter({ hasText: item.name });
    const cells = row.getByRole("cell");
    await expect(cells.nth(0)).toHaveText(item.expected);
    await expect(cells.nth(1)).toHaveText(item.actual);
    await expect(cells.nth(2)).toHaveText(item.passed ? "Passed" : "Failed");
  }
  await checkAccessibility(page);
  await choose(original.version);
  await expect(table).toHaveCount(0);
  await expect(diff).toHaveCount(0);
  await page.getByRole("button", { name: "Run saved tests" }).click();
  await expect(page.getByTestId("tests-status")).toContainText("Not tested");
  await expect(input).toHaveValue(dirty);
});
