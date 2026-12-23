import { expect, test } from "@playwright/test";

test("expired work stays hidden and only the same user recovers the working copy", async ({ page }) => {
  let account = 0;
  await page.route("**/api/auth/session", async route => {
    if (!account) {
      await route.fulfill({ status: 401, json: { detail: "Sign in" } });
      return;
    }
    await route.fulfill({ json: { id: String(account), name: "Synthetic " + account, csrf: "fixture", roles: ["Pathologist"] } });
  });
  const refresh = () => page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await page.goto("/?storage=temporary");
  await expect(page.getByRole("link", { name: "Sign in", exact: true })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main navigation" })).toHaveCount(0);

  account = 1;
  await refresh();
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  const comments = page.getByLabel("Comments", { exact: true });
  await comments.fill("Unsaved synthetic private draft");
  const writes: string[] = [];
  page.on("request", request => {
    if (request.method() === "PUT" && request.url().includes("/api/reports/drafts/")) writes.push(request.url());
  });

  account = 0;
  await refresh();
  await expect(page.getByRole("heading", { name: "Workspace locked" })).toBeVisible();
  await expect(comments).toBeHidden();
  await page.keyboard.press("ControlOrMeta+s");
  expect(writes).toEqual([]);

  account = 1;
  await refresh();
  await expect(comments).toHaveValue("Unsaved synthetic private draft");

  account = 2;
  await refresh();
  await expect(page.getByText("Synthetic 2", { exact: true })).toBeVisible();
  await expect(comments).not.toHaveValue("Unsaved synthetic private draft");
  await page.keyboard.press("ControlOrMeta+s");
  expect(writes).toEqual([]);
});

test("the branded authentication page covers service failure, retry and signed-out reflow", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  let available = false;
  await page.route("**/api/auth/session", route =>
    route.fulfill({ status: available ? 401 : 503, json: { detail: "Synthetic session response" } }));
  await page.goto("/reports?storage=temporary");
  await expect(page.getByRole("heading", { name: "Sign-in service unavailable" })).toBeVisible();
  await expect(page.getByRole("img", { name: "PathoDesk" })).toBeVisible();
  await expect(page.getByText("Synthetic data only", { exact: true })).toBeVisible();
  const retry = page.getByRole("button", { name: "Retry connection" });
  await retry.focus();
  await expect(retry).toBeFocused();
  available = true;
  await retry.press("Enter");
  await expect(page.getByRole("heading", { name: "Welcome to PathoDesk" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Sign in", exact: true }))
    .toHaveAttribute("href", "/api/auth/login?return_to=%2Freports%3Fstorage%3Dtemporary");
  await page.addStyleTag({ content: "html { font-size: 200%; }" });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await expect(page.getByRole("navigation", { name: "Main navigation" })).toHaveCount(0);
});

test("a failed sign-in retains a clear retry action", async ({ page }) => {
  await page.route("**/api/auth/session", route => route.fulfill({ status: 401, json: {} }));
  await page.goto("/?authentication=failed");
  await expect(page.getByRole("alert")).toContainText("Sign-in could not be completed");
  await expect(page.getByRole("link", { name: "Sign in", exact: true })).toBeVisible();
});

test("typing renews inactivity without losing the same-user working copy", async ({ page }) => {
  let activity = 0;
  let status = 200;
  const account = () => ({
    id: "synthetic-user", name: "Synthetic User", roles: ["Pathologist"], csrf: "fixture",
    server_time: Date.now(), expires_at: Date.now() + 3_600_000,
    idle_expires_at: Date.now() + (activity ? 900_000 : 60_000),
    workspace_preferences: true,
  });
  await page.route("**/api/workspace/preferences", route => route.fulfill({ json: { sidebar_expanded: false } }));
  await page.route("**/api/auth/session", route =>
    route.fulfill({ status, json: status === 200 ? account() : { detail: "Session unavailable" } }));
  await page.route("**/api/auth/activity", route => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().headers()["x-pathodesk-csrf"]).toBe("fixture");
    activity++;
    return route.fulfill({ json: account() });
  });
  await page.goto("/?storage=temporary");
  await expect(page.getByText("The workspace will lock soon due to inactivity.")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main navigation" })).toHaveCount(0);
  expect(await page.evaluate(() => document.scrollingElement!.scrollHeight - document.scrollingElement!.clientHeight)).toBe(0);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  expect(activity).toBe(0);
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  const comments = page.getByLabel("Comments", { exact: true });
  await comments.fill("Synthetic unsaved content");
  await expect.poll(() => activity).toBeGreaterThan(0);
  await expect(page.getByRole("button", { name: "Stay signed in" })).toHaveCount(0);

  status = 503;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.getByRole("button", { name: "Retry connection" })).toBeVisible();
  await expect(comments).toBeHidden();
  status = 401;
  await page.getByRole("button", { name: "Retry connection" }).click();
  await expect(page.getByText("Sign in as the same user to resume your working copy.")).toBeVisible();
  status = 200;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(comments).toHaveValue("Synthetic unsaved content");
});

test("a same-user capability change keeps the draft and a failed save prevents sign-out", async ({ page }) => {
  const permissions = ["patient.read", "case.read", "report.read", "temporary.use", "template.use"];
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: "synthetic-user", name: "Synthetic User", roles: ["Pathologist"], csrf: "fixture", permissions,
  } }));
  let logout = false;
  await page.route("**/api/auth/logout", route => {
    logout = true;
    return route.fulfill({ json: { redirect: "/signed-out" } });
  });
  await page.route("**/api/reports/drafts/*", route => route.request().method() === "PUT" ?
    route.fulfill({ status: 409, json: { detail: "Synthetic save conflict." } }) : route.continue());
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  const comments = page.getByLabel("Comments", { exact: true });
  await comments.fill("Synthetic unsaved content");
  permissions.pop();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.getByRole("navigation", { name: "Main navigation" }).getByRole("button", { name: "Templates" })).toHaveCount(0);
  await expect(comments).toHaveValue("Synthetic unsaved content");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("button", { name: "Discard and sign out" })).toBeVisible();
  await page.getByRole("button", { name: "Save and sign out" }).click();
  await expect(page.getByText("Synthetic save conflict.")).toBeVisible();
  await expect(comments).toHaveValue("Synthetic unsaved content");
  expect(logout).toBe(false);
});

test("signing out in a second tab locks the first without exposing its working copy", async ({ page, context }) => {
  let signedIn = true;
  await context.route("**/api/auth/session", route => route.fulfill({ status: signedIn ? 200 : 401, json: {
    id: "synthetic-user", name: "Synthetic User", roles: ["Pathologist"], csrf: "fixture",
  } }));
  await context.route("**/api/auth/logout", route => {
    signedIn = false;
    return route.fulfill({ json: { redirect: "/signed-out" } });
  });
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  const comments = page.getByLabel("Comments", { exact: true });
  await comments.fill("Synthetic working copy in the first tab");
  const second = await context.newPage();
  await second.goto("/?storage=temporary");
  await second.getByRole("button", { name: "Sign out", exact: true }).click();
  await second.getByRole("dialog", { name: "Sign out" }).getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Workspace locked" })).toBeVisible();
  await expect(comments).toBeHidden();
  signedIn = true;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(comments).toHaveValue("Synthetic working copy in the first tab");
});
