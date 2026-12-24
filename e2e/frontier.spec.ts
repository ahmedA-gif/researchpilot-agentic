import { test, expect } from "@playwright/test";
import JSZip from "jszip";
import { readFile } from "node:fs/promises";

test.beforeEach(async ({ page }) => {
  const records: object[] = [];
  await page.addInitScript(() => {
    localStorage.setItem("researchpilot.project.v1", "example-project");
    Object.defineProperty(window, "speechSynthesis", {
      value: {
        getVoices: () => [],
        cancel() {},
        speak(u: SpeechSynthesisUtterance) {
          document.documentElement.dataset.voice = u.lang;
          u.onstart?.({} as SpeechSynthesisEvent);
          u.onboundary?.({
            charIndex: u.text.indexOf("Retrieval-augmented"),
          } as SpeechSynthesisEvent);
        },
      },
    });
    Object.defineProperty(window, "SpeechRecognition", {
      value: class {
        onresult!: Function;
        start() {
          this.onresult({ results: [[{ transcript: "Explain this method" }]] });
        }
        abort() {}
      },
    });
  });
  await page.route("**/studio", (route) => route.fulfill({ json: records }));
  await page.route("**/studio/{turn,deck}", (route) => {
    const body = route.request().postDataJSON();
    const entry = {
      id: "test-" + records.length,
      kind: body.task ? "session_turn" : "deck",
      body: body.task
        ? {
            ...body,
            title: "Retrieval study",
            status: "supported",
            answer: "An audited finding.",
            next_step: "What changes?",
            source_count: 1,
            refs: [
              {
                paper: "example-paper-0",
                title: "Paper one",
                quote: "Retrieval-augmented generation",
                evidence_id: "example-evidence-0",
                page: 0,
              },
            ],
          }
        : body,
    };
    records.unshift(entry);
    return route.fulfill({ json: entry });
  });
});

test("Studio, mobile layout, spatial controls and milestones", async ({
  page,
}, info) => {
  await page.goto("/missions");
  await expect(page.locator(".mission")).toHaveCount(10);
  await page.waitForTimeout(1000);
  await page.screenshot({
    path: info.outputPath("missions.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.locator(".m9").click();
  await page.getByLabel("Find a node").fill("Lewis");
  await page.getByLabel("Select a node").selectOption({ index: 0 });
  await expect(page.locator(".constellation svg").first()).toBeVisible();
  await page.goto("/supervisor");
  await page.getByLabel("Activity").selectOption("milestone");
  await expect(page.locator("input[type=date]")).toBeVisible();
});

test("Voice activation, dictation, word tracking and stop", async ({
  page,
}) => {
  await page.goto("/copilot?paper=example-paper-0");
  await page.getByText("Enable spoken replies").click();
  await page.getByLabel("Conversation language").selectOption("Spanish");
  await page.getByLabel("Send on speech end").check();
  await page.getByRole("button", { name: "Dictate" }).click();
  await expect(page.locator(".reading-word")).toHaveText("Retrieval-augmented");
  await expect(page.locator("html")).toHaveAttribute("data-voice", "es-ES");
  await page.getByText("Stop speaking").click();
  await expect(page.locator(".reading-word")).toHaveCount(0);
});

test("Defense follow-up, sentence batching, timeline, radar, methods and consent", async ({
  page,
}) => {
  test.setTimeout(60000);
  for (const [path, button] of [
    ["defense", "Start defense"],
    ["firewall", "Check sentences"],
    ["timeline", "Compare papers"],
    ["radar", "Assess opportunity"],
    ["detective", "Audit methods"],
    ["learning", "Suggest preferences"],
  ]) {
    await page.goto("/" + path);
    const action = page.getByRole("button", { name: button });
    if (path === "learning") {
      await page
        .getByLabel("Skills and study goals")
        .fill("Prefer short examples");
      await expect(action).toBeDisabled();
      await page.getByLabel(/Analyze up to/).check();
    }
    if (path === "firewall")
      await page
        .getByLabel("Manuscript sentences")
        .fill("First sentence. Second sentence.");
    await action.click();
    await expect(page.locator(".turn-card h3")).toHaveText("Retrieval study");
    if (path === "firewall")
      await expect(page.locator(".turn-history")).toHaveCount(2);
    if (path === "learning")
      await expect(page.getByLabel("Proposed context")).toHaveValue(
        "An audited finding.",
      );
    if (path === "defense") {
      await page
        .getByLabel("Your reply")
        .fill("We compared against random sampling.");
      const request = page.waitForRequest("**/studio/turn");
      await page.getByText("Submit answer").click();
      expect((await request).postDataJSON().parent).toBe("test-0");
    }
  }
});

test("Edit, present, save and export a linked animated deck", async ({
  page,
}, info) => {
  await page.goto("/slides");
  await page.getByText("Generate audited slide").click();
  await page.getByLabel("Slide heading").fill("New heading");
  await page.getByLabel("Presenter note").fill("Discuss the baseline");
  await page.getByRole("button", { name: "Present", exact: true }).click();
  await page.keyboard.press("ArrowLeft");
  await expect(page.locator(".cover-slide")).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(page.locator(".finding-slide")).toBeVisible();
  await page.waitForTimeout(1000);
  await page.screenshot({ path: info.outputPath("slide.png") });
  await page.keyboard.press("Escape");
  const pending = page.waitForEvent("download", { timeout: 12000 });
  await page.getByText("Export PowerPoint").click();
  const zip = await JSZip.loadAsync(
    await readFile(await (await pending).path()),
  );
  const xml = await zip.file("ppt/slides/slide2.xml")!.async("string");
  expect(xml).toContain("New heading");
  expect(xml).not.toContain("Discuss the baseline");
  expect(
    await zip.file("ppt/notesSlides/notesSlide2.xml")!.async("string"),
  ).toContain("Discuss the baseline");
  expect(xml).toContain("<p:fade/>");
  expect(
    await zip.file("ppt/slides/_rels/slide2.xml.rels")!.async("string"),
  ).toContain("example-paper-0");
  expect(
    await zip.file("ppt/notesSlides/notesSlide2.xml")!.async("string"),
  ).toContain("Retrieval-augmented generation");
  await page.reload();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByLabel("Presenter note")).toHaveValue(
    "Discuss the baseline",
  );
});
