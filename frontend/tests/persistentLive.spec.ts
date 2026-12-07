import { expect, test } from "@playwright/test";
import { registerPatient } from "./patientWorkflow";

test.skip(!process.env.PATHODESK_PLAYWRIGHT_DISPOSABLE_API, "Requires a migrated disposable PostgreSQL browser fixture");

test("register, save, reopen, preview, and discard using the restricted PostgreSQL login", async ({ page, browser }) => {
  const suffix = Date.now();
  await page.goto("/?storage=persistent");
  await expect(page.getByText("PostgreSQL storage.")).toBeVisible();
  await registerPatient(page, "Synthetic", `Browser ${suffix}`);
  await expect(page.getByText(/^LAB-\d{12}-\d$/)).toBeVisible();
  await page.getByRole("button", { name: "Create new report", exact: true }).click();
  const form = page.getByRole("dialog", { name: "New report" });
  await form.getByLabel("Date received").fill("2025-04-04");
  await form.getByLabel("Requesting service").fill("Synthetic service");
  await form.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Report editor" })).toBeVisible();
  const accession = await page.getByLabel("Accession number").inputValue();
  expect(accession).toBeTruthy();
  await page.getByRole("button", { name: "Add specimen", exact: true }).click();
  await page.getByRole("button", { name: "Add provisional specimen" }).click();
  await page.getByRole("combobox", { name: "Specimen name" }).fill("Gastric antrum biopsy");
  await page.getByRole("option", { name: "Gastric antrum biopsy", exact: true }).click();
  await page.getByLabel("Microscopic description", { exact: true }).fill("Synthetic fragment 🧪.");
  const gross = page.getByRole("button", { name: "Open templates for Gross description" });
  const template = page.getByRole("dialog", { name: "Gross description template" });
  const tissue = template.getByLabel("Tissue identified at gross examination");
  await gross.click();
  await tissue.selectOption({ label: "No tissue identified" });
  await template.getByRole("button", { name: "Insert into report" }).click();
  await page.getByRole("button", { name: "Register this specimen" }).click();
  const promote = page.getByRole("dialog", { name: "Register specimen" });
  await promote.getByRole("button", { name: "Register specimen", exact: true }).click();
  await expect(promote).toBeHidden();
  await expect(page.getByLabel("Specimen identifier")).not.toHaveValue("Provisional 1");
  await expect(page.getByLabel("Microscopic description", { exact: true })).toHaveValue("Synthetic fragment 🧪.");
  await page.getByLabel("Reporting pathologist").fill("Synthetic Pathologist");
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(page.getByText("Draft saved to PostgreSQL.")).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage).filter(key => key !== "pathodesk.report-reading-size"))).toEqual([]);
  const secondSession = await browser.newContext();
  try {
    const reader = await secondSession.newPage();
    await reader.goto(new URL("/?storage=persistent", page.url()).href);
    await expect(reader.getByText("PostgreSQL storage.")).toBeVisible();
    await reader.getByRole("button", { name: "Patients" }).click();
    await reader.getByRole("button", { name: `Synthetic Browser ${suffix}`, exact: true }).click();
    await reader.getByRole("button", { name: `Open report ${accession}` }).click();
    await expect(reader.getByText("Read-only. Editing access is unavailable.")).toBeVisible();
    await expect(reader.getByLabel("Microscopic description", { exact: true })).toHaveAttribute("readonly", "");
    await expect(reader.getByRole("button", { name: "Save draft", exact: true })).toBeDisabled();
  } finally {
    await secondSession.close();
  }
  await page.getByRole("button", { name: "Preview report" }).click();
  const preview = page.getByRole("dialog", { name: "Report preview" });
  await expect(preview.getByText("Synthetic fragment 🧪.")).toBeVisible();
  await expect(preview.getByText("Synthetic service")).toBeVisible();
  await preview.getByRole("button", { name: "Back to report" }).click();
  await page.getByRole("button", { name: "Open patient record" }).click();
  await page.getByRole("button", { name: `Open report ${accession}` }).click();
  await expect(page.getByLabel("Microscopic description", { exact: true })).toHaveValue("Synthetic fragment 🧪.");
  const unavailableArchive = "**/api/persistent/reports/*/draft/contributions/*/template";
  await page.route(unavailableArchive, route => route.fulfill({ status: 409, json: { detail: { code: "template_unavailable" } } }));
  await gross.click();
  await expect(template.getByText(/original template version.*unavailable/i)).toBeVisible();
  await expect(template.getByRole("button", { name: "Update template" })).toBeDisabled();
  await template.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(page.getByLabel("Gross description", { exact: true })).not.toHaveValue("");
  await page.unroute(unavailableArchive);
  const archived = page.waitForResponse(response => response.url().includes("/draft/contributions/") &&
    response.url().endsWith("/template/generate") && response.ok());
  await gross.click();
  await expect(tissue.locator("option:checked")).toHaveText("No tissue identified");
  await archived;
  await template.getByRole("button", { name: "Cancel", exact: true }).click();
  await page.getByRole("button", { name: "Discard working draft", exact: true }).click();
  await page.getByRole("dialog", { name: "Discard working draft" })
    .getByRole("button", { name: "Discard working draft" }).click();
  await page.getByRole("button", { name: `Open report ${accession}` }).click();
  await expect(page.getByLabel("Accession number")).toHaveValue(accession);
  await expect(page.getByLabel("Gross description", { exact: true })).toHaveValue("");
  await page.getByLabel("Comments", { exact: true }).fill("Synthetic restart verification 🧪.");
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(page.getByText("Draft saved to PostgreSQL.")).toBeVisible();
});
