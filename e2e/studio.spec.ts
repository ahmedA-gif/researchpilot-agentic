import { expect, test } from "@playwright/test";

test("specialist pages, themes, annotation, memory, manuscript and simulation", async ({
  page,
}) => {
  test.setTimeout(100000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/reader");
  await page.getByLabel("Color theme").selectOption("paper");
  await page.getByRole("button", { name: "Use passage" }).first().click();
  await page
    .getByLabel("Note for the last selection")
    .fill("Replication needed");
  await page.getByRole("button", { name: "Save annotation" }).click();
  await expect(
    page.locator("blockquote").filter({ hasText: "Replication needed" }),
  ).toBeVisible();
  for (const [path, label, action] of [
    ["twin", "Approved research context", "Approve memory"],
    ["manuscripts", "Manuscript", "Save revision"],
  ]) {
    await page.goto("/" + path);
    await expect(page.locator("html")).toHaveAttribute("data-theme", "paper");
    await page.locator("textarea.writing").fill(label + " text");
    await page.getByRole("button", { name: action }).click();
    await expect(
      page.getByRole("button", { name: /^Load / }).first(),
    ).toBeVisible();
    await page.reload();
    await expect(page.locator("textarea.writing")).toHaveValue(label + " text");
  }
  await page.goto("/simulation");
  await page.getByRole("button", { name: "Run simulation" }).click();
  await expect(page.getByText("Sensitivity across 50 seeds")).toBeVisible();
  await page.getByLabel("Color theme").selectOption("dark");
  for (const path of [
    "novelty",
    "contradictions",
    "experiments",
    "review",
    "monitor",
    "team",
    "collections",
    "requests",
    "activity",
    "usage",
  ]) {
    await page.goto("/" + path);
    await expect(page.locator(".studio .sheet").first()).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.setViewportSize({ width: 390, height: 844 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
      path,
    ).toBeLessThanOrEqual(391);
  }
  expect(errors).toEqual([]);
});
