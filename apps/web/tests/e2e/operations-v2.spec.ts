import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { RANGES } from "../../src/lib/ranges";
import { buildStateModel, latencyCells } from "../../src/lib/operationMetrics";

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

test("chart, table and latency equal the API for every range (CC-06)", async ({ page }) => {
  await login(page, "auditor");
  for (const r of RANGES) {
    await page.locator("#range").selectOption(r.key);
    const api = await (await page.request.get(`/v1/metrics/summary?range=${r.key}`)).json();
    await expect(page.getByTestId("range-label")).toContainText(r.label.toLowerCase());
    await expect(page.getByTestId("calls-total")).toHaveText(String(api.calls_total));
    await expect(page.getByTestId("latency-samples")).toHaveText(String(api.latency_us.samples));
    if (api.calls_total > 0) {
      const model = buildStateModel(api.calls_by_state, api.calls_total);
      const bars = await page.getByTestId("state-bar").evaluateAll((els) => els.map((e) => [e.getAttribute("data-state"), Number(e.getAttribute("data-count"))]));
      const rows = await page.getByTestId("state-table").locator("tbody tr").evaluateAll((els) => els.map((e) => [e.getAttribute("data-state"), Number(e.querySelector("td")?.textContent)]));
      const expected = model.rows.map((x) => [x.state, x.count]);
      expect(bars).toEqual(expected);
      expect(rows).toEqual(expected);
      await expect(page.getByTestId("calls-total-cell")).toHaveText(String(api.calls_total));
    }
    if (api.latency_us.samples > 0) {
      for (const c of latencyCells(api.latency_us)) {
        await expect(page.getByTestId(`latency-${c.label}`).locator(".n")).toHaveText(c.text);
      }
    }
  }
});

test("state bars are keyboard focusable and announce their value", async ({ page }) => {
  await login(page, "auditor");
  await page.locator("#range").selectOption("7d");
  const bar = page.getByTestId("state-bar").first();
  test.skip((await bar.count()) === 0, "no calls in the seeded data");
  await bar.focus();
  await expect(bar).toBeFocused();
  const state = await bar.getAttribute("data-state");
  await expect(page.getByTestId("state-detail")).toContainText(`${state}:`);
});

test("overview has no serious or critical accessibility violations", async ({ page }) => {
  await login(page, "auditor");
  await page.waitForLoadState("networkidle");
  const res = await new AxeBuilder({ page }).analyze();
  const bad = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(bad.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
});
