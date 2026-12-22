import { expect, test } from "@playwright/test";

test("shell keeps clinical input while hiding, compacting and restoring navigation", async ({ page }, testInfo) => {
  await page.goto("/?storage=temporary");
  const shell = page.locator(".application-shell");
  const header = shell.locator(".shell-header");
  const sidebar = shell.locator(".shell-sidebar");
  const workspace = shell.locator(".shell-workspace");
  const mainNavigation = sidebar.getByRole("navigation", { name: "Main navigation" });
  await expect(header).toHaveCSS("height", "56px");
  await expect(sidebar).toHaveCSS("width", "232px");
  await expect(mainNavigation.getByRole("link", { name: "Home" })).toHaveAttribute("aria-current", "page");
  await expect(mainNavigation.getByRole("link", { name: "Home" })).toHaveCSS("height", "40px");
  await expect(mainNavigation.getByRole("link", { name: "Home" }).locator("svg")).toHaveCSS("width", "18px");
  await expect(mainNavigation.getByRole("link", { name: "Home" })).toHaveCSS("box-shadow", "none");
  await expect(header).toHaveCSS("background-color", await sidebar.evaluate(el =>
    getComputedStyle(el.parentElement!).backgroundColor));
  await expect(mainNavigation.getByRole("link", { name: "Cases" })).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath("home.png") });
  await mainNavigation.getByRole("link", { name: "Patients" }).click();
  await expect(page.getByRole("heading", { name: "Patients", exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("patients.png") });
  await mainNavigation.getByRole("link", { name: "Home" }).click();
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  await expect(page.getByRole("heading", { name: "Report editor" })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("report-editor.png") });
  const editor = page.getByLabel("Comments", { exact: true });
  await editor.fill("Synthetic finding retained through navigation layout changes.");
  const textarea = await editor.elementHandle();
  await expect(mainNavigation.getByRole("link", { name: "Reports" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", { name: "Reports" })).toBeVisible();
  await header.getByRole("button", { name: "Hide sidebar" }).click();
  await expect(shell).toHaveAttribute("data-sidebar", "hidden");
  await expect(sidebar).toHaveCount(0);
  await expect.poll(async () => (await workspace.boundingBox())!.x).toBe(0);
  await page.screenshot({ path: testInfo.outputPath("hidden.png") });
  await page.setViewportSize({ width: 1024, height: 700 });
  await expect(shell).toHaveAttribute("data-sidebar", "hidden");
  await header.getByRole("button", { name: "Show sidebar" }).click();
  await expect(sidebar).toHaveCSS("width", "56px");
  const compact = header.getByRole("button", { name: "Expand sidebar" });
  await page.mouse.move(300, 10);
  await expect(header.locator(".shell-compact-mark")).toBeVisible();
  await mainNavigation.getByRole("link", { name: "Patients" }).hover();
  await expect(header.locator(".shell-compact-mark")).toBeHidden();
  await expect(page.getByRole("tooltip").filter({ hasText: "Patients" })).toBeVisible();
  await page.mouse.move(300, 10);
  await expect(header.locator(".shell-compact-mark")).toBeVisible();
  await expect(page.getByRole("tooltip").filter({ hasText: "Patients" })).toBeHidden();
  await page.screenshot({ path: testInfo.outputPath("compact.png") });
  await compact.focus();
  await page.keyboard.press("Enter");
  const overlay = page.getByRole("dialog", { name: "Navigation" });
  await expect(overlay.getByRole("link", { name: "Patients" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(overlay).toBeHidden();
  await expect(compact).toBeFocused();
  for (const [width, height] of [[767, 650], [768, 650], [1279, 900], [1280, 900], [1920, 1080]]) {
    await page.setViewportSize({ width, height });
    await expect(shell).toHaveAttribute("data-sidebar", width >= 1280 ? "expanded" : "compact");
  }
  await expect(editor).toHaveValue("Synthetic finding retained through navigation layout changes.");
  expect(await textarea?.evaluate(node => node.isConnected)).toBe(true);
});

test.describe("touch navigation", () => {
  test.use({ hasTouch: true, viewport: { width: 390, height: 640 }, reducedMotion: "reduce" });

  test("opens full navigation without hover and keeps the footer reachable", async ({ page }) => {
    await page.goto("/?storage=temporary");
    const shell = page.locator(".application-shell");
    await expect(shell).toHaveAttribute("data-sidebar", "compact");
    await expect(shell).toHaveCSS("transition-duration", "0s");
    const restore = page.getByRole("button", { name: "Expand sidebar" });
    await restore.tap();
    const overlay = page.getByRole("dialog", { name: "Navigation" });
    await expect(overlay.getByRole("link", { name: "Patients" })).toBeVisible();
    await overlay.getByRole("button", { name: "Hide sidebar" }).tap();
    await expect(shell).toHaveAttribute("data-sidebar", "hidden");
    await expect(page.getByRole("navigation", { name: "Main navigation" })).toHaveCount(0);
    await page.getByRole("button", { name: "Show sidebar" }).tap();
    const footer = shell.locator(".shell-sidebar .shell-footer");
    await expect(footer.getByRole("button", { name: "Sign out" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  });
});

test("the existing authenticated preference survives reload and responsive changes do not write", async ({ page }) => {
  let saved = { appearance: "hematoxylin-dark", reading_size: "comfortable", sidebar_expanded: true };
  const patches: unknown[] = [];
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: "synthetic-shell", name: "Synthetic Pathologist", csrf: "fixture", roles: ["Pathologist"], workspace_preferences: true,
  } }));
  await page.route("**/api/workspace/preferences", route => {
    if (route.request().method() === "PUT") {
      const patch = route.request().postDataJSON();
      patches.push(patch);
      saved = { ...saved, ...patch };
    }
    return route.fulfill({ json: saved });
  });
  await page.goto("/?storage=temporary");
  const shell = page.locator(".application-shell");
  await expect(shell).toHaveAttribute("data-sidebar", "expanded");
  await page.setViewportSize({ width: 1000, height: 700 });
  await expect(shell).toHaveAttribute("data-sidebar", "compact");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "Hide sidebar" }).click();
  await expect.poll(() => patches).toEqual([{ sidebar_expanded: false }]);
  await page.reload();
  await expect(shell).toHaveAttribute("data-sidebar", "hidden");
  await page.getByRole("button", { name: "Show sidebar" }).click();
  await expect.poll(() => patches).toEqual([{ sidebar_expanded: false }, { sidebar_expanded: true }]);
  await expect(page.getByText("Synthetic Pathologist", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign out", exact: true })).toBeVisible();
});
