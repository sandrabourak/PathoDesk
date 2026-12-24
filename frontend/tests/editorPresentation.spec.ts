import { expect, test } from "@playwright/test";

test("editor metadata is read-only and the specimen accents follow selection", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  const context = page.getByRole("button", { name: "Patient & case" });
  await expect(context).toHaveAttribute("aria-expanded", "false");
  await expect(page.locator(".report-patient-summary")).toBeVisible();
  await context.press("Enter");
  await expect(context).toHaveAttribute("aria-expanded", "true");
  for (const name of ["Patient information", "Case information"]) {
    const metadata = page.getByRole("region", { name });
    await expect(metadata.locator("dl")).toBeVisible();
    await expect(metadata.locator("input, textarea, select")).toHaveCount(0);
  }
  await context.click();
  await expect(page.getByRole("complementary", { name: "Patient and case context" })).toBeHidden();
  const tabs = page.getByRole("list", { name: "Case specimens" });
  const first = tabs.getByRole("button", { name: /Specimen A/ });
  const second = tabs.getByRole("button", { name: /Specimen B/ });
  const canvas = page.locator("#active-specimen-canvas");
  await expect(first).toHaveAttribute("aria-pressed", "true");
  await expect(canvas).toHaveAttribute("data-specimen-accent", "powder");
  await expect(canvas).toHaveCSS("border-top-color", "rgb(217, 232, 245)");
  await first.press("ArrowRight");
  await expect(second).toBeFocused();
  await expect(second).toHaveAttribute("aria-pressed", "true");
  await expect(canvas).toHaveAttribute("data-specimen-accent", "blush");
  await expect(canvas).toHaveCSS("border-top-color", "rgb(243, 220, 230)");
  const gross = page.getByLabel("Gross description", { exact: true });
  await gross.fill("Synthetic specimen B only.");
  await first.click();
  await expect(gross).not.toHaveValue("Synthetic specimen B only.");
  await second.click();
  await expect(gross).toHaveValue("Synthetic specimen B only.");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("the clinical workspace keeps navigation local and the action footer clear of the writing fields", async ({ page }) => {
  const preference = { appearance: "hematoxylin-dark", reading_size: "comfortable", sidebar_expanded: true };
  const writes: unknown[] = [];
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: "synthetic-editor", name: "Synthetic Pathologist", csrf: "fixture", roles: ["Pathologist"], workspace_preferences: true,
  } }));
  await page.route("**/api/workspace/preferences", route => {
    if (route.request().method() === "PUT") writes.push(route.request().postDataJSON());
    return route.fulfill({ json: preference });
  });
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/?storage=temporary");
  const shell = page.locator(".application-shell");
  await expect(shell).toHaveAttribute("data-sidebar", "expanded");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  await expect(shell).toHaveAttribute("data-sidebar", "hidden");
  const heading = page.getByRole("heading", { name: "Report editor" });
  const diagnosis = page.getByRole("textbox", { name: "Diagnosis", exact: true });
  const context = page.getByRole("button", { name: "Patient & case" });
  await expect(heading).toBeInViewport();
  await expect(diagnosis).toBeInViewport({ ratio: 1 });
  await expect(context).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByRole("button", { name: "New case", exact: true })).toHaveCount(0);
  const footer = page.locator("footer.report-action-footer");
  await expect(footer).toBeInViewport({ ratio: 1 });

  await diagnosis.fill("Synthetic unsaved diagnosis");
  await expect(diagnosis).toHaveCSS("outline-style", "solid");
  await diagnosis.press("Shift+Tab");
  await expect(diagnosis).toHaveCSS("outline-style", "solid");
  await page.getByRole("button", { name: "Show sidebar" }).click();
  await expect(shell).toHaveAttribute("data-sidebar", "expanded");
  const tabs = page.getByRole("list", { name: "Case specimens" });
  await tabs.getByRole("button", { name: /Specimen B/ }).click();
  await context.click();
  await expect(diagnosis).toHaveValue("Synthetic unsaved diagnosis");
  await expect(diagnosis).toHaveCSS("outline-style", "none");
  await expect(shell).toHaveAttribute("data-sidebar", "expanded");
  await page.getByRole("button", { name: "Preview report" }).click();
  await page.getByRole("dialog").press("Escape");
  await expect(shell).toHaveAttribute("data-sidebar", "expanded");

  for (const [width, appearance, size, sidebar] of [
    [1200, "hematoxylin-light", "comfortable", "expanded"], [960, "eosin-light", "large", "compact"],
    [390, "eosin-dark", "extra-large", "compact"], [1366, "hematoxylin-dark", "compact", "expanded"],
  ] as const) {
    await page.setViewportSize({ width, height: 720 });
    await expect(shell).toHaveAttribute("data-sidebar", sidebar);
    await page.evaluate(([appearance, size]) => {
      document.documentElement.dataset.appearance = appearance;
      document.documentElement.dataset.reportReadingSize = size;
    }, [appearance, size]);
    const comments = page.getByRole("textbox", { name: "Comments", exact: true });
    await comments.fill(Array.from({ length: 20 }, (_, line) => "Synthetic line " + line).join("\n"));
    await expect(comments).toHaveCSS("resize", "vertical");
    const finalField = page.getByLabel("Reporting pathologist");
    await finalField.focus();
    await finalField.evaluate(el => el.scrollIntoView({ block: "end" }));
    expect((await finalField.boundingBox())!.y + (await finalField.boundingBox())!.height)
      .toBeLessThanOrEqual((await footer.boundingBox())!.y + 1);
    await expect(footer).toBeInViewport({ ratio: 1 });
    expect(await page.locator(".shell-workspace").evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  }
  await page.getByRole("button", { name: "Hide sidebar" }).click();
  await expect(shell).toHaveAttribute("data-sidebar", "hidden");
  await page.evaluate(() => history.back());
  const decision = page.getByRole("dialog", { name: "Unsaved report changes" });
  await decision.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(shell).toHaveAttribute("data-sidebar", "hidden");
  await page.evaluate(() => history.back());
  await decision.getByRole("button", { name: "Keep working copy and continue" }).click();
  await expect(shell).toHaveAttribute("data-sidebar", "expanded");
  expect(writes).toEqual([]);
});
