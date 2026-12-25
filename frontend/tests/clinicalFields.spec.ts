import { editorMetadataValue, editCaseDetails, newReportForm, registerPatient } from "./patientWorkflow";
import { expect, test } from "@playwright/test";

test("case and specimen fields stay independent and only populated findings print", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await page.goto("/?storage=temporary");
  await registerPatient(page, "Synthetic", "Clinical fields");
  const creation = await newReportForm(page, "SYN-FIELDS-C");
  await creation.getByRole("button", { name: "Create", exact: true }).click();
  const physician = editorMetadataValue(page, "Requesting physician");
  const received = editorMetadataValue(page, "Date received");
  const preservation = page.getByRole("combobox", { name: "Fixative / preservation" });
  const name = page.getByRole("combobox", { name: "Specimen name" });
  const previewButton = page.getByRole("button", { name: "Preview report" });
  const preview = page.getByRole("dialog", { name: "Report preview" });
  const report = preview.locator(".report-preview");
  const closePreview = () => preview.getByRole("button", { name: "Back to report" }).click();
  const switchSpecimen = (id: string) => page.getByRole("list", { name: "Case specimens" })
    .getByRole("button", { name: new RegExp(`Specimen ${id}\\b`) }).click();
  const activate = (section: string) => page.getByRole("button", { name: `Add ${section.toLowerCase()}` }).click();
  const remove = (section: string) => page.getByRole("button", { name: `Remove ${section.toLowerCase()} section` });
  const field = (section: string) => page.getByRole("textbox", { name: section, exact: true });

  await page.getByRole("button", { name: "Patient & case" }).click();
  await expect(physician).toHaveText("—");
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await expect(received).toHaveText("—");
  await expect(preservation).toHaveValue("");
  await name.fill("Synthetic specimen A");
  await page.getByLabel("Reporting pathologist").fill("Dr. Example");
  await previewButton.click();
  await expect(report).toBeVisible();
  for (const text of ["Requesting physician", "Date received", "Fixative / preservation",
    "Immunohistochemistry", "Special stains", "Molecular studies"]) {
    await expect(report.getByText(text, { exact: true })).toHaveCount(0);
  }
  await closePreview();

  await editCaseDetails(page, { "Requesting physician": "Dr. Synthetic Referrer", "Date received": "2026-01-19" });
  await page.getByLabel("Collection date").fill("2026-01-16");
  await preservation.fill("formalin");
  await page.getByRole("option", { name: "10% neutral buffered formalin", exact: true }).click();
  await activate("Special stains");
  await field("Special stains").fill("Synthetic stain result A.");
  await expect(field("Molecular studies")).toHaveCount(0);
  await activate("Immunohistochemistry");
  await activate("Molecular studies");
  await expect(field("Immunohistochemistry")).toBeVisible();
  await expect(field("Molecular studies")).toBeVisible();
  await remove("Molecular studies").click();
  await expect(field("Molecular studies")).toHaveCount(0);

  await page.getByRole("button", { name: "Add specimen", exact: true }).click();
  const add = page.getByRole("dialog", { name: "Add specimen" });
  await add.getByLabel("New specimen identifier").fill("B");
  await add.getByRole("button", { name: "Add specimen", exact: true }).click();
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await name.fill("Synthetic specimen B");
  await preservation.fill("Synthetic custom medium");
  await activate("Molecular studies");
  await field("Molecular studies").fill("Synthetic molecular result B.");
  await expect(field("Special stains")).toHaveCount(0);
  await switchSpecimen("A");
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await expect(preservation).toHaveValue("10% neutral buffered formalin");
  await expect(field("Immunohistochemistry")).toHaveValue("");
  await expect(field("Special stains")).toHaveValue("Synthetic stain result A.");
  await remove("Special stains").click();
  await page.getByRole("dialog", { name: "Remove special stains", exact: true }).getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(field("Special stains")).toHaveValue("Synthetic stain result A.");

  await switchSpecimen("B");
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await expect(preservation).toHaveValue("Synthetic custom medium");
  await expect(received).toHaveText("19.01.2026");
  await previewButton.click();
  await expect(report).toContainText("Dr. Synthetic Referrer");
  await expect(report).toContainText("19/01/2026");
  const specimens = report.locator(".document-specimen");
  await expect(specimens.first()).toContainText("Collection date: 16/01/2026");
  await expect(specimens.first()).toContainText("Fixative / preservation: 10% neutral buffered formalin");
  await expect(specimens.first()).toContainText("Synthetic stain result A.");
  await expect(specimens.first()).not.toContainText("Molecular studies");
  await expect(specimens.last()).toContainText("Fixative / preservation: Synthetic custom medium");
  await expect(specimens.last()).toContainText("Synthetic molecular result B.");
  await expect(specimens.last()).not.toContainText("Special stains");
  await expect(report.getByRole("heading", { name: "Immunohistochemistry" })).toHaveCount(0);
  await closePreview();
  await remove("Molecular studies").click();
  await page.getByRole("dialog", { name: "Remove molecular studies", exact: true }).getByRole("button", { name: "Remove section", exact: true }).click();
  await expect(field("Molecular studies")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
