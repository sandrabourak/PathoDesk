import { expect, test } from "@playwright/test";

test("authorized remote directory handles mixed case and pending responses", async ({ page }) => {
  await page.route("**/api/health/ready", route => route.fulfill({ json: { database: "ready", persistent_api_storage: "postgresql" } }));
  await page.route("**/api/persistent/case-registry/search", route => route.fulfill({ json: { rows: [], cursor: null } }));
  let release!: () => void;
  const blocked = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/persistent/case-registry/options", async route => {
    const { search } = route.request().postDataJSON();
    if (search === "obsolete") await blocked;
    const name = "Test Pathologist";
    await route.fulfill({ json: name.toLowerCase().includes(search.trim().toLowerCase()) ? [{ id: "1", name }] : [] });
  });
  await page.goto("/cases");
  await page.getByRole("button", { name: "Filters" }).click();
  const field = page.getByRole("combobox", { name: "Assigned pathologist" });
  const older = page.waitForRequest(r => r.url().endsWith("/options") && r.postDataJSON().search === "obsolete");
  await field.fill("obsolete");
  await older;
  for (const term of ["test", "TeSt", " TEST "]) {
    const response = page.waitForResponse(r => r.url().endsWith("/options") && r.request().postDataJSON().search.trim() === term.trim());
    await field.fill(term);
    await expect(page.getByText("No matching options.")).toHaveCount(0);
    await expect(page.getByText("Loading choices...")).toBeVisible();
    await response;
    release();
    await expect(page.getByRole("option", { name: "Test Pathologist" })).toBeVisible();
  }
  await field.fill("unmatched");
  await expect(page.getByText("No matching options.")).toBeVisible();
  await field.press("Tab");
  await expect(page.getByRole("button", { name: "Clear Assigned pathologist" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(field).toHaveValue("");
  await expect(field).toHaveAttribute("aria-expanded", "false");
});

test("returning to search does not replay submitted text or open directory suggestions", async ({ page }) => {
  await page.route("**/api/health/ready", route => route.fulfill({ json: { database: "ready", persistent_api_storage: "postgresql" } }));
  await page.route("**/api/persistent/case-registry/search", route => route.fulfill({ json: { rows: [], cursor: null } }));
  await page.goto("/cases");
  const search = page.getByPlaceholder("Search cases...");
  await search.fill("Synthetic example");
  await search.press("Enter");
  await expect(page.locator(".registry-count")).toHaveText("0 matching cases");
  await page.reload();
  await search.click();
  await search.press("ArrowDown");
  await search.press("Enter");
  await expect(search).toHaveValue("");
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await search.fill("Synthetic example");
  await expect(page.getByRole("button", { name: "Clear search" })).toHaveCount(1);
  await search.press("Tab");
  await page.keyboard.press("Enter");
  await expect(search).toBeFocused();
  await expect(search).toHaveValue("");
});
