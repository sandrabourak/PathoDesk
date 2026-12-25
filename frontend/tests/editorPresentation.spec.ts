import { expect, test } from "@playwright/test";

test("editor metadata is read-only and the specimen accents follow selection", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  const clinicalRequests: string[] = [];
  page.on("request", request => {
    if (/\/api\/(?:reports|patients|persistent)\b/.test(request.url())) clinicalRequests.push(request.method());
  });
  const context = page.getByRole("button", { name: "Patient & case" });
  await expect(context).toHaveAttribute("aria-expanded", "false");
  const identity = page.getByRole("button", { name: "Patient identity" });
  await identity.click();
  const summary = page.locator(".report-overflow .report-patient-summary");
  await expect(summary).toBeFocused();
  await summary.press("Escape");
  await expect(identity).toBeFocused();
  await context.press("Enter");
  await expect(context).toHaveAttribute("aria-expanded", "true");
  for (const name of ["Patient information", "Case information"]) {
    const metadata = page.getByRole("region", { name });
    await expect(metadata.locator("dl")).toBeVisible();
    await expect(metadata.locator("input, textarea, select")).toHaveCount(0);
  }
  const panel = page.getByRole("complementary", { name: "Patient and case context" });
  const writing = page.getByRole("region", { name: "Clinical writing" });
  const scroller = page.getByRole("region", { name: "Report content" });
  const diagnosis = page.getByRole("textbox", { name: "Diagnosis", exact: true });
  const footer = page.locator("footer.report-action-footer");
  const patient = panel.getByRole("region", { name: "Patient information" });
  const caseInfo = panel.getByRole("region", { name: "Case information" });
  const assignment = panel.getByRole("region", { name: "Assignment" });
  await expect(context).toBeFocused();
  expect((await caseInfo.boundingBox())!.y).toBeGreaterThan((await patient.boundingBox())!.y);
  await page.setViewportSize({ width: 580, height: 800 });
  expect((await caseInfo.boundingBox())!.y).toBe((await patient.boundingBox())!.y);
  expect((await assignment.boundingBox())!.y).toBeGreaterThan((await patient.boundingBox())!.y);
  await page.setViewportSize({ width: 800, height: 800 });
  expect((await assignment.boundingBox())!.y).toBe((await patient.boundingBox())!.y);
  const panelBox = (await panel.boundingBox())!;
  expect((await writing.boundingBox())!.y).toBeGreaterThanOrEqual(panelBox.y + panelBox.height);
  expect(Math.abs(panelBox.width - (await scroller.boundingBox())!.width)).toBeLessThanOrEqual(1);
  const assignmentValue = assignment.getByText("Unassigned", { exact: true });
  for (const [size, pixels] of [["compact", 13], ["comfortable", 14], ["large", 17], ["extra-large", 19]] as const) {
    await page.evaluate(size => { document.documentElement.dataset.reportReadingSize = size; }, size);
    await expect(assignmentValue).toHaveCSS("font-size", `${pixels}px`);
    await expect(patient.locator("dd").first()).toHaveCSS("font-size", `${pixels}px`);
  }
  await diagnosis.fill("Synthetic diagnosis with context open");
  await diagnosis.evaluate(el => (el as HTMLTextAreaElement).setSelectionRange(2, 8));
  await page.setViewportSize({ width: 1366, height: 800 });
  await expect(panel).toHaveCSS("width", "240px");
  await page.setViewportSize({ width: 390, height: 800 });
  await expect(context).toHaveAttribute("aria-expanded", "true");
  await expect(diagnosis).toBeFocused();
  expect(await diagnosis.evaluate(el => [(el as HTMLTextAreaElement).selectionStart, (el as HTMLTextAreaElement).selectionEnd])).toEqual([2, 8]);
  await scroller.evaluate(el => { el.scrollTop = el.scrollHeight; });
  await expect(panel).not.toBeInViewport();
  await expect(footer).toBeInViewport({ ratio: 1 });
  await panel.press("Escape");
  await expect(context).toBeFocused();
  await expect(panel).toBeHidden();
  await expect(diagnosis).toHaveValue("Synthetic diagnosis with context open");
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
  expect(clinicalRequests).toEqual([]);
});

test("the clinical workspace keeps navigation local and the action footer clear of the writing fields", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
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
  const topBar = shell.locator(".shell-header");
  await expect(topBar.getByRole("heading", { name: "Report editor" })).toBeVisible();
  await expect(heading).toHaveCount(1);
  await expect(page.locator("main .report-editor-header")).toHaveCount(0);
  await expect(topBar).toHaveCSS("height", "40px");
  await expect(topBar.getByRole("link", { name: "Cases" })).toBeVisible();
  await expect(topBar).toContainText("Synthetic data only");
  await expect(diagnosis).toBeInViewport({ ratio: 1 });
  await expect(context).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByRole("button", { name: "New case", exact: true })).toHaveCount(0);
  const footer = page.locator("footer.report-action-footer");
  await expect(footer).toBeInViewport({ ratio: 1 });
  const panel = page.getByRole("complementary", { name: "Patient and case context" });
  const writing = page.getByRole("region", { name: "Clinical writing" });
  for (const width of [1366, 3440]) {
    await page.setViewportSize({ width, height: 768 });
    const panelBox = (await panel.boundingBox())!;
    const notice = (await page.locator(".session-notice").boundingBox())!;
    expect(panelBox.y - notice.y - notice.height).toBeLessThanOrEqual(4);
    expect(panelBox.x + panelBox.width).toBe(width);
    expect(panelBox.width).toBe(240);
    expect(panelBox.y + panelBox.height).toBe((await footer.boundingBox())!.y);
    await writing.evaluate(el => { el.scrollTop = el.scrollHeight; });
    expect(await panel.boundingBox()).toEqual(panelBox);
  }
  await page.setViewportSize({ width: 1366, height: 415 });
  await expect.poll(() => panel.evaluate(el => {
    el.scrollTop = el.scrollHeight;
    return el.scrollTop;
  })).toBeGreaterThan(0);
  await page.setViewportSize({ width: 1366, height: 768 });

  await diagnosis.fill("Synthetic unsaved diagnosis");
  await expect(diagnosis).toHaveCSS("outline-style", "solid");
  await diagnosis.press("Shift+Tab");
  await expect(diagnosis).toHaveCSS("outline-style", "solid");
  await page.getByRole("button", { name: "Show sidebar" }).click();
  await expect(shell).toHaveAttribute("data-sidebar", "expanded");
  const tabs = page.getByRole("list", { name: "Case specimens" });
  await tabs.getByRole("button", { name: /Specimen B/ }).click();
  const inlineWidth = (await writing.boundingBox())!.width;
  await context.click();
  await expect(panel).toBeHidden();
  expect((await writing.boundingBox())!.width).toBeGreaterThan(inlineWidth);
  await expect(page.locator(".report-patient-inline")).toBeVisible();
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
    await expect(page.getByRole("region", { name: "Report content" })).toHaveAttribute("data-context-wide", String(width !== 390));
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
    expect((await finalField.boundingBox())!.y + (await finalField.boundingBox())!.height, `Width ${width}`)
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
  await expect(topBar.getByRole("heading", { name: "Report editor" })).toHaveCount(0);
  expect(writes).toEqual([]);
});
