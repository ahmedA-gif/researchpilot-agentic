import { test, expect } from "@playwright/test";

test("speech is previewed, a paper search is editable and claims can be inspected", async ({
  page,
}) => {
  await page.addInitScript(() => {
    class Input {
      onresult!: (e: unknown) => void;
      onend!: () => void;
      start() {
        this.onresult({
          results: [[{ transcript: "Find papers on coastal erosion" }]],
        });
        this.onend();
      }
      abort() {}
    }
    Object.defineProperty(window, "SpeechRecognition", { value: Input });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Research assistant" }).click();
  await page.getByRole("button", { name: "Start listening" }).click();
  await expect(page.getByLabel("Assistant input")).toHaveValue(
    "Find papers on coastal erosion",
  );
  await page.getByRole("button", { name: "Preview command" }).click();
  await page.getByRole("button", { name: /Find papers on/ }).click();
  await expect(page.getByLabel("Literature search query")).toHaveValue(
    "coastal erosion",
  );
  await page.keyboard.press("Escape");
  await page.locator(".review-brief").click();
  await expect(page.getByText(/claims need review/).last()).toBeVisible();
  await page.locator(".check-row").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
});

test("selection translation preserves source text and unknown instructions stay inert", async ({
  page,
}) => {
  await page.route("**/api/v1/assistant", async (r) => {
    const data = r.request().postDataJSON();
    await r.fulfill({
      json:
        data.mode === "translate"
          ? { action: "translation", text: "Pregunta de investigación" }
          : { action: "open", text: "https://example.invalid/" },
    });
  });
  await page.goto("/");
  const source = page.locator("#research-question");
  const original = await source.innerText();
  await source.evaluate((el) => window.getSelection()?.selectAllChildren(el));
  await page.keyboard.press("Alt+j");
  await expect(page.getByLabel("Assistant input")).toHaveValue(original);
  await page.getByRole("button", { name: "Translate text" }).click();
  await expect(page.locator(".translation")).toContainText(
    "Pregunta de investigación",
  );
  await page.getByRole("button", { name: "Command", exact: true }).click();
  await page.getByLabel("Assistant input").fill("Do an arbitrary action");
  await page.getByRole("button", { name: "Preview command" }).click();
  await expect(page.getByRole("alert")).toContainText("manual input");
  await page.keyboard.press("Escape");
  await expect(source).toHaveText(original);
});
