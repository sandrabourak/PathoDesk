import { expect, test, type Page } from "@playwright/test";

async function openExample(page: Page) {
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  await expect(page.getByRole("heading", { name: "Report editor" })).toBeVisible();
}

function specimen(page: Page, id: string) {
  return page.getByRole("list", { name: "Case specimens" })
    .getByRole("button", { name: new RegExp(`Specimen ${id}(?: |$)`) });
}

async function ask(page: Page, id: string, action: "Reset specimen" | "Remove specimen") {
  await specimen(page, id).click();
  await page.getByRole("button", { name: `Actions for specimen ${id}`, exact: true }).click();
  await page.getByRole("group", { name: `Actions for specimen ${id}`, exact: true })
    .getByRole("button", { name: action }).click();
  return page.getByRole("dialog", { name: action });
}

async function addSpecimen(page: Page, identifier: string) {
  await page.getByRole("button", { name: "Add specimen", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Add specimen" });
  await dialog.getByLabel("New specimen identifier").fill(identifier);
  await dialog.getByRole("button", { name: "Add specimen", exact: true }).click();
}

async function insertGrossTemplate(page: Page, count: string) {
  await page.getByRole("button", { name: "Open templates for Gross description" }).click();
  const dialog = page.getByRole("dialog", { name: / template$/ });
  await dialog.getByLabel("Tissue identified at gross examination").selectOption({ label: "Tissue identified" });
  await dialog.getByLabel("Fragment count method").selectOption({ label: "Exact" });
  await dialog.getByLabel("Exact fragment count", { exact: true }).fill(count);
  await dialog.getByRole("button", { name: "Insert into report" }).click();
  await dialog.getByRole("button", { name: "Append" }).click();
}

test("specimen rows follow live names, predictive selection and keyboard actions", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await openExample(page);
  const a = specimen(page, "A");
  await expect(a.locator(".specimen-tab-name")).toHaveText("Gastric antrum biopsy");
  await expect(a.locator("strong")).toHaveText("A");
  await expect(a).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Show specimen details" }).click();
  const name = page.getByRole("combobox", { name: "Specimen name" });
  const longName = "Synthetic gastrointestinal specimen with an unusually long descriptive label";
  await name.fill(longName);
  await expect(a.locator(".specimen-tab-name")).toHaveText("Gastric antrum biopsy");
  await name.press("Enter");
  await page.getByRole("dialog", { name: "Change specimen identity", exact: true }).getByRole("button", { name: "Keep findings for review", exact: true }).click();
  await expect(a.locator(".specimen-tab-name")).toHaveText(longName);
  await expect(a).toHaveAccessibleName(longName + " Specimen A");
  await expect(page.getByLabel("Gross description", { exact: true })).toHaveValue("Two tan tissue fragments.");
  await name.fill("gastric antrum biopsy");
  await name.press("ArrowDown");
  await name.press("Enter");
  await page.getByRole("dialog", { name: "Change specimen identity", exact: true }).getByRole("button", { name: "Keep findings for review", exact: true }).click();
  await expect(a.locator(".specimen-tab-name")).toHaveText("Gastric antrum biopsy");

  await specimen(page, "B").click();
  const bActions = page.getByRole("button", { name: "Actions for specimen B" });
  await bActions.focus();
  await bActions.press("Enter");
  await expect(specimen(page, "B")).toHaveAttribute("aria-pressed", "true");
  await bActions.press("Tab");
  await expect(page.getByRole("button", { name: "Reset specimen" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(bActions).toBeFocused();
  await expect(bActions).toHaveAttribute("aria-expanded", "false");
  await bActions.click();
  await page.locator("#specimen-heading").click();
  await expect(bActions).toHaveAttribute("aria-expanded", "false");

  await addSpecimen(page, "C-2026-03");
  await expect(specimen(page, "C-2026-03")).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("#specimen-heading")).toContainText("Specimen name pending");
  await page.getByRole("button", { name: "Show sidebar" }).click();
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByLabel("Report reading size").selectOption("extra-large");
  await page.getByRole("button", { name: "Done" }).click();
  await expect(specimen(page, "C-2026-03")).toBeVisible();
  await page.getByRole("button", { name: "Show specimen details" }).click();
  const identifier = page.getByLabel("Specimen identifier");
  await identifier.fill("");
  await expect(page.locator("#specimen-heading")).toContainText("(unlabelled)");
  const unusual = "SYN-12345-".repeat(12);
  await identifier.fill(unusual);
  await expect(page.locator("#specimen-heading strong")).toHaveText(unusual);
  await expect(page.locator(".specimen-select[aria-pressed=true]")).toHaveAccessibleName("Specimen " + unusual);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});

test("reset clears only the targeted specimen and its forms", async ({ page }) => {
  await openExample(page);
  await insertGrossTemplate(page, "2");
  await page.getByRole("button", { name: "Open templates for Clinical information" }).click();
  const clinicalTemplate = page.getByRole("dialog", { name: / template$/ });
  await clinicalTemplate.getByRole("button", { name: "Add Clinical indication" }).click();
  await clinicalTemplate.getByLabel("Clinical indication", { exact: true }).fill("Synthetic case-level observation");
  await clinicalTemplate.getByRole("button", { name: "Insert into report" }).click();
  await clinicalTemplate.getByRole("button", { name: "Append" }).click();
  await specimen(page, "B").click();
  await insertGrossTemplate(page, "3");
  const gross = page.getByLabel("Gross description", { exact: true });
  const clinical = page.getByLabel("Clinical information", { exact: true });
  const comments = page.getByLabel("Comments", { exact: true });
  const bBefore = await gross.inputValue();
  const clinicalBefore = await clinical.inputValue();
  const commentsBefore = await comments.inputValue();
  const dialog = await ask(page, "A", "Reset specimen");
  await expect(dialog).toContainText("Specimen A · Gastric antrum biopsy");
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(dialog).toHaveCount(0);
  await specimen(page, "A").click();
  await expect(gross).toHaveValue(/Two tissue fragments/);
  await specimen(page, "B").click();
  await ask(page, "A", "Reset specimen");
  await dialog.getByRole("button", { name: "Reset specimen" }).click();
  await expect(specimen(page, "A")).toHaveAttribute("aria-pressed", "true");
  await specimen(page, "B").click();
  await expect(gross).toHaveValue(bBefore);
  await expect(clinical).toHaveValue(clinicalBefore);
  await expect(comments).toHaveValue(commentsBefore);

  const template = page.getByRole("dialog", { name: / template$/ });
  const templateButton = page.getByRole("button", { name: "Open templates for Gross description" });
  await templateButton.click();
  await expect(template.getByLabel("Exact fragment count", { exact: true })).toHaveValue("3");
  await page.keyboard.press("Escape");
  await specimen(page, "A").click();
  await expect(gross).toHaveValue("");
  await expect(page.getByLabel("Diagnosis", { exact: true })).toHaveValue(/Mild chronic gastritis/);
  await expect(page.getByRole("button", { name: "Acknowledge Diagnosis review" })).toBeVisible();
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await expect(page.getByLabel("Microscopic description", { exact: true })).toHaveValue("");
  await expect(page.getByLabel("Collection date")).toHaveValue("2026-01-15");
  await expect(page.getByRole("combobox", { name: "Specimen name" })).toHaveValue("Gastric antrum biopsy");
  await templateButton.click();
  await expect(template.getByRole("button", { name: "Insert into report" })).toBeVisible();
  await expect(template.getByLabel("Tissue identified at gross examination")).toHaveValue("");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Open templates for Clinical information" }).click();
  await expect(clinicalTemplate.getByLabel("Clinical indication", { exact: true })).toHaveValue("Synthetic case-level observation");
  await page.keyboard.press("Escape");
  await expect(clinical).toHaveValue(clinicalBefore);

  await ask(page, "A", "Reset specimen");
  await dialog.getByRole("button", { name: "Reset specimen" }).click();
  await expect(specimen(page, "A")).toHaveAttribute("aria-pressed", "true");
});

test("removal, final-specimen empty state and undo preserve complete draft state", async ({ page }) => {
  await openExample(page);
  await insertGrossTemplate(page, "2");
  await page.getByRole("button", { name: "Open templates for Clinical information" }).click();
  const shared = page.getByRole("dialog", { name: "Clinical information template" });
  await shared.getByRole("button", { name: "Add Clinical indication" }).click();
  await shared.getByLabel("Clinical indication", { exact: true }).fill("Synthetic shared observation");
  await shared.getByRole("button", { name: "Insert into report" }).click();
  await shared.getByRole("button", { name: "Append" }).click();
  await specimen(page, "B").click();
  const dialog = await ask(page, "A", "Remove specimen");
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeFocused();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(specimen(page, "A")).toBeVisible();
  await ask(page, "A", "Remove specimen");
  await dialog.getByRole("button", { name: "Remove specimen" }).click();
  await expect(specimen(page, "B")).toHaveAttribute("aria-pressed", "true");
  await expect(specimen(page, "A")).toHaveCount(0);
  await page.getByRole("button", { name: "Undo removal" }).click();
  await expect(specimen(page, "A")).toHaveAttribute("aria-pressed", "true");
  await specimen(page, "A").click();
  await expect(page.getByLabel("Gross description", { exact: true })).toHaveValue(/Two tissue fragments/);
  await page.getByRole("button", { name: "Open templates for Gross description" }).click();
  const template = page.getByRole("dialog", { name: / template$/ });
  await expect(template.getByLabel("Exact fragment count", { exact: true })).toHaveValue("2");
  await expect(template.getByRole("button", { name: "Update template" })).toBeEnabled();
  await page.keyboard.press("Escape");

  await ask(page, "A", "Remove specimen");
  await dialog.getByRole("button", { name: "Remove specimen" }).click();
  await expect(specimen(page, "B")).toHaveAttribute("aria-pressed", "true");
  await ask(page, "B", "Remove specimen");
  await dialog.getByRole("button", { name: "Remove specimen" }).click();
  const add = page.getByRole("button", { name: "Add specimen", exact: true });
  await expect(add).toBeFocused();
  await expect(page.getByText("No specimens in this draft.")).toBeVisible();
  await expect(page.getByLabel("Clinical information", { exact: true })).toHaveValue(/Intermittent upper abdominal discomfort/);
  await page.getByRole("button", { name: "Open templates for Clinical information" }).click();
  await expect(shared.getByLabel("Clinical indication", { exact: true })).toHaveValue("Synthetic shared observation");
  await expect(shared.getByText("Original template context: Specimen A", { exact: false })).toBeVisible();
  await shared.getByRole("button", { name: "Close dialog" }).click();
  await expect(page.getByLabel("Diagnosis", { exact: true })).toHaveValue(/Mild chronic gastritis/);
  await page.getByRole("button", { name: "Preview report" }).click();
  await expect(page.getByRole("dialog", { name: "Report preview" }).locator(".report-preview"))
    .toContainText("Intermittent upper abdominal discomfort");
  await page.keyboard.press("Escape");
  await addSpecimen(page, "C");
  await expect(specimen(page, "C")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("button", { name: "Undo removal" })).toHaveCount(0);
});

test("specimen identity changes are confirmed once and block incompatible saved forms", async ({ page }) => {
  await openExample(page);
  await insertGrossTemplate(page, "2");
  await page.getByRole("button", { name: "Show specimen details" }).click();
  const name = page.getByRole("combobox", { name: "Specimen name" });
  const gross = page.getByLabel("Gross description", { exact: true });
  const grossBefore = await gross.inputValue();
  const review = page.getByRole("button", { name: "Acknowledge review" });
  const a = specimen(page, "A");
  const originalId = await a.getAttribute("id");
  const b = specimen(page, "B");
  const otherName = await b.textContent();
  const confirmation = page.getByRole("dialog", { name: "Change specimen identity" });
  await page.getByLabel("Collection date").fill("2026-03-10");
  await page.getByRole("combobox", { name: "Fixative / preservation" }).fill("Synthetic medium");
  await page.getByLabel("Specimen identifier").fill("A-01");
  await expect(specimen(page, "A-01")).toHaveAttribute("id", originalId!);
  await name.fill(" gastric   ANTRUM biopsy ");
  await name.press("Tab");
  await expect(confirmation).toHaveCount(0);
  await expect(review).toHaveCount(0);

  const trigger = page.getByRole("button", { name: "Open templates for Gross description" });
  const template = page.getByRole("dialog", { name: "Gross description template" });
  await trigger.click();
  await expect(template.getByLabel("Exact fragment count", { exact: true })).toHaveValue("2");
  await expect(template.getByRole("button", { name: "Update template" })).toBeEnabled();
  await template.getByRole("button", { name: "Close dialog" }).click();

  await name.fill("");
  await name.pressSequentially("Colon biopsy");
  await expect(confirmation).toHaveCount(0);
  const option = page.getByRole("option", { name: "Colon biopsy", exact: true });
  await option.click();
  await page.getByRole("dialog", { name: "Change specimen identity", exact: true }).getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(name).toHaveValue(" gastric   ANTRUM biopsy ");
  await expect(review).toHaveCount(0);
  await trigger.click();
  await expect(template.getByRole("button", { name: "Update template" })).toBeEnabled();
  await template.getByRole("button", { name: "Close dialog" }).click();

  await name.fill("Colon biopsy");
  await option.click();
  await page.getByRole("dialog", { name: "Change specimen identity", exact: true }).getByRole("button", { name: "Keep findings for review", exact: true }).click();
  await expect(gross).toHaveValue(grossBefore);
  await expect(b).toHaveText(otherName!);
  await expect(review).toBeVisible();
  await trigger.click();
  await expect(template.getByText("This saved template was completed for a different specimen context.", { exact: false })).toBeVisible();
  await expect(template.getByRole("button", { name: "Update template" })).toBeDisabled();
  await template.getByText("View saved template response").click();
  await expect(template.getByLabel("Saved form values")).toHaveValue(/"fragment_count": "2"/);
  await template.getByRole("button", { name: "Close dialog" }).click();
  await review.click();
  await trigger.click();
  await expect(template.getByRole("button", { name: "Update template" })).toBeDisabled();
  await template.getByRole("button", { name: "Close dialog" }).click();
  await gross.fill("Synthetic manually reviewed text.");

  await name.fill("Second custom specimen name");
  await name.press("Enter");
  await page.getByRole("dialog", { name: "Change specimen identity", exact: true }).getByRole("button", { name: "Keep findings for review", exact: true }).click();
  await expect(review).toBeVisible();
  const removal = await ask(page, "A-01", "Remove specimen");
  await removal.getByRole("button", { name: "Remove specimen" }).click();
  await page.getByRole("button", { name: "Undo removal" }).click();
  await expect(specimen(page, "A-01")).toHaveAttribute("id", originalId!);
  await expect(gross).toHaveValue("Synthetic manually reviewed text.");
  await expect(review).toBeVisible();
  for (const section of ["Immunohistochemistry", "Special stains", "Molecular studies"]) {
    await page.getByRole("button", { name: `Add ${section.toLowerCase()}` }).click();
    await page.getByRole("textbox", { name: section, exact: true }).fill("Synthetic optional finding.");
  }
  const reset = await ask(page, "A-01", "Reset specimen");
  await reset.getByRole("button", { name: "Reset specimen" }).click();
  await expect(review).toHaveCount(0);
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await expect(gross).toHaveValue("");
  await expect(page.getByLabel("Collection date")).toHaveValue("2026-03-10");
  await expect(page.getByRole("combobox", { name: "Fixative / preservation" })).toHaveValue("Synthetic medium");
  await expect(name).toHaveValue("Second custom specimen name");
  for (const section of ["Immunohistochemistry", "Special stains", "Molecular studies"]) {
    await expect(page.getByRole("button", { name: `Add ${section.toLowerCase()}` })).toBeVisible();
  }
  await addSpecimen(page, "C");
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await name.fill("Duodenal biopsy");
  await page.getByRole("option", { name: "Duodenal biopsy", exact: true }).click();
  await expect(confirmation).toHaveCount(0);
  await expect(review).toHaveCount(0);
});

test("an intervening edit invalidates specimen removal undo", async ({ page }) => {
  await openExample(page);
  const dialog = await ask(page, "A", "Remove specimen");
  await dialog.getByRole("button", { name: "Remove specimen" }).click();
  const undo = page.getByRole("button", { name: "Undo removal" });
  await expect(undo).toBeVisible();
  await page.getByLabel("Comments", { exact: true }).fill("Synthetic intervening edit.");
  await expect(undo).toHaveCount(0);
  await expect(specimen(page, "A")).toHaveCount(0);
  await expect(specimen(page, "B")).toHaveAttribute("aria-pressed", "true");
});

test("details disclose by keyboard and validation returns to the affected specimen", async ({ page }) => {
  await openExample(page);
  const show = page.getByRole("button", { name: "Show specimen details" });
  const hide = page.getByRole("button", { name: "Hide specimen details" });
  const details = page.locator(".specimen-details");
  await expect(details).toBeHidden();
  await show.hover();
  await expect(page.getByRole("tooltip")).toHaveText("Show specimen details");
  await show.press("Enter");
  await expect(hide).toHaveAttribute("aria-expanded", "true");
  await expect(hide).toHaveAttribute("aria-controls", (await details.getAttribute("id"))!);
  await page.mouse.move(0, 0);
  await hide.hover();
  await expect(page.getByRole("tooltip")).toHaveText("Hide specimen details");
  await expect(hide.locator("svg")).toHaveCSS("transform", "matrix(-1, 0, 0, -1, 0, 0)");
  await hide.press("Space");
  await expect(details).toBeHidden();
  await page.route("**/api/reports/validate", route => route.fulfill({ status: 422, json: {
    detail: { code: "invalid_clinical_data", issues: [{ code: "future_collection", path: ["case", "specimens", 1, "collection_date"] }] },
  } }));
  await page.getByRole("button", { name: "Preview report" }).click();
  await expect(page.getByText(/collection date cannot be in the future/)).toBeVisible();
  await page.getByRole("button", { name: "Back to report" }).click();
  await expect(specimen(page, "B")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Collection date")).toBeFocused();
  await specimen(page, "A").click();
  await expect(details).toBeHidden();
});
