import { expect, type Page } from "@playwright/test";

export async function registerPatient(page: Page, first: string, last: string, middle = "", sex = "", birth = "1980-05-12") {
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("button", { name: "Patients" }).click();
  await page.getByRole("button", { name: "Register new patient" }).click();
  const dialog = page.getByRole("dialog", { name: "Register patient" });
  await dialog.getByLabel("First name", { exact: true }).fill(first);
  await dialog.getByLabel("Middle names").fill(middle);
  await dialog.getByLabel("Last name", { exact: true }).fill(last);
  await dialog.getByLabel("Date of birth", { exact: true }).fill(birth);
  await dialog.getByLabel("Sex (administrative)").selectOption(sex);
  await dialog.getByRole("button", { name: "Register patient", exact: true }).click();
  await expect(page.getByRole("heading", { name: [first, middle, last].filter(Boolean).join(" "), exact: true })).toBeVisible();
}

export async function newReportForm(page: Page, accession: string, specimen = "A") {
  await page.getByRole("button", { name: "Create new report", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "New report" });
  await dialog.getByLabel("Case identifier or accession number").fill(accession);
  await dialog.getByLabel("Initial specimen identifier").fill(specimen);
  return dialog;
}
