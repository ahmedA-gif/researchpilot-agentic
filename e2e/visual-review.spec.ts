import { test, expect } from "@playwright/test";
test("desktop layouts and scientific plots", async ({ page }, testInfo) => {
  test.setTimeout(90000);
  await page.setViewportSize({ width: 1360, height: 880 });
  for (const [i, path] of [
    "/",
    "/reader",
    "/simulation",
    "/evidence",
  ].entries()) {
    await page.goto(path);
    await page.waitForSelector(i ? ".sheet" : ".bento-grid");
    if (i === 2) {
      await page.getByLabel("Color theme").selectOption("dark");
      await page.getByText("Run simulation").click();
      await page.waitForSelector('svg[aria-label="Correct votes by round"]');
    }
    await expect(page.locator("main").first()).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(1360);
    await page.screenshot({
      path: testInfo.outputPath("layout-" + i + ".png"),
      animations: "disabled",
    });
  }
});
