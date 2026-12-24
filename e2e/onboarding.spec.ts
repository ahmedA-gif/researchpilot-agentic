import { test, expect } from "@playwright/test";

test("welcome tour, password and first project fit on desktop and phone", async ({
  page,
}, info) => {
  await page.route("**/api/v1/auth/session", (route) =>
    route.fulfill({ json: { authenticated: false } }),
  );
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await page.getByLabel("Workspace password").waitFor();
    await page.screenshot({
      path: info.outputPath("welcome-" + width + ".png"),
      animations: "disabled",
    });
    for (const label of ["Verify", "Review", "Discover"]) {
      const button = page.getByRole("button", { name: new RegExp(label) });
      await button.click();
      await expect(button).toHaveAttribute("aria-pressed", "true");
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
    }
  }
  await page.unroute("**/api/v1/auth/session");
  await page.route("**/api/v1/projects", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.reload();
  await page.getByRole("button", { name: "Create a project" }).click();
  await expect(page.getByLabel("Project name")).toBeVisible();
});

test("tool finder opens by keyboard, filters and navigates", async ({
  page,
}, info) => {
  await page.goto("/");
  await page.locator(".bento-grid").waitFor();
  await page.keyboard.press("Control+k");
  const search = page.getByRole("searchbox", { name: "Search tools" });
  await expect(search).toBeFocused();
  await page.screenshot({
    path: info.outputPath("finder.png"),
    animations: "disabled",
  });
  await search.fill("missing-tool");
  await expect(page.getByText(/No matching tools/)).toBeVisible();
  await search.fill("peer");
  await search.press("Enter");
  await expect(page).toHaveURL(/\/review$/);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.locator(".bento-grid").waitFor();
  await page.screenshot({
    path: info.outputPath("phone.png"),
    animations: "disabled",
  });
});

test("graph opens the selected paper and reduced motion holds the illustration still", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const art = page.locator(".horizon");
  await expect
    .poll(() => art.evaluate((el) => (el as HTMLCanvasElement).width))
    .toBeGreaterThan(300);
  const before = await art.evaluate((el) =>
    (el as HTMLCanvasElement).toDataURL(),
  );
  await page.mouse.move(422, 230);
  await page.waitForTimeout(150);
  expect(
    (await art.evaluate((el) => (el as HTMLCanvasElement).toDataURL())) ===
      before,
  ).toBe(true);
  const node = page.locator(".source-node").first();
  await node.focus();
  await node.press("Enter");
  await expect(page).toHaveURL(/\/reader\?paper=.+/);
  await expect(page.locator("main h1").first()).toBeVisible();
});

test("new project shows actionable source choices", async ({ page }, info) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New project", exact: true }).click();
  await page.getByLabel("Project name").fill("New project tour");
  await page
    .getByRole("button", { name: "Create project", exact: true })
    .click();
  await expect(page.getByText("Start with a source")).toBeVisible();
  await page.screenshot({
    path: info.outputPath("start.png"),
    animations: "disabled",
  });
  await page.getByRole("button", { name: "Find papers", exact: true }).click();
  await expect(page.getByLabel("Literature search query")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Upload PDF", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
});
