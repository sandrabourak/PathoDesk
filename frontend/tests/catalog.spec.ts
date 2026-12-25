import { newReportForm, registerPatient } from "./patientWorkflow";
import { readdirSync, readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";

type Summary = {
  id: string;
  section: "clinical_information" | "gross_description" | "microscopic_description";
  applicability: { specimen_names: { name: string }[] };
};
type Element = {
  label: string;
  kind: "date" | "text" | "integer" | "decimal" | "range" | "single_choice" | "multiple_choice";
  required: boolean;
  choices: string[];
  when: object | null;
  unit: string | null;
};
const labels = {
  clinical_information: "Clinical information",
  gross_description: "Gross description",
  microscopic_description: "Microscopic description",
};
const folder = new URL("../../templates/", import.meta.url);
const catalog: Summary[] = readdirSync(folder).filter(name => name.endsWith(".json"))
  .map(name => JSON.parse(readFileSync(new URL(name, folder), "utf8")));

test("the browser test matrix includes all 52 templates", () => expect(catalog).toHaveLength(52));

for (const [index, template] of catalog.entries()) {
  test(`${template.id} renders and inserts into the intended section`, async ({ page, request }) => {
    const response = await request.get(`/api/templates/${template.id}`);
    expect(response.ok()).toBeTruthy();
    const { elements } = await response.json() as { elements: Element[] };
    const available = elements.filter(element => !element.when);
    const required = available.find(element => element.required);
    const preferredKind = template.section === "clinical_information" ? "date"
      : template.id === "g085_oesophageal_biopsy_microscopic" ? "multiple_choice" : undefined;
    const field = required ?? available.find(element => element.kind === preferredKind) ?? available[0];
    expect(field).toBeDefined();
    await page.goto("/?storage=temporary");
    // Similar template IDs are used as surnames. Keep fixture birth dates distinct.
    const birth = new Date(Date.UTC(1980, 0, index + 1)).toISOString().slice(0, 10);
    await registerPatient(page, "Synthetic catalog", template.id, "", "", birth);
    const creation = await newReportForm(page, "SYN-G085-01");
    await creation.getByRole("button", { name: "Create", exact: true }).click();
    const specimenName = template.applicability.specimen_names[0].name;
    await page.getByRole("button", { name: "Show specimen details" }).click();
    await page.getByRole("combobox", { name: "Specimen name" }).fill(specimenName);
    await page.getByRole("option", { name: specimenName, exact: true }).click();
    const label = labels[template.section];
    await page.getByRole("button", { name: `Open templates for ${label}` }).click();
    const dialog = page.getByRole("dialog", { name: `${label} template` });
    await dialog.getByLabel("Applicable template").selectOption(template.id);
    if (!field.required) {
      await dialog.getByRole("button", { name: `Add ${field.label}`, exact: true }).click();
    }
    if (field.kind === "single_choice") {
      const choice = required ? "No tissue identified" : field.choices[0];
      await dialog.getByLabel(field.label, { exact: true }).selectOption({ label: choice });
    } else if (field.kind === "multiple_choice") {
      const choices = dialog.getByRole("group", { name: field.label, exact: true });
      await choices.getByRole("checkbox", { name: field.choices[0], exact: true }).check();
    } else if (field.kind === "range") {
      await dialog.getByLabel(`${field.label} lower end`, { exact: true }).fill("1");
      await dialog.getByLabel(`${field.label} upper end`, { exact: true }).fill("2");
    } else {
      const value = field.kind === "text" ? "Synthetic observation"
        : field.kind === "date" ? "2026-01-15" : "2";
      const inputLabel = field.unit ? `${field.label} (${field.unit})` : field.label;
      await dialog.getByLabel(inputLabel, { exact: true }).fill(value);
    }
    const preview = dialog.getByLabel("Editable generated text");
    await expect(preview).toHaveValue(/\S/);
    const generated = await preview.inputValue();
    await dialog.getByRole("button", { name: "Insert into report" }).click();
    await expect(page.getByLabel(label, { exact: true })).toHaveValue(generated);
    for (const other of Object.values(labels).filter(item => item !== label)) {
      await expect(page.getByLabel(other, { exact: true })).toHaveValue("");
    }
  });
}
