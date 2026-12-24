import { expect, test } from "@playwright/test";

test("reviewer receives a request, submits independently, then loses access", async ({
  page,
  browser,
}) => {
  test.setTimeout(60000);
  await page.goto("/team");
  await page.getByLabel("Member name").fill("QA reviewer");
  await page.getByRole("button", { name: "Create 30-day invitation" }).click();
  const url = await page.getByLabel("Private invitation link").inputValue();
  await page.goto("/requests");
  await page.getByLabel("Assign to").selectOption({ label: "QA reviewer" });
  await page
    .getByLabel("Message or manuscript excerpt")
    .fill("Validate statistical assumptions");
  await page.getByRole("button", { name: "Submit task" }).click();
  await expect(
    page.getByText("Validate statistical assumptions", { exact: true }),
  ).toBeVisible();
  const guest = await browser.newPage();
  try {
    await guest.goto(url);
    await guest.getByLabel("Activity").selectOption("review");
    await guest
      .getByLabel("Open request")
      .selectOption({ label: "Validate statistical assumptions" });
    await guest
      .getByLabel("Message or manuscript excerpt")
      .fill("Inspect independent sampling");
    await guest.getByRole("button", { name: "Submit review" }).click();
    await expect(
      guest.getByText("Inspect independent sampling", { exact: true }),
    ).toBeVisible();
    await expect(
      guest.getByLabel("Open request").locator("option"),
    ).toHaveCount(1);
    await page.reload();
    await page.getByLabel("Activity").selectOption("resolution");
    await page
      .getByLabel("Open request")
      .selectOption({ label: "Validate statistical assumptions" });
    await page
      .getByLabel("Message or manuscript excerpt")
      .fill("Include a sensitivity check");
    await page.getByRole("button", { name: "Submit resolution" }).click();
    await expect(
      page.getByText("Include a sensitivity check", { exact: true }),
    ).toBeVisible();
    await page.goto("/team");
    await page.getByRole("button", { name: "Revoke access" }).click();
    await expect(
      page.getByRole("button", { name: "Revoke access" }),
    ).toHaveCount(0);
    await expect(guest.getByText(/expired or been revoked/)).toBeVisible({
      timeout: 21000,
    });
    await expect(
      guest.getByText("Inspect independent sampling", { exact: true }),
    ).toHaveCount(0);
  } finally {
    await guest.close();
  }
});

test("library passage search opens its evidence inspector", async ({
  page,
}) => {
  await page.goto("/library");
  await page.getByText("Search inside papers").click();
  await page.getByLabel("Passage query").fill("retrieval");
  await page.getByRole("button", { name: "Find passages" }).click();
  await page.locator("details .entry button").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
});

test("each navigation link loads its own workspace without runtime errors", async ({
  page,
}) => {
  test.setTimeout(90000);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => {
    if (response.status() >= 400) errors.push(response.url());
  });
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  await expect(nav.getByRole("link")).toHaveCount(6);
  const launcher = nav.getByRole("button", {name:/All tools/});
  await launcher.click();
  const links = page.getByRole("dialog").getByRole("link");
  await expect(links).toHaveCount(22);
  const paths = await links.evaluateAll((nodes) =>
    nodes.map((node) => node.getAttribute("href")),
  );
  expect(new Set(paths).size).toBe(22);
  for (const [index, path] of paths.entries()) {
    await links.nth(index).click();
    await expect(page).toHaveURL(new URL(path!, page.url()).href);
    await expect(page.locator("main h1").first(), path!).toBeVisible();
    await launcher.click();
    await expect(links.nth(index)).toHaveAttribute("aria-current", "page");
  }
  expect(errors).toEqual([]);
});

test("find literature highlights the requested lines in the selected real PDF", async ({
  page,
  request,
}) => {
  const fs = await import("node:fs");
  const fixture = "output/pdf/expanded-benchmark/scifact-p1.pdf";
  const pdf = fs.existsSync(fixture) ? fs.readFileSync(fixture) :
    (await import("node:child_process")).execFileSync("uv",["run","--no-sync","python","-c",[
      "import pymupdf,sys",
      "doc=pymupdf.open()",
      "page=doc.new_page()",
      "page.insert_text((48,145),'The corpus used for COVID-19 claims is CORD-19.')",
      "page.insert_text((48,425),'We test domain adaptation on a separate task.')",
      "sys.stdout.buffer.write(doc.tobytes())"
    ].join("\n")]);
  const headers = { "X-Requested-With": "ResearchPilot" };
  const created = await request.post("/api/v1/projects", {
    headers,
    data: { name: "PDF navigation QA", question: "How is evidence retrieved?" },
  });
  const pid = (await created.json()).id;
  const uploaded = await request.post(
    "/api/v1/projects/" + pid + "/documents",
    {
      headers,
      multipart: {
        file: {
          name: "scifact.pdf",
          mimeType: "application/pdf",
          buffer: pdf,
        },
      },
    },
  );
  expect(uploaded.status()).toBe(201);
  await page.addInitScript(
    (id) => localStorage.setItem("researchpilot.project.v1", id),
    pid,
  );
  await page.route("**/api/v1/projects/*/search?*", (route) =>
    route.fulfill({ json: { papers: [], highlights: {} } }),
  );
  await page.goto("/");
  for (const [q, phrase] of [
    ["What corpus was used for COVID-19 claims?", "CORD-19"],
    ["What is domain adaptation?", "domain adaptation"],
  ]) {
    await page.getByRole("button", { name: /Find literature/ }).click();
    await page.getByLabel("Literature search query").fill(q);
    await page.getByRole("button", { name: "Search", exact: true }).click();
    const hit = page.locator(".query-hit").filter({ hasText: phrase }).first();
    await hit.getByRole("button", { name: /Open PDF · page 1/ }).click();
    const modal = page.getByRole("dialog");
    await expect(modal.locator("mark")).toContainText(phrase);
    await expect(modal.locator(".page-quote-outline").first()).toBeInViewport();
    await expect(modal.locator(".page-quote-outline").first()).toHaveCSS(
      "animation-name",
      "page-quote-reveal",
    );
    await modal.getByText("Replay page highlight").click();
    await expect(modal.getByText("Open PDF at page 1")).toHaveAttribute(
      "href",
      /#page=1$/,
    );
    await page.keyboard.press("Escape");
  }
});
