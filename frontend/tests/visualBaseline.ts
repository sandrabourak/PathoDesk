import { expect, test } from "@playwright/test";
import { newReportForm, registerPatient } from "./patientWorkflow";
import { captureVisualBaseline as capture } from "./captureVisualBaseline";

test("synthetic workspace, report, templates, settings and preview", async ({ page }) => {
  await page.goto("/?storage=temporary");
  const example = page.getByRole("button", { name: "Open synthetic example" });
  await expect(example).toBeVisible();
  await capture(page, "workspace-empty");
  await example.click();
  await expect(page.getByRole("heading", { name: "Report editor" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Specimen B/ })).toBeVisible();
  await capture(page, "editor-multiple-specimens");
  await page.getByRole("button", { name: /Specimen B/ }).click();
  const gross = page.getByLabel("Gross description", { exact: true });
  await expect(gross).toHaveValue("Three pale tissue fragments.");
  await gross.scrollIntoViewIfNeeded();
  await capture(page, "editor-specimen-b");
  await page.getByRole("button", { name: /Specimen A/ }).click();
  const trigger = page.getByRole("button", { name: "Open templates for Gross description" });
  await trigger.focus();
  await trigger.press("Enter");
  const template = page.getByRole("dialog", { name: / template$/ });
  await expect(template).toBeVisible();
  await template.getByLabel("Tissue identified at gross examination").selectOption({ label: "Tissue identified" });
  await template.getByLabel("Fragment count method").selectOption({ label: "Exact" });
  await template.getByLabel("Exact fragment count", { exact: true }).fill("2");
  await expect(template.getByLabel("Editable generated text")).toHaveValue("Two tissue fragments.");
  await capture(page, "template-generated-preview");
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  await expect(page.getByLabel("Gross description", { exact: true })).toHaveValue("Two tan tissue fragments.");
  await page.getByRole("button", { name: "Preview report" }).click();
  const preview = page.getByRole("dialog", { name: "Report preview" });
  await expect(preview).toContainText("NON-FINAL");
  await expect(preview.getByRole("button", { name: "Print / Save PDF" })).toBeEnabled();
  await capture(page, "preview-non-final");
  await preview.getByRole("button", { name: "Close dialog" }).click();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const settings = page.getByRole("dialog", { name: "Settings" });
  await settings.getByLabel("Report reading size").selectOption("large");
  await capture(page, "settings-reading-size");
  await settings.getByRole("button", { name: "Done" }).click();
  await page.setViewportSize({ width: 768, height: 900 });
  await page.evaluate(() => window.scrollTo(0, 0));
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(768);
  await capture(page, "editor-tablet-large-text");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("button", { name: "Reports" }).click();
  const recent = page.getByRole("region", { name: "Recently opened reports" }).getByRole("button", { name: /Open report/ });
  await expect(recent).toBeVisible();
  await capture(page, "workspace-recent");
  await recent.click();
  await expect(page.getByRole("heading", { name: "Report editor" })).toBeVisible();
});

test("synthetic patient entry and case creation", async ({ page }) => {
  await page.goto("/?storage=temporary");
  await registerPatient(page, "Synthetic", "Baseline");
  await capture(page, "patient-record");
  const report = await newReportForm(page, "SYN-BASELINE");
  await expect(report).toBeVisible();
  await capture(page, "case-creation");
  await report.getByRole("button", { name: "Close dialog" }).click();
  await page.getByRole("button", { name: "Edit patient details" }).click();
  const demographics = page.getByRole("dialog", { name: "Edit patient details" });
  await expect(demographics.getByLabel("First name")).toHaveValue("Synthetic");
  await capture(page, "patient-correction");
  await demographics.getByRole("button", { name: "Close dialog" }).click();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("button", { name: "Patients" }).click();
  await page.setViewportSize({ width: 390, height: 800 });
  await page.getByLabel("Search patients", { exact: true }).fill("Nonexistent");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("No matching patients.")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await capture(page, "patient-search-empty-mobile");
});

test("restricted access and ordinary laboratory administration", async ({ page }) => {
  const account = "12000000-0000-4000-8000-000000000001";
  await page.route("**/api/auth/session", route => route.fulfill({ status: 401, json: {} }));
  await page.goto("/reports");
  await expect(page.getByRole("heading", { name: "Welcome to PathoDesk" })).toBeVisible();
  await capture(page, "authentication-entry");
  await page.unroute("**/api/auth/session");
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: account, name: "Synthetic external clinician", roles: ["External Clinician"], csrf: "fixture",
    permissions: ["issued.read"],
  } }));
  await page.route("**/api/persistent/issued-reports**", route => route.fulfill({ json: [] }));
  await page.goto("/patients");
  await expect(page.getByRole("heading", { name: "Issued reports" })).toBeVisible();
  await expect(page.getByRole("button", { name: "New report" })).toHaveCount(0);
  await capture(page, "external-issued-empty");
  await page.unroute("**/api/auth/session");
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: account, name: "Synthetic administrator", roles: ["Administrator"], csrf: "fixture",
    permissions: ["account.directory", "laboratory.read", "laboratory.manage", "referral.read"],
  } }));
  await page.route("**/api/administration/users?*", route => route.fulfill({ json: [] }));
  await page.route("**/api/administration/laboratory", route => route.fulfill({ json: {
    id: account, name: "Synthetic Laboratory", postal_code: "01234", modified_at: "2026-01-02T10:00:00Z",
  } }));
  await page.goto("/administration");
  await page.getByRole("link", { name: "Laboratory profile" }).click();
  await expect(page.getByText("Synthetic Laboratory")).toBeVisible();
  await capture(page, "administration-laboratory");
});
