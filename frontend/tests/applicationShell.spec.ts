import { expect, test } from "@playwright/test";

test.use({ deviceScaleFactor: 2 });

test("shell keeps clinical input while hiding, compacting and restoring navigation", async ({ page }, testInfo) => {
  await page.goto("/?storage=temporary");
  const shell = page.locator(".application-shell");
  const header = shell.locator(".shell-header");
  const sidebar = shell.locator(".shell-sidebar");
  const workspace = shell.locator(".shell-workspace");
  const mainNavigation = sidebar.getByRole("navigation", { name: "Main navigation" });
  await expect(header).toHaveCSS("height", "40px");
  await expect(sidebar).toHaveCSS("width", "184px");
  await expect(mainNavigation.getByRole("link", { name: "Home" })).toHaveAttribute("aria-current", "page");
  await expect(mainNavigation.getByRole("link", { name: "Home" })).toHaveCSS("height", "40px");
  await expect(mainNavigation.getByRole("link", { name: "Home" }).locator("svg")).toHaveCSS("width", "18px");
  await expect(mainNavigation.getByRole("link", { name: "Home" })).toHaveCSS("box-shadow", "none");
  await expect(header).toHaveCSS("background-color", await sidebar.evaluate(el =>
    getComputedStyle(el.parentElement!).backgroundColor));
  await expect(mainNavigation.getByRole("link", { name: "Cases" })).toHaveAttribute("href", "/cases?storage=temporary");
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
  const clinicalRequests: string[] = [];
  page.on("request", request => {
    if (/\/api\/(?:reports|patients|persistent)\b/.test(request.url())) clinicalRequests.push(request.method());
  });
  const writing = page.getByRole("region", { name: "Clinical writing" });
  const measure = () => writing.evaluate(el => {
    const doc = document.scrollingElement!;
    return { documentHeight: doc.scrollHeight - doc.clientHeight, documentWidth: doc.scrollWidth - doc.clientWidth,
      workspaceHeight: el.scrollHeight - el.clientHeight, workspaceTop: el.scrollTop, documentTop: doc.scrollTop };
  });
  expect(await measure()).toMatchObject({ documentHeight: 0, documentWidth: 0, documentTop: 0 });
  expect((await measure()).workspaceHeight).toBeGreaterThan(0);
  const headerTop = (await header.boundingBox())!.y;
  const context = page.getByRole("complementary", { name: "Patient and case context" });
  const contextTop = (await context.boundingBox())!.y;
  await writing.hover();
  await writing.evaluate(el => { el.scrollTop = 0; });
  await page.mouse.wheel(0, 1000);
  await expect.poll(async () => (await measure()).workspaceTop).toBeGreaterThan(0);
  expect((await header.boundingBox())!.y).toBe(headerTop);
  expect((await context.boundingBox())!.y).toBe(contextTop);
  await header.getByRole("button", { name: "Show sidebar" }).click();
  await editor.scrollIntoViewIfNeeded();
  await expect(editor).toBeInViewport();
  await page.screenshot({ path: testInfo.outputPath("long-report.png") });
  await expect(mainNavigation.getByRole("link", { name: "Cases" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", { name: "Cases" })).toBeVisible();
  await header.getByRole("button", { name: "Hide sidebar" }).click();
  await expect(shell).toHaveAttribute("data-sidebar", "hidden");
  await expect(sidebar).toHaveCount(0);
  await expect.poll(async () => (await workspace.boundingBox())!.x).toBe(0);
  await page.screenshot({ path: testInfo.outputPath("hidden.png") });
  await page.setViewportSize({ width: 1023, height: 700 });
  await expect(shell).toHaveAttribute("data-sidebar", "hidden");
  await header.getByRole("button", { name: "Show sidebar" }).click();
  await expect(sidebar).toHaveCSS("width", "56px");
  const compact = header.getByRole("button", { name: "Hide sidebar" });
  await expect(compact).toHaveAttribute("aria-expanded", "true");
  const monogram = header.locator(".shell-compact-mark img");
  await expect(monogram).toHaveCSS("height", "26px");
  const monogramBox = (await monogram.boundingBox())!;
  expect(monogramBox.width / monogramBox.height).toBeCloseTo(818 / 732, 2);
  expect(monogramBox.y + monogramBox.height / 2).toBeCloseTo(headerTop + 20, 1);
  const compactPosition = await compact.boundingBox();
  await page.mouse.move(300, 10);
  await expect(header.locator(".shell-compact-mark")).toBeVisible();
  await compact.hover();
  await expect(header.locator(".shell-compact-mark")).toBeHidden();
  expect(await compact.boundingBox()).toEqual(compactPosition);
  await page.mouse.move(300, 10);
  await expect(header.locator(".shell-compact-mark")).toBeVisible();
  await expect(page.getByRole("tooltip").filter({ hasText: "Patients" })).toBeHidden();
  await page.screenshot({ path: testInfo.outputPath("compact.png") });
  await compact.focus();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Shift+Tab");
  await expect(compact).toBeFocused();
  await expect(header.locator(".shell-compact-mark")).toBeHidden();
  await page.keyboard.press("Enter");
  const restore = header.getByRole("button", { name: "Show sidebar" });
  await expect(restore).toBeFocused();
  await expect(restore).toHaveCSS("outline-offset", "-3px");
  await expect(restore).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByRole("dialog", { name: "Navigation" })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Main navigation" })).toHaveCount(0);
  await page.keyboard.press("Enter");
  await expect(compact).toBeFocused();
  for (const [width, height] of [[768, 650], [1023, 700], [1024, 700], [1200, 720], [1280, 720],
    [1366, 768], [1536, 864], [1920, 1080], [3440, 1440]]) {
    await page.setViewportSize({ width, height });
    await expect(shell).toHaveAttribute("data-sidebar", width >= 1024 ? "expanded" : "compact");
    await expect(sidebar).toHaveCSS("width", width >= 1024 ? "184px" : "56px");
    expect(await measure()).toMatchObject({ documentHeight: 0, documentWidth: 0, documentTop: 0 });
    if (width === 1024) expect((await workspace.boundingBox())!.width).toBe(840);
    if (width === 1366) await page.screenshot({ path: testInfo.outputPath("laptop.png") });
    if (width === 3440) await page.screenshot({ path: testInfo.outputPath("ultrawide.png") });
  }
  await expect(editor).toHaveValue("Synthetic finding retained through navigation layout changes.");
  expect(await textarea?.evaluate(node => node.isConnected)).toBe(true);
  expect(clinicalRequests).toEqual([]);
});

test.describe("touch navigation", () => {
  test.use({ hasTouch: true, viewport: { width: 390, height: 640 }, reducedMotion: "reduce" });

  test("toggles directly without hover and keeps the footer reachable", async ({ page }) => {
    await page.goto("/?storage=temporary");
    const shell = page.locator(".application-shell");
    await expect(shell).toHaveAttribute("data-sidebar", "compact");
    await expect(shell).toHaveCSS("transition-duration", "0s");
    await page.getByRole("button", { name: "Hide sidebar" }).tap();
    await expect(page.getByRole("dialog", { name: "Navigation" })).toHaveCount(0);
    await expect(shell).toHaveAttribute("data-sidebar", "hidden");
    await expect(page.getByRole("navigation", { name: "Main navigation" })).toHaveCount(0);
    await page.getByRole("button", { name: "Show sidebar" }).tap();
    const footer = shell.locator(".shell-sidebar .shell-footer");
    await expect(footer.getByRole("button", { name: "Sign out" })).toBeVisible();
    await page.getByRole("button", { name: "Open synthetic example" }).tap();
    const editorToggle = shell.locator(".shell-header").getByRole("button", { name: "Show sidebar" });
    await expect(shell.locator(".shell-compact-mark")).toBeHidden();
    await editorToggle.tap();
    await expect(shell).toHaveAttribute("data-sidebar", "compact");
    await expect(page.locator("footer.report-action-footer")).toBeInViewport();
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

test("a failed sidebar write keeps feedback and long Unicode identity inside the shell", async ({ page }) => {
  const name = "Synthetic Vérification " + "李".repeat(36);
  const roles = ["Pathologist", "Laboratory Administrator", "Accessioning Staff"];
  let fail = true;
  let started = false;
  let release = () => {};
  const firstWrite = new Promise<void>(resolve => { release = resolve; });
  const patches: unknown[] = [];
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: "synthetic-shell", name, csrf: "fixture", roles, workspace_preferences: true,
  } }));
  await page.route("**/api/workspace/preferences", async route => {
    if (route.request().method() === "GET") return route.fulfill({ json: {} });
    patches.push(route.request().postDataJSON());
    if (!started) { started = true; await firstWrite; }
    return route.fulfill({ status: fail ? 503 : 200, json: {} });
  });
  await page.setViewportSize({ width: 1024, height: 320 });
  await page.goto("/?storage=temporary");
  const sidebar = page.locator(".shell-sidebar");
  await expect(sidebar.getByText(name)).toBeVisible();
  await expect(sidebar.getByText(roles.join(", "))).toBeVisible();
  await sidebar.getByRole("button", { name: "Sign out" }).scrollIntoViewIfNeeded();
  await expect(sidebar.getByRole("button", { name: "Sign out" })).toBeInViewport();
  expect(await sidebar.evaluate(el => el.scrollWidth - el.clientWidth)).toBe(0);
  await page.getByRole("button", { name: "Hide sidebar" }).click();
  await expect.poll(() => started).toBe(true);
  await page.getByRole("button", { name: "Show sidebar" }).click();
  release();
  const retry = page.getByRole("button", { name: "Retry saving preferences" });
  await expect(retry).toBeVisible();
  await expect(sidebar).toBeVisible();
  await expect(page.locator(".application-shell")).toHaveCSS("grid-template-rows", "40px 280px");
  expect(await page.evaluate(() => document.scrollingElement!.scrollHeight - document.scrollingElement!.clientHeight)).toBe(0);
  fail = false;
  await retry.click();
  await expect.poll(() => patches).toEqual([{ sidebar_expanded: false }, { sidebar_expanded: true }]);
  await expect(retry).toBeHidden();
  await expect(sidebar).toBeVisible();
});
