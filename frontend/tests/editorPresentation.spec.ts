import { expect, test } from "@playwright/test";

test("editor metadata is read-only and the specimen accents follow selection", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  for (const name of ["Patient information", "Case information"]) {
    const metadata = page.getByRole("region", { name });
    await expect(metadata.locator("dl")).toBeVisible();
    await expect(metadata.locator("input, textarea, select")).toHaveCount(0);
  }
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
