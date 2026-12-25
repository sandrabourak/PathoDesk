import { editorMetadataValue } from "./patientWorkflow";
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { restoreDraft, serializeDraft, type SerializedReportDraft } from "../src/draftSerialization";
import { changeDraftSpecimen, exampleDraft, primaryPatientIdentifier, reportSnapshot, updatePrimaryPatientIdentifier, updateSection } from "../src/report";

const fixture: SerializedReportDraft = JSON.parse(
  readFileSync(new URL("../../tests/fixtures/report_draft.json", import.meta.url), "utf8"),
);

async function mountDraft(page: Page, saved: SerializedReportDraft) {
  // Mount the normal editor with the validated draft, without adding a Load workflow.
  await page.route(url => url.pathname === "/src/main.tsx", async route => {
    const module = await route.fetch();
    const code = await module.text();
    const mounted = code.replace(/(\(App,\s*)\{\}/, "$1{initialDraft: restoredDraft}");
    expect(mounted).not.toBe(code);
    await route.fulfill({ response: module,
      body: `import { restoreDraft } from "/src/draftSerialization.ts";\nconst restoredDraft = restoreDraft(${JSON.stringify(saved)});\n${mounted}`,
    });
  });
  await page.goto("/?storage=temporary");
}

test("working draft round-trips through the backend and restores confirmed templates", async ({ request, page }) => {
  const serialized = serializeDraft(restoreDraft(fixture));
  expect(serialized).toEqual(fixture);
  const firstContribution = serialized.template_contributions[0];
  for (const invalid of [{ ...firstContribution, id: "" }, { ...firstContribution, id: "invalid" },
    { ...firstContribution, template_version: "" }]) {
    expect(() => restoreDraft({ ...serialized, template_contributions: [invalid] })).toThrow();
  }
  expect(() => restoreDraft({ ...serialized, template_contributions: [firstContribution, firstContribution] })).toThrow();
  const response = await request.post("/api/reports/drafts/validate", { data: serialized });
  expect(response.status()).toBe(200);
  const saved = await response.json() as SerializedReportDraft;
  expect(saved).toEqual(serialized);
  const withoutB = changeDraftSpecimen(restoreDraft(saved), saved.case.specimens[1].id, "remove");
  const historical = saved.template_contributions.find(item => item.owner.scope === "report")!;
  expect(serializeDraft(withoutB).template_contributions).toContainEqual(historical);
  expect(serializeDraft(withoutB).template_contributions.some(item =>
    item.owner.scope === "specimen" && item.owner.specimen_id === saved.case.specimens[1].id)).toBe(false);
  expect((await request.post("/api/reports/drafts/validate", { data: serializeDraft(withoutB) })).status()).toBe(200);
  const restored = restoreDraft(saved);
  expect(restored).toEqual(restoreDraft(fixture));
  const first = restored.specimens[0];
  const contribution = restored.templateContributions[0];
  expect(contribution.location.kind).toBe("intact");
  if (contribution.location.kind !== "intact") throw new Error("Missing intact range");
  expect(first.sections.gross_description.slice(contribution.location.start, contribution.location.end))
    .toBe(contribution.insertedText);
  const edited = updateSection(restored, first.id, "gross_description", "🧬 " + first.sections.gross_description);
  expect(edited.templateContributions[0].location).toEqual({
    kind: "intact", start: contribution.location.start + 3, end: contribution.location.end + 3,
  });
  const editedResponse = await request.post("/api/reports/drafts/validate", { data: serializeDraft(edited) });
  expect(editedResponse.status()).toBe(200);
  expect(restoreDraft(await editedResponse.json())).toEqual(edited);
  expect(restored.specimens.map(item => item.id)).toEqual(fixture.case.specimens.map(item => item.id));
  expect(restored.identifiers).toEqual(fixture.patient.identifiers);
  expect(primaryPatientIdentifier(restored)?.value).toBe("000012");
  expect(primaryPatientIdentifier({ ...restored, identifiers: restored.identifiers.slice(0, 1) })?.value).toBe("000034");
  const snapshot = reportSnapshot(restored);
  expect(snapshot.id).toBe(fixture.id);
  expect(snapshot.patient.id).toBe(fixture.patient.id);
  expect(snapshot.case_id).toBe(fixture.case.id);
  expect(snapshot.patient.cases[0].specimens.map(item => item.id)).toEqual(restored.specimens.map(item => item.id));
  expect(snapshot.specimen_findings[1].gross_description).toBeNull();
  expect(snapshot).not.toHaveProperty("template_contributions");
  expect(snapshot.patient.cases[0].specimens[0]).not.toHaveProperty("expanded_findings");
  expect(snapshot.patient.cases[0].specimens[0]).not.toHaveProperty("findingsReviewRequired");
  expect(snapshot.patient.cases[0].specimens[0]).not.toHaveProperty("findings_review_required");
  const validate = await request.post("/api/reports/validate", { data: snapshot });
  expect(validate.status()).toBe(200);
  const clinical = await request.post("/api/reports/preview", { data: snapshot });
  expect(clinical.status()).toBe(200);
  const { text } = await clinical.json();
  expect(text).toContain("Patient identifier: 000034 (urn:synthetic:referrer)");
  expect(text).toContain("Patient identifier: 000012 (https://pathodesk.example/mrn)");
  expect(text).not.toContain(fixture.id);
  expect(exampleDraft(snapshot).identifiers).toEqual(restored.identifiers);

  await mountDraft(page, saved);
  await expect(page.getByText("Review retained findings for Specimen A.")).toBeVisible();
  await expect(page.getByRole("button", { name: /Specimen A$/ })).toHaveAttribute("aria-pressed", "true");
  await expect(editorMetadataValue(page, "Patient identifier")).toHaveText("000012");
  await expect(page.getByRole("region", { name: "Patient information" }).locator("input")).toHaveCount(0);
  const expected = updatePrimaryPatientIdentifier(restored, "000078");
  expect(expected.identifiers).toEqual([fixture.patient.identifiers[0], { ...fixture.patient.identifiers[1], value: "000078" }]);
  const generation = page.waitForRequest(item => item.url().endsWith("/generate"));
  await page.getByRole("button", { name: "Open templates for Gross description" }).click();
  const template = page.getByRole("dialog", { name: "Gross description template" });
  await expect(template.getByLabel("Exact fragment count", { exact: true })).toHaveValue("2");
  await expect(template.getByLabel("Editable generated text")).toHaveValue(contribution.insertedText);
  expect((await generation).postDataJSON().template_version).toBe(contribution.templateVersion);
  await template.getByRole("button", { name: "Close dialog" }).click();
  await page.getByRole("button", { name: /Specimen B-02$/ }).click();
  await expect(page.getByRole("textbox", { name: "Molecular studies", exact: true })).toHaveValue("");
  const payload = page.waitForRequest(item => item.url().endsWith("/api/reports/validate"));
  await page.getByRole("button", { name: "Preview report" }).click();
  expect((await payload).postDataJSON().patient.identifiers).toEqual(restored.identifiers);
  await expect(page.getByRole("dialog", { name: "Report preview" }).locator(".report-preview")).toContainText("000012");
});

test("incomplete zero-specimen draft restores independently of clinical validation", async ({ request, page }) => {
  const input = {
    id: fixture.id, patient: { id: fixture.patient.id, identifiers: [] },
    case: { id: fixture.case.id, specimens: [] }, sections: { comments: " \t\n" },
  };
  const response = await request.post("/api/reports/drafts/validate", { data: input });
  expect(response.status()).toBe(200);
  const saved = await response.json() as SerializedReportDraft;
  const restored = restoreDraft(saved);
  expect(serializeDraft(restored)).toEqual(saved);
  expect(restored.reportId).toBe(input.id);
  expect(restored.sections.comments).toBe(" \t\n");
  expect((await request.post("/api/reports/validate", { data: reportSnapshot(restored) })).status()).toBe(422);
  await mountDraft(page, saved);
  await expect(page.getByText("No specimens in this draft.")).toBeVisible();
  await expect(page.getByLabel("Comments", { exact: true })).toHaveValue(" \t\n");
});

for (const missing of [false, true]) {
  test(`a saved form stays read-only when its template is ${missing ? "missing" : "a different version"}`, async ({ page }) => {
    const original = fixture.template_contributions[0];
    let generationRequests = 0;
    page.on("request", item => { if (item.url().endsWith("/generate")) generationRequests++; });
    await page.route(`**/api/templates/${original.template_id}`, async route => {
      if (missing) {
        await route.fulfill({ status: 404, json: { detail: "Template was not found." } });
      } else {
        const definition = await route.fetch();
        await route.fulfill({ response: definition, json: { ...await definition.json(), version: "synthetic-incompatible" } });
      }
    });
    await mountDraft(page, fixture);
    await page.getByRole("button", { name: "Open templates for Gross description" }).click();
    const dialog = page.getByRole("dialog", { name: "Gross description template" });
    await expect(dialog.getByRole("alert")).toContainText(missing ? "is unavailable" : "differs from the installed version");
    await expect(dialog.getByLabel("Exact fragment count", { exact: true })).toHaveCount(0);
    await expect(dialog.getByRole("button", { name: "Update template" })).toBeDisabled();
    await dialog.getByRole("button", { name: "Close dialog" }).click();
    const gross = page.getByLabel("Gross description", { exact: true });
    await expect(gross).toHaveValue(fixture.case.specimens[0].sections.gross_description);
    await gross.fill("Synthetic manual edit remains possible.");
    await expect(gross).toHaveValue("Synthetic manual edit remains possible.");
    expect(generationRequests).toBe(0);
  });
}

test("incompatible intact forms survive validation with unresolved review and removed provenance", async ({ request, page }) => {
  const saved = structuredClone(fixture);
  const affected = saved.case.specimens[0];
  affected.specimen_name = "Synthetic changed specimen identity";
  affected.template_specimen_name = null;
  affected.specimen_type = null;
  affected.anatomical_source = null;
  const retained = serializeDraft(changeDraftSpecimen(restoreDraft(saved), saved.case.specimens[1].id, "remove"));
  const response = await request.post("/api/reports/drafts/validate", { data: retained });
  expect(response.status()).toBe(200);
  const validated = await response.json() as SerializedReportDraft;
  expect(serializeDraft(restoreDraft(validated))).toEqual(retained);
  expect(validated.template_contributions[0]).toEqual(fixture.template_contributions[0]);
  expect(validated.case.specimens[0].findings_review_required).toBe(true);

  const original = validated.template_contributions[0];
  await page.route(`**/api/templates/${original.template_id}`, route => route.fulfill({
    status: 404, json: { detail: "Template was not found." },
  }));
  const generation: string[] = [];
  page.on("request", item => { if (item.url().endsWith("/generate")) generation.push(item.url()); });
  await mountDraft(page, validated);
  await page.getByRole("button", { name: "Open templates for Gross description" }).click();
  const dialog = page.getByRole("dialog", { name: "Gross description template" });
  await expect(dialog.getByText("The original template version", { exact: false })).toBeVisible();
  await expect(dialog.getByText("This saved template was completed for a different specimen context.", { exact: false })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Regenerate text" })).toBeDisabled();
  await expect(dialog.getByRole("button", { name: "Update template" })).toBeDisabled();
  expect(generation).toEqual([]);
});

test("removing immunohistochemistry clears its saved form even when its text was already deleted", async ({ page }) => {
  const saved = structuredClone(fixture);
  const original = saved.template_contributions[0];
  saved.template_contributions.push({
    ...original, id: "00000000-0000-0000-0000-0000000000cd",
    template_id: "synthetic_ihc", section: "immunohistochemistry", location: { kind: "deleted" },
  });
  const a = saved.case.specimens[0];
  a.expanded_findings = ["immunohistochemistry", "special_stains"];
  a.sections.immunohistochemistry = "";
  await mountDraft(page, saved);
  const remove = page.getByRole("button", { name: "Remove immunohistochemistry section" });
  const open = page.getByRole("button", { name: "Open templates for Immunohistochemistry" });
  const template = page.getByRole("dialog", { name: "Immunohistochemistry template" });
  await remove.click();
  await page.getByRole("dialog", { name: "Remove immunohistochemistry", exact: true }).getByRole("button", { name: "Cancel", exact: true }).click();
  await open.click();
  await expect(template.getByRole("combobox", { name: "Applicable template" })).toContainText("synthetic_ihc");
  await template.getByRole("button", { name: "Close dialog" }).click();
  await remove.click();
  await page.getByRole("dialog", { name: "Remove immunohistochemistry", exact: true }).getByRole("button", { name: "Remove section", exact: true }).click();
  await page.getByRole("button", { name: "Add immunohistochemistry" }).click();
  await expect(page.getByRole("textbox", { name: "Immunohistochemistry", exact: true })).toHaveValue("");
  await open.click();
  await expect(template.getByText("No templates match this specimen and report section.", { exact: false })).toBeVisible();
  await template.getByRole("button", { name: "Close dialog" }).click();
  await expect(page.getByRole("textbox", { name: "Special stains", exact: true })).toHaveValue(a.sections.special_stains);
  await expect(page.getByRole("textbox", { name: "Gross description", exact: true })).toHaveValue(a.sections.gross_description);
});

test("A4 and plain text use the same validated clinical data while the working draft remains intact", async ({ request, page }) => {
  const saved = structuredClone(fixture);
  saved.case.accession_number = "  SYN-WP5-CASE  ";
  saved.case.specimens[0].specimen_name = "  gastric   ANTRUM biopsy  ";
  saved.case.specimens[0].identifier = "  A  ";
  saved.reporting_pathologist = "  Dr. Synthetic  ";
  saved.signature = "Synthetic archived signature";
  saved.finalized_at = "2026-01-19T13:14:00Z";
  await mountDraft(page, saved);
  const originalGross = saved.case.specimens[0].sections.gross_description;
  const gross = page.getByLabel("Gross description", { exact: true });
  await expect(gross).toHaveValue(originalGross);
  await page.getByLabel("Diagnosis", { exact: true }).fill("Revised synthetic diagnosis.");
  const validation = page.waitForResponse(item => item.url().endsWith("/api/reports/validate"));
  await page.getByRole("button", { name: "Preview report" }).click();
  const response = await validation;
  expect(response.status()).toBe(200);
  const { report } = await response.json();
  const output = await request.post("/api/reports/preview", { data: report });
  const { text } = await output.json();
  const preview = page.getByRole("dialog", { name: "Report preview" }).locator(".report-preview");
  const print = page.locator(".report-print");
  expect(await preview.locator("dl > div").filter({ hasText: "Accession number" }).locator("dd").textContent())
    .toBe(report.patient.cases[0].accession_number);
  await expect(preview).toContainText("NON-FINAL");
  await expect(preview).toContainText("de l’Étoile 山田, Élodie Anne-Marie");
  expect(text).toContain("Élodie Anne-Marie de l’Étoile 山田");
  const a4 = await preview.textContent() ?? "";
  const printText = await print.locator(".report-preview").textContent() ?? "";
  for (const value of [
    "SYN-WP5-CASE", "Gastroenterology", "Dr. Synthetic Referrer", "gastric   ANTRUM biopsy",
    "10% neutral buffered formalin", "Fresh / unfixed", "Dr. Synthetic", "Synthetic consultant",
    "Revised synthetic diagnosis.", ...Object.values(saved.case.specimens[0].sections),
    "Synthetic microscopy C.",
  ]) {
    expect(text).toContain(value);
    expect(a4).toContain(value);
    expect(printText).toContain(value);
  }
  for (const value of ["Revised synthetic diagnosis.", saved.sections.clinical_information, saved.sections.comments]) {
    expect(a4.split(value)).toHaveLength(2);
    expect(text.split(value)).toHaveLength(2);
  }
  const specimenHeadings = preview.locator(".document-specimen h2");
  await expect(specimenHeadings).toHaveText([
    "Specimen A — gastric ANTRUM biopsy", "Specimen B-02 — Synthetic custom specimen", "Specimen C — Synthetic tissue specimen",
  ]);
  await expect(preview.locator(".document-specimen").nth(1).getByRole("heading", { name: "Gross description" })).toHaveCount(0);
  await expect(preview).not.toContainText("Recorded signature (unverified)");
  expect(a4).not.toContain("Synthetic archived signature");
  expect(printText).not.toContain("Synthetic archived signature");
  await expect(preview).not.toContainText("Review retained findings");
  expect(report.patient.identifiers).toEqual(saved.patient.identifiers);
  expect(report.specimen_findings[1].gross_description).toBeNull();
  expect(report.signature).toBe(saved.signature);
  expect(text).toContain("Status: NON-FINAL");
  expect(text).toContain("000034");
  expect(a4).toContain("000012");
  expect(a4).not.toContain("000034");
  for (const uuid of [saved.id, saved.case.specimens[0].id, saved.template_contributions[0].id]) {
    expect(a4).not.toContain(uuid);
    expect(printText).not.toContain(uuid);
    expect(text).not.toContain(uuid);
  }
  await page.getByRole("button", { name: "Back to report" }).click();
  await expect(gross).toHaveValue(originalGross);
  await expect(page.getByText("Review retained findings for Specimen   A  .")).toBeVisible();
  await page.getByRole("button", { name: "Open templates for Gross description" }).click();
  await expect(page.getByRole("button", { name: "Update template" })).toBeEnabled();
});

test("many specimen tabs track the selected UUID across writing widths", async ({ page }) => {
  const saved = structuredClone(fixture);
  const last = saved.case.specimens.at(-1)!;
  const longName = "Synthetic tissue ".repeat(9).trim();
  for (let i = 0; i < 17; i++) {
    saved.case.specimens.push({ ...last, id: crypto.randomUUID(), identifier: "T-" + i,
      specimen_name: i === 16 ? longName : "Sample " + i });
  }
  await mountDraft(page, saved);
  const strip = page.locator(".specimen-list");
  const tabs = strip.getByRole("button");
  const heading = page.locator("#specimen-heading");
  await tabs.first().press("End");
  await expect(tabs.last()).toBeFocused();
  await expect(heading).toContainText(longName);
  await expect(heading.locator("strong")).toHaveText("T-16");
  const add = page.locator("#add-specimen");
  for (const [i, width] of [1920, 1440, 1024, 768, 400].entries()) {
    await page.setViewportSize({ width, height: 900 });
    await page.evaluate(i => {
      document.documentElement.dataset.appearance = ["hematoxylin-light", "eosin-light", "hematoxylin-dark", "eosin-dark"][i % 4];
      document.documentElement.dataset.reportReadingSize = ["compact", "comfortable", "large", "extra-large"][i % 4];
    }, i);
    if (width === 1440) await page.getByRole("button", { name: "Show sidebar" }).click();
    if (width === 1024) await page.locator("#report-context-toggle").click();
    await expect.poll(() => strip.evaluate(list => {
      const current = list.querySelector('[aria-pressed=true]')!.getBoundingClientRect();
      const bounds = list.getBoundingClientRect();
      return current.left >= bounds.left - 1 && current.right <= bounds.right + 1;
    })).toBe(true);
    const layout = await strip.evaluate(list => ({
      overflow: list.scrollWidth > list.clientWidth,
      lines: new Set(Array.from(list.querySelectorAll("button"), button => button.offsetTop)).size,
      fits: [document.documentElement, list.closest(".report-writing")!].every(el => el.scrollWidth <= el.clientWidth),
    }));
    expect(layout).toEqual({ overflow: true, lines: 1, fits: true });
    const text = tabs.last().locator(".specimen-tab-name");
    if (width === 400) await expect(text).toBeHidden();
    else expect(await text.evaluate(el => el.scrollWidth > el.clientWidth)).toBe(true);
    await expect(add).toBeVisible();
    const before = (await tabs.last().boundingBox())!.width;
    await tabs.last().press("ArrowLeft");
    expect((await tabs.last().boundingBox())!.width).toBe(before);
    await tabs.nth((await tabs.count()) - 2).press("ArrowRight");
  }
  await tabs.last().press("Tab");
  await expect(add).toBeFocused();
  await tabs.last().press("Home");
  await expect(tabs.first()).toBeFocused();
  await expect(strip).toHaveJSProperty("scrollLeft", 0);
});
