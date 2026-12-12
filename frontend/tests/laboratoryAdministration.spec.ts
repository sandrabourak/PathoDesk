import { expect, test } from "@playwright/test";

test("laboratory administration protects edits and handles a stale profile", async ({ page }) => {
  const saved = { id: "12000000-0000-4000-8000-000000000001", name: "Synthetic Laboratory", postal_code: "01234",
    modified_at: "2026-01-02T10:00:00Z" };
  let version = saved;
  let stale = true;
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: saved.id, name: "Synthetic administrator", roles: ["Administrator"], csrf: "fixture",
    permissions: ["account.directory", "laboratory.read", "laboratory.manage", "referral.read", "referral.manage"],
  } }));
  await page.route("**/api/administration/users?*", route => route.fulfill({ json: [] }));
  await page.route("**/api/administration/laboratory", route => {
    if (route.request().method() === "GET") return route.fulfill({ json: version });
    const data = route.request().postDataJSON();
    expect(data).toMatchObject({ name: "Labor München", postal_code: "01234", expected_modified_at: saved.modified_at });
    if (stale) return route.fulfill({ status: 409, json: { detail: { code: "stale_directory_metadata" } } });
    version = { ...saved, name: data.name };
    return route.fulfill({ json: version });
  });
  await page.route("**/api/administration/laboratory/preferences", route =>
    route.fulfill({ json: { language: "English", time_zone: "Europe/Berlin" } }));
  await page.goto("/administration");
  await page.getByRole("link", { name: "Laboratory profile" }).click();
  await expect(page.getByText("Synthetic Laboratory")).toBeVisible();
  await page.getByRole("button", { name: "Edit laboratory profile" }).click();
  await page.getByLabel("Official laboratory name").fill("Labor München");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("alert")).toContainText("changed while you were editing");
  await expect(page.getByLabel("Official laboratory name")).toHaveValue("Labor München");
  await page.getByRole("dialog", { name: "Edit laboratory profile" }).getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("dialog", { name: "Discard unsaved changes?" })).toBeVisible();
  await page.getByRole("dialog", { name: "Discard unsaved changes?" }).getByRole("button", { name: "Cancel" }).click();
  stale = false;
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Changes saved.")).toBeVisible();
  await expect(page.getByText("Labor München")).toBeVisible();
  await page.getByRole("link", { name: "Laboratory preferences" }).click();
  await expect(page.getByText("Europe/Berlin")).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Laboratory profile" })).toBeVisible();
});
