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

  account = 0;
  await refresh();
  await expect(page.getByRole("heading", { name: "Workspace locked" })).toBeVisible();
  await expect(comments).toBeHidden();

  account = 1;
  await refresh();
  await expect(comments).toHaveValue("Unsaved synthetic private draft");

  account = 2;
  await refresh();
  await expect(page.getByText("Synthetic 2", { exact: true })).toBeVisible();
  await expect(comments).not.toHaveValue("Unsaved synthetic private draft");
});
