import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("narrative loads, states it is illustrative, and calls no operational API (NR-04)", async ({ page }) => {
  const apiCalls: string[] = [];
  page.on("request", (r) => { if (new URL(r.url()).pathname.startsWith("/v1/")) apiCalls.push(r.url()); });
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Control what autonomous agents");
  await expect(page.getByTestId("illustrative-label")).toHaveText(/Illustrative visualization\. Not live data\./);
  await page.mouse.wheel(0, 4000);
  await page.waitForTimeout(500);
  expect(apiCalls).toEqual([]);
  expect(errors).toEqual([]);
});

test("module chips come from the capability record and never overclaim", async ({ page }) => {
  await page.goto("/");
  const items = page.locator(".modules li");
  await expect(items).toHaveCount(12);
  await expect(page.locator('.modules li[data-status="planned"]')).not.toHaveCount(0);
  const verified = await page.locator('.modules li[data-status="backend verified"]').count();
  expect(verified).toBeGreaterThan(0);
  await expect(page.locator(".modules li", { hasText: "Restricted AI Security Analyst" })).toHaveAttribute("data-status", "planned");
});

test("reduced motion shows the static alternative with the same content (NR-01)", async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page.locator(".stage")).toHaveAttribute("data-mode", "static");
  await expect(page.locator("canvas")).toHaveCount(0);
  await expect(page.getByRole("img", { name: /Diagram: an agent sends tool calls/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Evidence you can check/ })).toBeVisible();
  await ctx.close();
});

test("without WebGL the static presentation is used (NR-02)", async ({ browser }) => {
  const ctx = await browser.newContext();
  await ctx.addInitScript(() => {
    const orig = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, type: string, ...rest: unknown[]) {
      if (type === "webgl" || type === "webgl2" || type === "experimental-webgl") return null;
      return (orig as (...a: unknown[]) => unknown).call(this, type, ...rest) as never;
    } as typeof orig;
  });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page.locator(".stage")).toHaveAttribute("data-mode", "static");
  await expect(page.getByRole("heading", { name: /Twelve capabilities/ })).toBeVisible();
  await ctx.close();
});

test("animated scene mounts when WebGL is available and can be paused by keyboard (NR-03)", async ({ page }) => {
  await page.goto("/");
  const mode = await page.locator(".stage").getAttribute("data-mode");
  test.skip(mode !== "webgl", "WebGL is not available on this runner; the static path is covered above");
  await expect(page.getByTestId("scene-canvas")).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  const pause = page.getByRole("button", { name: "Pause animation" });
  await pause.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Resume animation" })).toBeVisible();
});

test("frame times while scrolling are measured and reported (NR-05, software rendering is not a claim)", async ({ page }) => {
  await page.goto("/");
  const mode = await page.locator(".stage").getAttribute("data-mode");
  test.skip(mode !== "webgl", "no WebGL on this runner");
  const stats = await page.evaluate(async () => {
    const deltas: number[] = [];
    let last = performance.now();
    const end = last + 3000;
    await new Promise<void>((resolve) => {
      const tick = (t: number) => { deltas.push(t - last); last = t; window.scrollBy(0, 40); if (t < end) requestAnimationFrame(tick); else resolve(); };
      requestAnimationFrame(tick);
    });
    deltas.sort((a, b) => a - b);
    return { n: deltas.length, p50: deltas[Math.floor(deltas.length * 0.5)], p95: deltas[Math.floor(deltas.length * 0.95)], tier: document.querySelector("[data-testid=scene-canvas]")?.getAttribute("data-tier") };
  });
  console.log(`BENCH NR-05 frame time: ${JSON.stringify(stats)} (headless Chromium on a CI runner)`);
  expect(stats.n).toBeGreaterThan(5);
});

test("narrative has no serious accessibility violations (NR-03)", async ({ page }) => {
  await page.goto("/");
  const res = await new AxeBuilder({ page }).disableRules(["color-contrast"]).analyze();
  const bad = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(bad.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
});
