import { expect, test, type Page } from "@playwright/test";

async function openTemplate(page: Page, section: string) {
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  await page.getByRole("button", { name: `Open templates for ${section}` }).click();
  return page.getByRole("dialog", { name: `${section} template`, exact: true });
}

test("gross template stays bounded and a one-element template uses natural height", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 1000 });
  const dialog = await openTemplate(page, "Gross description");
  await expect(dialog.getByLabel("Tissue identified at gross examination")).toBeVisible();
  const gross = dialog.locator(".available-elements-list");
  expect(await gross.evaluate(el => el.clientHeight)).toBeLessThanOrEqual(280);
  await dialog.getByRole("button", { name: "Close dialog" }).click();
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await page.getByRole("combobox", { name: "Specimen name" }).fill("Colonic EMR");
  await page.getByRole("option", { name: "Colonic EMR", exact: true }).click();
  await page.getByRole("dialog", { name: "Change specimen identity" })
    .getByRole("button", { name: "Keep findings for review" }).click();
  await page.getByRole("button", { name: "Open templates for Microscopic description" }).click();
  const microscopy = page.getByRole("dialog", { name: "Microscopic description template" });
  await microscopy.getByLabel("Applicable template").selectOption("g085_malignant_polyp_addendum");
  const list = microscopy.locator(".available-elements-list");
  await expect(list.getByRole("button", { name: /Add invasive carcinoma status/i })).toBeVisible();
  const size = await list.evaluate(el => ({ height: el.clientHeight, content: el.scrollHeight }));
  expect(size.height).toBeGreaterThan(0);
  expect(size.height).toBeLessThan(280);
  expect(size.content).toBe(size.height);
});

for (const viewport of [{ width: 390, height: 1050 }, { width: 720, height: 450 }]) {
  test(`long gastric template scrolls independently at ${viewport.width} × ${viewport.height}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const dialog = await openTemplate(page, "Microscopic description");
    const selector = dialog.getByLabel("Applicable template");
    await selector.selectOption("g085_gastric_biopsy_microscopic");
    const list = dialog.locator(".available-elements-list");
    const add = list.getByRole("button", { name: "Add Pigment deposits status", exact: true });
    await expect(add).toBeAttached();
    const dimensions = await list.evaluate(el => ({
      height: el.clientHeight, content: el.scrollHeight, width: el.clientWidth, contentWidth: el.scrollWidth,
    }));
    expect(dimensions.height).toBeCloseTo(Math.min(viewport.height * .28, 280), 0);
    expect(dimensions.content).toBeGreaterThan(dimensions.height);
    expect(dimensions.contentWidth).toBe(dimensions.width);
    await expect(list.getByLabel("Applicable template")).toHaveCount(0);
    await expect(list.getByRole("heading", { name: "Available elements" })).toHaveCount(0);
    await expect(list.getByText("Educational draft", { exact: false })).toHaveCount(0);

    await add.scrollIntoViewIfNeeded();
    const before = await list.evaluate(el => el.scrollTop);
    expect(before).toBeGreaterThan(0);
    await add.click();
    const remove = list.getByRole("button", { name: "Remove Pigment deposits status", exact: true });
    await expect(remove).toBeVisible();
    expect(await list.evaluate(el => el.scrollTop)).toBe(before);
    await remove.click();
    expect(await list.evaluate(el => el.scrollTop)).toBe(before);

    const header = dialog.getByRole("heading", { name: "Microscopic description template" });
    const cancel = dialog.getByRole("button", { name: "Cancel", exact: true });
    const headerTop = (await header.boundingBox())!.y;
    const footerTop = (await cancel.boundingBox())!.y;
    await dialog.locator(".modal-scroll").evaluate(el => { el.scrollTop = el.scrollHeight; });
    await expect(dialog.getByRole("heading", { name: "Generated text" })).toBeInViewport();
    expect((await header.boundingBox())!.y).toBe(headerTop);
    expect((await cancel.boundingBox())!.y).toBe(footerTop);
  });
}

test("desktop keeps the original available panel scroll container", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const dialog = await openTemplate(page, "Microscopic description");
  await dialog.getByLabel("Applicable template").selectOption("g085_gastric_biopsy_microscopic");
  await expect(dialog.locator(".template-elements")).toHaveCSS("overflow-y", "auto");
  await expect(dialog.locator(".available-elements-list")).toHaveCSS("overflow-y", "visible");
});
