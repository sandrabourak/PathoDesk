import { expect, test } from "@playwright/test";

test("configured but unavailable storage never opens the temporary clinical workflow", async ({ page }) => {
  await page.route("**/api/health/ready", route => route.fulfill({
    status: 503, json: { database: "not_ready", persistent_api_storage: "postgresql" },
  }));
  const clinicalRequests: string[] = [];
  page.on("request", request => {
    if (/\/api\/(patients|reports)/.test(request.url())) clinicalRequests.push(request.url());
  });
  await page.goto("/");
  await expect(page.getByText("Persistent storage is unavailable.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Open synthetic example" })).toHaveCount(0);
  await page.getByRole("button", { name: "Patients" }).click();
  await expect(page.getByRole("button", { name: "Register new patient" })).toHaveCount(0);
  expect(clinicalRequests).toEqual([]);
});

test("persistent draft save, stale revision, read-only recovery, and lease release use only persistent routes", async ({ page }) => {
  const patient = "10000000-0000-4000-8000-000000000001";
  const caseId = "10000000-0000-4000-8000-000000000002";
  const report = "10000000-0000-4000-8000-000000000003";
  const leaseId = "10000000-0000-4000-8000-000000000004";
  const person = { id: patient, first_name: "Synthetic", last_name: "Persistence", birth_date: "1980-05-12",
    identifiers: [{ system: "urn:pathodesk:lab", value: "LAB-000000000001-3" }], revision: 1 };
  const registeredCase = { id: caseId, report_id: report, date_received: "2026-01-03",
    accession_number: "SYN-2026-01", specimens: [], created_at: "2026-01-03T11:00:00Z",
    modified_at: "2026-01-03T11:00:00.123456Z" };
  let saved = {
    revision: 1, templates: {},
    draft: { id: report, patient: { id: patient, given_names: "Synthetic", family_name: "Persistence",
      birth_date: "1980-05-12", identifiers: person.identifiers, administrative_gender: null },
    case: { ...registeredCase, requesting_service: null, requesting_physician: null },
    reporting_pathologist: "", pathologist_title: null, report_date: null, signature: null, finalized_at: null,
    sections: { diagnosis: "", clinical_information: "", comments: "" },
    diagnosis_review_required: false, template_contributions: [], is_example: false },
  };
  let stale = false;
  let released = 0;
  const temporary: string[] = [];
  page.on("request", request => {
    if (/\/api\/(patients|reports)/.test(request.url())) temporary.push(request.url());
  });
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/persistent/**", async route => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace("/api/persistent", "");
    const method = route.request().method();
    if (path === "/patients") return route.fulfill({ json: [person] });
    if (path === `/patients/${patient}`) return route.fulfill({ json: person });
    if (path === `/patients/${patient}/cases`) return route.fulfill({ json: [registeredCase] });
    if (path === `/cases/${caseId}`) return route.fulfill({ json: registeredCase });
    if (path === `/reports/${report}`) return route.fulfill({ json: { case_id: caseId } });
    if (path.endsWith("/lease")) {
      if (method === "DELETE") {
        expect(route.request().postDataJSON()).toEqual({ lease_id: leaseId });
        released++;
        return route.fulfill({ status: 204 });
      }
      return route.fulfill({ json: { lease_id: leaseId, expires_at: new Date(Date.now() + 300000).toISOString() } });
    }
    if (path.endsWith("/draft") && method === "GET") return route.fulfill({ json: saved });
    if (path.endsWith("/draft") && method === "PUT") {
      const submitted = route.request().postDataJSON();
      expect(submitted.revision).toBe(saved.revision);
      expect(submitted.lease_id).toBe(leaseId);
      if (stale) return route.fulfill({ status: 409, json: { detail: { code: "stale_draft_revision" } } });
      saved = { ...saved, draft: submitted.draft, revision: saved.revision + 1 };
      return route.fulfill({ json: saved });
    }
    return route.fulfill({ status: 404 });
  });
  await page.goto("/");
  await expect(page.getByText("PostgreSQL storage.")).toBeVisible();
  await page.getByRole("button", { name: "Patients" }).click();
  await page.getByRole("button", { name: "Synthetic Persistence" }).click();
  await page.getByRole("button", { name: "Open report SYN-2026-01" }).click();
  const comments = page.getByLabel("Comments", { exact: true });
  await comments.fill("Synthetic saved content.");
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByText("Draft saved to PostgreSQL.")).toBeVisible();
  expect(saved.draft.sections.comments).toBe("Synthetic saved content.");
  await page.getByRole("button", { name: "Open patient record" }).click();
  await expect.poll(() => released).toBe(1);
  await page.getByRole("button", { name: "Open report SYN-2026-01" }).click();
  await expect(comments).toHaveValue("Synthetic saved content.");
  await comments.fill("Synthetic unsaved content.");
  stale = true;
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByText("Read-only. Editing access is unavailable.")).toBeVisible();
  await expect(comments).toHaveValue("Synthetic unsaved content.");
  await expect(page.getByText("Unsaved changes")).toBeVisible();
  expect(saved.draft.sections.comments).toBe("Synthetic saved content.");
  expect(temporary).toEqual([]);
});
