import { editorMetadataValue } from "./patientWorkflow";
import { expect, test } from "@playwright/test";

const templateId = "g085_general_mucosal_biopsy_gross";

test("the same diagnostic template can preserve separate contributions for two specimens", async ({ page }) => {
  // Adapt an existing definition in transit to exercise the Diagnosis UI without changing the catalog.
  await page.route(/\/api\/templates\?section=diagnosis/, async route => {
    const url = new URL(route.request().url());
    url.searchParams.set("section", "gross_description");
    const upstream = await route.fetch({ url: url.toString() });
    const definitions = await upstream.json();
    await route.fulfill({ json: definitions.filter((item: { id: string }) => item.id === templateId)
      .map((item: object) => ({ ...item, section: "diagnosis" })) });
  });
  await page.route(`**/api/templates/${templateId}`, async route => {
    const upstream = await route.fetch();
    await route.fulfill({ json: { ...await upstream.json(), section: "diagnosis" } });
  });
  await page.route(`**/api/templates/${templateId}/generate`, async route => {
    const payload = route.request().postDataJSON();
    expect(payload.section).toBe("diagnosis");
    const upstream = await route.fetch({ postData: { ...payload, section: "gross_description" } });
    await route.fulfill({ response: upstream });
  });

  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  const diagnosis = page.getByLabel("Diagnosis", { exact: true });
  await diagnosis.fill("");
  const trigger = page.getByRole("button", { name: "Open templates for Diagnosis" });
  const dialog = page.getByRole("dialog", { name: "Diagnosis template" });
  const section = dialog.getByLabel("Applicable template");
  const input = dialog.getByLabel("Tissue identified at gross examination");
  const edit = dialog.getByLabel("Editable generated text");
  const specimen = (label: string) => page.getByRole("list", { name: "Case specimens" })
    .getByRole("button", { name: new RegExp(`Specimen ${label}(?: |$)`) });

  for (const [label, text] of [["A", "Synthetic diagnosis for A 🧪."], ["B", "Synthetic diagnosis for B."]]) {
    await specimen(label).click();
    await trigger.click();
    await expect(section.locator("option:checked")).toContainText(`new for Specimen ${label}`);
    await input.selectOption({ label: "No tissue identified" });
    await expect(edit).toHaveValue("No tissue identified.");
    await edit.fill(text);
    await dialog.getByRole("button", { name: "Insert into report" }).click();
    if (label === "B") await dialog.getByRole("button", { name: "Append", exact: true }).click();
  }
  await expect(diagnosis).toHaveValue("Synthetic diagnosis for A 🧪.\n\nSynthetic diagnosis for B.");
  await specimen("A").click();
  await trigger.click();
  await expect(input.locator("option:checked")).toHaveText("No tissue identified");
  await expect(dialog.getByText(/^Original template context: Specimen A/)).toBeVisible();
  await expect(edit).toHaveValue("Synthetic diagnosis for A 🧪.");
  await edit.fill("Unconfirmed text.");
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(diagnosis).toHaveValue("Synthetic diagnosis for A 🧪.\n\nSynthetic diagnosis for B.");

  await trigger.click();
  await expect(edit).toHaveValue("Synthetic diagnosis for A 🧪.");
  await edit.fill("Updated synthetic diagnosis for A.");
  await dialog.getByRole("button", { name: "Update template" }).click();
  await expect(diagnosis).toHaveValue("Updated synthetic diagnosis for A.\n\nSynthetic diagnosis for B.");
  const saving = page.waitForRequest(request => request.method() === "PUT" && request.url().includes("/api/reports/drafts/"));
  await page.getByRole("button", { name: "Save for this session" }).click();
  expect((await saving).postDataJSON().draft.template_contributions.map((item: { owner: unknown; context: { specimen_identifier: string } }) =>
    [item.owner, item.context.specimen_identifier])).toEqual([[{ scope: "report" }, "B"], [{ scope: "report" }, "A"]]);
  await expect(page.getByText("Saved for this session.", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Actions for specimen A" }).click();
  await page.getByRole("button", { name: "Remove specimen", exact: true }).click();
  await page.getByRole("dialog", { name: "Remove specimen" }).getByRole("button", { name: "Remove specimen" }).click();
  await expect(diagnosis).toHaveValue("Updated synthetic diagnosis for A.\n\nSynthetic diagnosis for B.");
  await expect(page.getByRole("button", { name: "Acknowledge Diagnosis review" })).toBeVisible();
  await trigger.click();
  const historical = section.getByRole("option", { name: /saved for Specimen A/ });
  await section.selectOption(await historical.getAttribute("value") ?? "");
  await expect(dialog.getByText("The original specimen was removed.", { exact: false })).toBeVisible();
  await dialog.getByRole("button", { name: "Close dialog" }).click();
  await page.getByRole("button", { name: "Undo removal" }).click();
  await expect(page.getByRole("button", { name: "Acknowledge Diagnosis review" })).toHaveCount(0);
});

test("shared Diagnosis review survives save and remains separate from the report text", async ({ page }) => {
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  const diagnosis = page.getByLabel("Diagnosis", { exact: true });
  const review = page.getByRole("button", { name: "Acknowledge Diagnosis review" });
  const original = await diagnosis.inputValue();
  await page.getByRole("button", { name: "Show specimen details" }).click();
  const identifier = page.getByLabel("Specimen identifier");
  await identifier.fill(" A ");
  await expect(review).toHaveCount(0);
  await identifier.fill("A-1");
  await expect(review).toBeVisible();
  await page.getByRole("button", { name: "Save for this session" }).click();
  await expect(page.getByText("Saved for this session.", { exact: true })).toBeVisible();
  const patientIdentifier = await editorMetadataValue(page, "Patient identifier").innerText();
  await page.reload();
  await page.getByRole("button", { name: "Show sidebar" }).click();
  await page.getByRole("link", { name: "Patients", exact: true }).click();
  const search = page.getByLabel("Search patients");
  await search.fill(patientIdentifier);
  await search.press("Enter");
  await page.getByRole("listitem").filter({ hasText: patientIdentifier })
    .getByRole("button", { name: "Synthetic Patient One", exact: true }).click();
  await page.getByRole("button", { name: "Open report SYN-2026-001" }).click();
  await expect(review).toBeVisible();
  await page.getByRole("button", { name: "Preview report" }).click();
  const preview = page.getByRole("dialog", { name: "Report preview" });
  await expect(preview.locator(".report-preview")).toContainText("Mild chronic gastritis.");
  await expect(preview).not.toContainText("Review the shared diagnosis");
  await preview.getByRole("button", { name: "Back to report" }).click();
  await review.click();
  await expect(review).toHaveCount(0);
  await expect(diagnosis).toHaveValue(original);
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await identifier.fill("A-2");
  await expect(review).toBeVisible();
  await diagnosis.fill("");
  await expect(review).toHaveCount(0);
});
