import { test, expect } from "@playwright/test";

test("Shared replay follows decisions, playback, filters and reviewer visibility", async ({
  page,
  browser,
}, info) => {
  test.setTimeout(90000);
  page.setDefaultTimeout(12000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const root = "/api/v1/projects/example-project";
  const send = async (path: string, data: object) => {
    const res = await page.request.post(root + path, {
      data,
      headers: { "X-Requested-With": "ResearchPilot" },
    });
    expect(res.ok()).toBeTruthy();
    return res.json();
  };
  const invite = await send("/members", {
    name: "Replay observer",
    role: "reader",
  });
  await page.addInitScript(() =>
    localStorage.setItem("researchpilot.project.v1", "example-project"),
  );
  const milestone = (
    await send("/room", {
      kind: "milestone",
      due: "2030-04-12",
      text: "Methods appendix",
    })
  ).messages.at(-1).id;
  for (const text of ["Original revision", "Revised appendix"])
    await send("/room", { kind: "revision", target: milestone, text });
  await page.goto("/supervisor");
  const panel = page.getByRole("region", { name: "Shared Evidence Replay" });
  await expect(panel).toBeVisible();
  async function submit(kind: string, text: string, prior = false) {
    await page
      .getByRole("combobox", { name: "Activity", exact: true })
      .selectOption(kind);
    if (prior) await page.getByLabel("Builds on").selectOption({ index: 1 });
    await page.getByLabel("Message or manuscript excerpt").fill(text);
    await page.getByRole("button", { name: "Submit " + kind }).click();
    await expect(
      page.locator(".entry").filter({ hasText: text }).first(),
    ).toBeVisible();
  }
  await submit(
    "hypothesis",
    "Adaptive retrieval could reduce citation errors.",
  );
  await submit("decision", "Compare against a fixed retrieval budget.", true);
  await panel.getByLabel("Filter replay").selectOption("Milestones");
  await panel.getByLabel("Replay position").press("End");
  await panel.getByText("Compare with previous revision").click();
  await expect(panel.locator("details p")).toHaveText("Original revision");
  await panel.getByLabel("Filter replay").selectOption("Evidence");
  await panel
    .locator(".replay-chapters button")
    .filter({ hasText: "Compare against" })
    .click();
  await expect(panel.locator("h3")).toContainText("Compare against");
  await panel.getByRole("button", { name: /↖ hypothesis/ }).click();
  await expect(panel.locator("h3")).toContainText("Adaptive retrieval");
  await panel.getByLabel("Playback speed").selectOption("2");
  await panel.getByLabel("Play replay", { exact: true }).click();
  await expect(panel.locator("h3")).toContainText("Compare against", {
    timeout: 8000,
  });
  await panel.getByLabel("Pause replay").click();
  await panel.getByLabel("Previous event").click();
  await panel.getByLabel("Next event").click();
  await panel.getByLabel("Focus replay").click();
  await expect(panel.getByLabel("Exit focus")).toBeVisible();
  await page.keyboard.press("Escape");
  await panel.getByLabel("Replay position").press("Home");
  await expect(panel.getByLabel("Previous event")).toBeDisabled();
  await panel.getByLabel("Replay position").press("End");
  await page.waitForTimeout(850);
  await page.screenshot({ path: info.outputPath("replay.png") });
  await panel.getByText(/Share evidence or create/).click();
  await expect(
    panel.getByRole("button", { name: "Generate private recap" }),
  ).toBeEnabled();
  await panel.getByText("Collapse").click();
  await expect(panel.locator(".replay-grid")).toHaveCount(0);
  const guest = await browser.newPage({
    viewport: { width: 390, height: 844 },
    reducedMotion: "reduce",
  });
  try {
    await guest.goto("/room#" + invite.token);
    await guest.getByLabel("Filter replay").selectOption("Evidence");
    await guest.getByLabel("Replay position").press("End");
    await expect(guest.locator(".replay-scene h3")).toHaveText(
      "Compare against a fixed retrieval budget.",
    );
    await expect(guest.getByText(/Share evidence or create/)).toHaveCount(0);
    expect(
      await guest.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(390);
    expect(
      await guest
        .locator(".replay-scene h3")
        .evaluate((el) => getComputedStyle(el).animationName),
    ).toBe("none");
    await guest.screenshot({ path: info.outputPath("phone.png") });
    await send("/room", { kind: "revoke", target: invite.id, text: "Revoke" });
    await expect(guest.getByText(/expired or been revoked/)).toBeVisible({
      timeout: 10000,
    });
    await expect(guest.locator(".replay-scene")).toHaveCount(0);
  } finally {
    await guest.close();
  }
  expect(errors).toEqual([]);
});
