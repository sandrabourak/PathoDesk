import { expect, test } from "@playwright/test";

for (const prefilled of [false, true]) {
  test(`manual name entry reaches duplicate review ${prefilled ? "after replacing a search suggestion" : "from a blank form"}`, async ({ page }) => {
    await page.route("**/api/health/ready", route => route.fulfill({
      json: { database: "ready", persistent_api_storage: "postgresql" },
    }));
    await page.route("**/api/persistent/patients**", route => {
      if (route.request().method() !== "POST") return route.fulfill({ json: [] });
      expect(route.request().postDataJSON()).toMatchObject({
        first_name: "Ahmod", last_name: "A", birth_date: "2001-01-01", confirmed_matches: [],
      });
      return route.fulfill({ status: 409, json: { detail: { code: "potential_duplicates", matches: [{
        id: "10000000-0000-4000-8000-000000000091", first_name: "Ahmad", last_name: "A",
        birth_date: "2001-01-01", match_reason: "first_name_one_edit",
      }] } } });
    });
    await page.goto("/");
    await page.getByRole("link", { name: "Patients" }).click();
    if (prefilled) await page.getByLabel("First name", { exact: true }).fill("Ahm");
    await page.getByRole("button", { name: "Register new patient" }).click();
    const form = page.getByRole("dialog", { name: "Register patient" });
    const confirm = form.getByRole("button", { name: "Confirm First name" });
    await expect(confirm).toHaveCount(prefilled ? 1 : 0);
    await form.getByLabel("First name", { exact: true }).fill("ahmod");
    await form.getByLabel("Last name", { exact: true }).fill("A");
    await form.getByLabel("Date of birth", { exact: true }).fill("01.01.2001");
    await expect(confirm).toHaveCount(0);
    await form.getByRole("button", { name: "Register patient", exact: true }).click();
    await expect(page.getByRole("dialog", { name: "Potential duplicate patient" })).toBeVisible();
  });
}

test("duplicate registration reviews all candidates and requires explicit confirmation after edits", async ({ page }) => {
  const first = { id: "10000000-0000-4000-8000-000000000091", first_name: "synthetic",
    last_name: "review", birth_date: "1980-02-29", laboratory_identifier: "LAB-000105-5",
    administrative_gender: "female", match_reason: "exact_names" };
  const second = { ...first, id: "10000000-0000-4000-8000-000000000092",
    middle_names: "Example", laboratory_identifier: "LAB-000108-6", match_reason: "first_name_one_edit" };
  const confirmations: string[][] = [];
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/persistent/**", route => {
    if (route.request().method() === "POST") {
      const body = route.request().postDataJSON();
      confirmations.push(body.confirmed_matches);
      if (!body.confirmed_matches.length) return route.fulfill({
        status: 409, json: { detail: { code: "potential_duplicates", matches: [first, second] } },
      });
      expect(body.email).toBe("review@example.invalid");
      return route.fulfill({ json: { ...first, identifiers: [] } });
    }
    return route.fulfill({ json: route.request().url().endsWith(first.id) ? { ...first, identifiers: [] } : [] });
  });
  await page.setViewportSize({ width: 390, height: 640 });
  await page.goto("/");
  await page.getByRole("link", { name: "Patients" }).click();
  await page.getByRole("button", { name: "Register new patient" }).click();
  const form = page.getByRole("dialog", { name: "Register patient" });
  const review = page.getByRole("dialog", { name: "Potential duplicate patient" });
  const register = form.getByRole("button", { name: "Register patient", exact: true });
  await form.getByLabel("First name", { exact: true }).fill("Synthetic");
  await form.getByLabel("Last name", { exact: true }).fill("Review");
  await form.getByLabel("Date of birth", { exact: true }).fill("29.02.1980");
  await form.getByRole("button", { name: "Email", exact: true }).click();
  await form.getByRole("textbox", { name: "Email" }).fill("review@example.invalid");
  await register.click();
  await expect(review.getByText("LAB-000105-5")).toBeVisible();
  await expect(review.getByText("LAB-000108-6")).toBeVisible();
  await expect(review.getByRole("heading", { name: "Existing patient records" })).toBeVisible();
  await expect(review.getByText("Matching names and date of birth.")).toBeVisible();
  await expect(review.getByText(/First name differs by one edit/)).toBeVisible();
  const back = review.getByRole("button", { name: "Return to registration" });
  await expect(back).toBeFocused();
  await back.press("Enter");
  await expect(form.getByRole("textbox", { name: "Email" })).toHaveValue("review@example.invalid");
  await form.getByLabel("Middle names").fill("Amended");
  await register.click();
  const distinct = review.getByRole("button", { name: "Register as a different patient" });
  await distinct.click();
  await page.getByRole("dialog", { name: "Register a different patient", exact: true }).getByRole("button", { name: "Cancel", exact: true }).click();
  expect(confirmations).toEqual([[], []]);
  await distinct.click();
  await page.getByRole("dialog", { name: "Register a different patient", exact: true }).getByRole("button", { name: "Confirm registration", exact: true }).click();
  await expect(review).toHaveCount(0);
  expect(confirmations).toEqual([[], [], [first.id, second.id]]);
});

test("identifier search presents all matches with authority context and supports narrowing", async ({ page }) => {
  const first = { id: "10000000-0000-4000-8000-000000000091", first_name: "Synthetic", last_name: "North",
    birth_date: "1980-01-01", identifiers: [
      { system: "https://pathodesk.example/laboratory-patient", value: "LAB-000000000572-4" },
      { system: "urn:synthetic:north", value: "00017" },
      { system: "urn:synthetic:historical", value: "OLD-17" },
    ] };
  const second = { ...first, id: "10000000-0000-4000-8000-000000000092", last_name: "South",
    identifiers: [{ system: "urn:synthetic:south", value: "00017" }] };
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/issuing-authorities", route => route.fulfill({ json: [
    { system: "urn:synthetic:north", name: "Synthetic North Hospital" },
    { system: "urn:synthetic:south", name: "Synthetic South Hospital" },
  ] }));
  await page.route("**/api/persistent/**", route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/cases")) return route.fulfill({ json: [] });
    if (url.pathname.endsWith(first.id)) return route.fulfill({ json: first });
    return route.fulfill({ json: url.searchParams.get("namespace") === "urn:synthetic:north" ? [first] : [first, second] });
  });
  await page.goto("/");
  await page.getByRole("link", { name: "Patients" }).click();
  await page.getByRole("button", { name: "Search external identifiers" }).click();
  await page.getByLabel("External patient number").fill("00017");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("Synthetic North Hospital · 00017", { exact: true })).toBeVisible();
  await expect(page.getByText("Synthetic South Hospital · 00017", { exact: true })).toBeVisible();
  await page.getByLabel("Issuing institution or system").selectOption({ label: "Synthetic North Hospital" });
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("button", { name: "Synthetic South" })).toHaveCount(0);
  await page.getByRole("button", { name: "Synthetic North", exact: true }).click();
  await expect(page.getByText("LAB-000000000572-4", { exact: true })).toBeVisible();
  await expect(page.getByText("External patient number · Synthetic North Hospital", { exact: true })).toBeVisible();
  await expect(page.getByText("External patient number · Issuing authority unavailable", { exact: true })).toBeVisible();
  await expect(page.getByText("OLD-17", { exact: true })).toBeVisible();
  await expect(page.getByText("urn:synthetic:historical")).toHaveCount(0);
});

test("laboratory search submits an exact sequence without requiring a checksum", async ({ page }) => {
  const patient = { id: "10000000-0000-4000-8000-000000000091", first_name: "Synthetic", last_name: "North",
    birth_date: "1980-02-29", identifiers: [
      { system: "https://pathodesk.example/laboratory-patient", value: "LAB-000000000105-5" },
    ] };
  const unrelated = { ...patient, id: "10000000-0000-4000-8000-000000000092", last_name: "South" };
  const requests: URLSearchParams[] = [];
  let releasePrevious: () => void = () => {};
  const previous = new Promise<void>(resolve => { releasePrevious = resolve; });
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/persistent/patients?*", async route => {
    const query = new URL(route.request().url()).searchParams;
    requests.push(query);
    const identifier = query.get("laboratory_identifier");
    if (identifier === "000999") await previous;
    if (identifier === "000888") return route.fulfill({ json: [unrelated] });
    const matches = ["000105", "000105-5", "000000000105-5"];
    await route.fulfill({ headers: { "X-PathoDesk-Laboratory-Search": "applied" },
      json: identifier === null || identifier === "000999" ? [unrelated]
      : matches.includes(identifier) ? [patient] : [] }).catch(() => {});
  });
  await page.goto("/");
  await page.getByRole("link", { name: "Patients" }).click();
  const field = page.getByRole("textbox", { name: "Laboratory patient number" });
  await expect(page.getByRole("button", { name: "Synthetic South" })).toBeVisible();
  await field.pressSequentially("105");
  await field.press("Enter");
  await expect(field).toHaveValue("000105-");
  await expect(page.getByRole("button", { name: "Synthetic North" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Synthetic South" })).toHaveCount(0);
  expect(requests.at(-1)?.get("laboratory_identifier")).toBe("000105");

  await field.fill("999");
  await field.press("Enter");
  await expect.poll(() => requests.at(-1)?.get("laboratory_identifier")).toBe("000999");
  await field.fill("105-9");
  await field.press("Enter");
  await expect(page.getByText("No matching patients.")).toBeVisible();
  releasePrevious();
  await expect(page.getByRole("button", { name: "Synthetic South" })).toHaveCount(0);

  await field.fill("888");
  await field.press("Enter");
  await expect(page.getByRole("alert")).toContainText("The running backend did not confirm the laboratory filter.");
  await expect(page.locator(".patient-results li")).toHaveCount(0);

  await field.fill("");
  await field.pressSequentially("0001055");
  await expect(field).toHaveValue("000105-5");
  await page.getByLabel("Date of birth", { exact: true }).pressSequentially("29021980");
  await field.press("Enter");
  await expect(page.getByRole("button", { name: "Synthetic North" })).toBeVisible();
  expect(requests.at(-1)?.get("birth_date")).toBe("1980-02-29");
  for (const text of ["LAB-000000000105-5", "0001055"]) {
    await field.evaluate((input, pasted) => {
      const clipboardData = new DataTransfer();
      clipboardData.setData("text", pasted);
      input.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData }));
    }, text);
    await expect(field).toHaveValue(text.startsWith("LAB") ? "000000000105-5" : "000105-5");
    await field.press("Enter");
    await expect(page.getByRole("button", { name: "Synthetic North" })).toBeVisible();
  }
  await field.press("End");
  await field.press("Backspace");
  await expect(field).toHaveValue("000105-");
});

test("registration confirms structured search suggestions and validates dates and demographic reasons inline", async ({ page }) => {
  const patient = "10000000-0000-4000-8000-000000000091";
  let submissions = 0;
  const record = { id: patient, first_name: "Ana-María", last_name: "von der Leyen", birth_date: null,
    identifiers: [], revision: 1 };
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/issuing-authorities", route => route.fulfill({ json: [] }));
  await page.route("**/api/persistent/**", async route => {
    if (route.request().method() === "POST") {
      submissions++;
      expect(route.request().postDataJSON()).toMatchObject({ first_name: "Ana-María", last_name: "von der Leyen",
        birth_date: null, demographic_exceptions: { birth_date: "Date unavailable in referral." } });
      if (submissions === 1) return route.fulfill({ status: 422, json: {
        detail: { code: "invalid_request", issues: [{ code: "string_pattern_mismatch", path: ["body", "first_name"] }] },
      } });
      return route.fulfill({ json: record });
    }
    return route.fulfill({ json: route.request().url().endsWith(patient) ? record : [] });
  });
  await page.goto("/");
  await page.getByRole("link", { name: "Patients" }).click();
  await page.getByLabel("First name", { exact: true }).fill("ana");
  await page.getByLabel("Last name", { exact: true }).fill("von der Leyen");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page.getByRole("button", { name: "Register new patient" }).click();
  const form = page.getByRole("dialog");
  await form.getByRole("button", { name: "Add external identifier" }).click();
  await expect(form.getByText(/Configure an issuing authority/)).toBeVisible();
  await expect(form.getByLabel(/External patient number/)).toHaveCount(0);
  const submit = form.getByRole("button", { name: "Register patient", exact: true });
  const first = form.getByLabel("First name", { exact: true });
  const birth = form.getByLabel("Date of birth", { exact: true });
  const confirm = form.getByRole("button", { name: "Confirm First name" });
  await expect(first).toHaveValue("ana");
  await expect(form.getByLabel("Last name", { exact: true })).toHaveValue("von der Leyen");
  await first.focus();
  await first.press("Tab");
  await expect(first).toHaveValue("Ana");
  await birth.fill("29.02.1980");
  await submit.click();
  await expect(form.getByText("Confirm First name before registering.")).toBeVisible();
  expect(submissions).toBe(0);
  await confirm.click();
  await expect(confirm).toHaveAttribute("aria-pressed", "true");
  await first.fill("Ana-María");
  await expect(confirm).toHaveCount(0);
  await form.getByRole("button", { name: "Confirm Last name" }).click();
  for (const date of ["31.02.1980", "29.02.1900", "12.05.2090"]) {
    await birth.fill(date);
    await submit.click();
    await expect(birth).toHaveAttribute("aria-invalid", "true");
  }
  await birth.fill("");
  await submit.click();
  await form.getByRole("button", { name: "Add reason for missing Date of birth" }).click();
  const reason = form.getByLabel("Reason for missing Date of birth", { exact: true });
  await expect(reason).toBeFocused();
  await reason.fill("Date unavailable in referral.");
  await birth.fill("29.02.1980");
  await expect(reason).toHaveCount(0);
  await birth.fill("");
  await submit.click();
  await expect(reason).toHaveValue("");
  await reason.fill("Date unavailable in referral.");
  expect(submissions).toBe(0);
  await submit.click();
  await expect(first).toHaveAttribute("aria-invalid", "true");
  await expect(first).toHaveValue("Ana-María");
  await expect(form.getByText("Enter a valid First name.")).toBeVisible();
  await submit.click();
  await expect(page.getByRole("heading", { name: "Ana-María von der Leyen" })).toBeVisible();
  expect(submissions).toBe(2);
});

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
  await page.getByRole("link", { name: "Patients" }).click();
  await expect(page.getByRole("button", { name: "Register new patient" })).toHaveCount(0);
  expect(clinicalRequests).toEqual([]);
});

test("disabled or unreachable readiness requires explicit temporary selection", async ({ page }) => {
  let unreachable = false;
  await page.route("**/api/health/ready", route => unreachable ? route.abort("connectionreset") : route.fulfill({
    status: 503, json: { database: "disabled", persistent_api_storage: "disabled" },
  }));
  await page.goto("/");
  await expect(page.getByText("Persistent storage is unavailable.", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open synthetic example" })).toHaveCount(0);
  unreachable = true;
  await page.reload();
  await expect(page.getByText("Persistent storage is unavailable.", { exact: false })).toBeVisible();
  await page.goto("/?storage=temporary");
  await expect(page.getByText("Temporary session.", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open synthetic example" })).toBeVisible();
});

test("persistent draft save, stale revision, read-only recovery, and lease release use only persistent routes", async ({ page }) => {
  const patient = "10000000-0000-4000-8000-000000000001";
  const caseId = "10000000-0000-4000-8000-000000000002";
  const report = "10000000-0000-4000-8000-000000000003";
  const leaseId = "10000000-0000-4000-8000-000000000004";
  const person = { id: patient, first_name: "Synthetic", last_name: "Persistence", birth_date: "1980-05-12",
    identifiers: [{ system: "urn:pathodesk:lab", value: "LAB-000000000001-3" }], revision: 1 };
  const specimens = ["A", "B"].map((identifier, index) => ({
    id: `10000000-0000-4000-8000-00000000001${index}`, identifier, specimen_name: `Synthetic specimen ${identifier}`,
    collection_date: null, fixative_preservation: null, template_specimen_name: null, specimen_type: null,
    anatomical_source: null, expanded_findings: [], sections: { gross_description: `Gross findings ${identifier}` },
  }));
  const registeredCase = { id: caseId, report_id: report, date_received: "2026-01-03",
    accession_number: "SYN-2026-01", specimens, created_at: "2026-01-03T11:00:00Z",
    modified_at: "2026-01-03T11:00:00.123456Z" };
  let saved = {
    revision: 1, templates: {},
    draft: { id: report, patient: { id: patient, given_names: "Synthetic", family_name: "Persistence",
      birth_date: "1980-05-12", identifiers: person.identifiers, administrative_gender: null },
    case: { ...registeredCase, specimens, requesting_service: null, requesting_physician: "Synthetic " + "Referral".repeat(22) },
    reporting_pathologist: "", pathologist_title: null, report_date: null, signature: null, finalized_at: null,
    sections: { diagnosis: "Synthetic diagnosis for review.", clinical_information: "", comments: "" },
    diagnosis_review_required: true, template_contributions: [], is_example: false },
  };
  let stale = false;
  let unavailable = false;
  let specimenAttempts = 0;
  let promotionAttempts = 0;
  let leaseRenewals = 0;
  let failRenewal = false;
  let caseTimestamp = registeredCase.modified_at;
  let released = 0;
  let saveRequests = 0;
  let holdManualSave = false;
  let releaseSave!: () => void;
  const firstSave = new Promise<void>(resolve => { releaseSave = resolve; });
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
    if (path === `/cases/${caseId}`) {
      if (method === "PUT") {
        expect(route.request().postDataJSON().expected_modified_at).toBe("2026-01-03T11:00:00.123456Z");
        return route.fulfill({ status: 409, json: { detail: { code: "stale_case_metadata" } } });
      }
      return route.fulfill({ json: { ...registeredCase, modified_at: caseTimestamp } });
    }
    if (path === `/cases/${caseId}/specimen-order` && method === "PUT") {
      const { specimen_ids, revision, lease_id } = route.request().postDataJSON();
      expect(lease_id).toBe(leaseId);
      expect(revision).toBe(saved.revision);
      const ordered = specimen_ids.map((id: string) => saved.draft.case.specimens.find(item => item.id === id)!);
      registeredCase.specimens = ordered;
      saved = { ...saved, revision: revision + 1, draft: { ...saved.draft, case: { ...saved.draft.case, specimens: ordered } } };
      return route.fulfill({ json: saved });
    }
    if (path === `/cases/${caseId}/specimens` && method === "POST") {
      specimenAttempts++;
      return route.abort("connectionreset");
    }
    if (path === `/reports/${report}/draft/specimens` && method === "POST") {
      promotionAttempts++;
      const { provisional_id } = route.request().postDataJSON();
      const previous = saved.draft.case.specimens.find(item => item.id === provisional_id)!;
      const promoted = { ...previous, identifier: "C" };
      registeredCase.specimens.push(promoted);
      saved = { ...saved, revision: saved.revision + 1, draft: { ...saved.draft, case: { ...saved.draft.case,
        specimens: saved.draft.case.specimens.map(item => item.id === provisional_id ? promoted : item) } } };
      return route.abort("connectionreset");
    }
    if (path === `/cases/${caseId}/specimens/${specimens[0].id}` && method === "PUT")
      return route.fulfill({ status: 409, json: { detail: { code: "stale_draft_revision" } } });
    if (path.endsWith("/diagnosis-review/acknowledge") && method === "POST") {
      expect(route.request().postDataJSON()).toEqual({ revision: saved.revision, lease_id: leaseId });
      saved = { ...saved, revision: saved.revision + 1, draft: { ...saved.draft, diagnosis_review_required: false } };
      return route.fulfill({ json: saved });
    }
    if (path === `/reports/${report}`) return route.fulfill({ json: { case_id: caseId } });
    if (path.endsWith("/lease")) {
      if (method === "PUT") {
        leaseRenewals++;
        if (failRenewal) return route.abort("connectionreset");
      }
      if (method === "DELETE") {
        expect(route.request().postDataJSON()).toEqual({ lease_id: leaseId });
        released++;
        return route.fulfill({ status: 204 });
      }
      return route.fulfill({ json: { lease_id: leaseId, expires_at: new Date(Date.now() + 3600000).toISOString() } });
    }
    if (path.endsWith("/draft") && method === "GET") return route.fulfill({ json: saved });
    if (path.endsWith("/draft") && method === "PUT") {
      const submitted = route.request().postDataJSON();
      expect(submitted.revision).toBe(saved.revision);
      expect(submitted.lease_id).toBe(leaseId);
      saveRequests++;
      if (holdManualSave) await firstSave;
      if (unavailable) return route.abort("connectionreset");
      if (stale) return route.fulfill({ status: 409, json: { detail: { code: "stale_draft_revision" } } });
      saved = { ...saved, draft: submitted.draft, revision: saved.revision + 1 };
      return route.fulfill({ json: saved });
    }
    return route.fulfill({ status: 404 });
  });
  await page.clock.install();
  await page.goto("/");
  await expect(page.getByText("PostgreSQL storage.")).toBeVisible();
  await page.getByRole("link", { name: "Patients" }).click();
  await page.getByRole("button", { name: "Synthetic Persistence" }).click();
  await page.getByRole("button", { name: "Open report SYN-2026-01" }).click();
  await expect(page.getByText("Synthetic data only.", { exact: true })).toBeVisible();
  await expect(page.getByText("PostgreSQL storage.")).toHaveCount(0);
  const topBar = page.locator(".shell-header");
  await expect(topBar).toHaveCSS("height", "40px");
  await expect(topBar).toContainText("SYN-2026-01");
  const inlineContext = page.getByRole("complementary", { name: "Patient and case context" });
  const storageAlert = page.getByRole("alert").filter({ hasText: "Database operation unavailable" });
  const warningBox = (await storageAlert.boundingBox())!;
  expect((await inlineContext.boundingBox())!.y - warningBox.y - warningBox.height).toBeLessThanOrEqual(4);
  expect((await inlineContext.boundingBox())!.width).toBe(240);
  const context = page.getByRole("button", { name: "Patient & case" });
  await page.setViewportSize({ width: 420, height: 720 });
  await expect(context).toHaveAttribute("aria-expanded", "false");
  await context.click();
  const panel = page.getByRole("complementary", { name: "Patient and case context" });
  await expect(panel).toContainText("Referral".repeat(22));
  expect(await panel.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.setViewportSize({ width: 1440, height: 900 });
  const overflow = page.getByRole("button", { name: "More report actions" });
  await overflow.press("Enter");
  const discard = page.getByRole("button", { name: "Discard working draft" });
  await expect(discard).toBeFocused();
  await discard.press("Escape");
  await expect(overflow).toBeFocused();
  await expect(discard).toBeHidden();
  await overflow.click();
  await page.getByRole("heading", { name: "Report editor" }).click();
  await expect(discard).toBeHidden();
  await page.getByRole("button", { name: "Acknowledge Diagnosis review" }).click();
  await expect(page.getByText("Shared across the report", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Show specimen details" }).click();
  const selectedTab = page.locator(".specimen-select[aria-pressed=true]");
  for (const [action, position] of [["Move later", 1], ["Move earlier", 0]] as const) {
    await page.getByRole("button", { name: action }).click();
    await expect(page.locator(".specimen-select").nth(position)).toHaveAttribute("aria-pressed", "true");
    await expect(selectedTab).toHaveAttribute("id", "select-specimen-" + specimens[0].id);
    await expect(page.getByLabel("Gross description", { exact: true })).toHaveValue("Gross findings A");
  }
  await page.getByRole("button", { name: "Correct specimen details" }).click();
  let specimenCorrection = page.getByRole("dialog");
  await specimenCorrection.getByLabel("Fixative / preservation").fill("Pending specimen correction");
  await specimenCorrection.getByRole("button", { name: "Save correction" }).click();
  await specimenCorrection.getByRole("button", { name: "Retrieve current case and draft" }).click();
  await specimenCorrection.getByRole("button", { name: "I reviewed the current details" }).click();
  await expect(specimenCorrection.getByLabel("Fixative / preservation")).toHaveValue("Pending specimen correction");
  await specimenCorrection.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("button", { name: "Correct case details" }).click();
  let correction = page.getByRole("dialog");
  await correction.getByLabel("Requesting service").fill("Pending correction");
  await correction.getByRole("button", { name: "Save correction" }).click();
  await correction.getByRole("button", { name: "Retrieve current case and draft" }).click();
  await correction.getByRole("button", { name: "I reviewed the current details" }).click();
  await expect(correction.getByLabel("Requesting service")).toHaveValue("Pending correction");
  await correction.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("button", { name: "Add specimen", exact: true }).click();
  await page.getByRole("button", { name: "Register specimen now" }).click();
  correction = page.getByRole("dialog");
  await correction.getByRole("combobox", { name: "Specimen name" }).fill("Synthetic direct specimen");
  await correction.getByRole("button", { name: "Register specimen", exact: true }).click();
  await expect(correction.getByText(/may already have succeeded/)).toBeVisible();
  await expect(correction.getByRole("button", { name: "Register specimen", exact: true })).toBeDisabled();
  await correction.getByRole("button", { name: "Retrieve current case and draft" }).click();
  await correction.getByRole("button", { name: "I reviewed the current details" }).click();
  await expect(correction.getByRole("combobox", { name: "Specimen name" })).toHaveValue("Synthetic direct specimen");
  await correction.getByRole("button", { name: "Cancel" }).click();
  expect(specimenAttempts).toBe(1);
  await page.getByRole("button", { name: "Add specimen", exact: true }).click();
  await page.getByRole("button", { name: "Add provisional specimen" }).click();
  await page.getByRole("button", { name: "Show specimen details" }).click();
  const name = page.getByRole("combobox", { name: "Specimen name" });
  await name.fill("Synthetic promotion recovery");
  await name.press("Tab");
  await page.getByLabel("Gross description", { exact: true }).fill("Synthetic findings before promotion.");
  await page.getByRole("button", { name: "Register this specimen" }).click();
  const promotion = page.getByRole("dialog");
  await promotion.getByRole("button", { name: "Register specimen", exact: true }).click();
  await expect(promotion.getByText(/may already have succeeded/)).toBeVisible();
  await expect(promotion.getByRole("button", { name: "Register specimen", exact: true })).toBeDisabled();
  await promotion.getByRole("button", { name: "Retrieve current case and draft" }).click();
  await promotion.getByRole("button", { name: "I reviewed the current details" }).click();
  await expect(promotion).toBeHidden();
  await expect(page.getByLabel("Specimen identifier")).toHaveValue("C");
  await expect(page.getByLabel("Gross description", { exact: true })).toHaveValue("Synthetic findings before promotion.");
  expect(promotionAttempts).toBe(1);
  const tabA = page.locator("#select-specimen-" + specimens[0].id);
  const tabB = page.locator("#select-specimen-" + specimens[1].id);
  const microscopy = page.getByLabel("Microscopic description", { exact: true });
  await tabA.click();
  await microscopy.fill("Synthetic microscopy A");
  await tabB.click();
  await microscopy.fill("Synthetic microscopy B");
  await tabA.press("Enter");
  await expect(microscopy).toHaveValue("Synthetic microscopy A");
  await page.clock.fastForward(1600);
  await expect.poll(() => saved.draft.case.specimens.slice(0, 2).map(item =>
    Reflect.get(item.sections, "microscopic_description"))).toEqual(["Synthetic microscopy A", "Synthetic microscopy B"]);
  await expect(page.getByText("All changes saved")).toBeVisible();
  const comments = page.getByLabel("Comments", { exact: true });
  await comments.fill("Synthetic saved content.");
  const saveButton = page.getByRole("button", { name: "Save draft" });
  const savesBeforeManual = saveRequests;
  holdManualSave = true;
  const previewControl = topBar.getByRole("button", { name: "Preview report" });
  await previewControl.focus();
  await page.keyboard.press("ControlOrMeta+s");
  await expect(saveButton).toHaveAttribute("aria-busy", "true");
  await expect(page.getByText("All changes saved")).toHaveCount(0);
  await expect.poll(() => saveRequests).toBe(savesBeforeManual + 1);
  holdManualSave = false;
  releaseSave();
  await expect(page.getByText("All changes saved")).toBeVisible();
  expect(saveRequests).toBe(savesBeforeManual + 1);
  expect(saved.draft.sections.comments).toBe("Synthetic saved content.");
  await page.getByRole("button", { name: "Open patient record" }).click();
  await expect.poll(() => released).toBe(1);
  await page.getByRole("button", { name: "Open report SYN-2026-01" }).click();
  await expect(comments).toHaveValue("Synthetic saved content.");
  await tabB.click();
  await expect(microscopy).toHaveValue("Synthetic microscopy B");
  await tabA.click();
  await expect(microscopy).toHaveValue("Synthetic microscopy A");
  await comments.fill("Synthetic unsaved content.");
  unavailable = true;
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByText("Could not reach the local PathoDesk API.", { exact: false })).toBeVisible();
  await expect(page.getByText("All changes saved")).toHaveCount(0);
  await expect(comments).toHaveValue("Synthetic unsaved content.");
  unavailable = false;
  stale = true;
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByText("Read-only. Editing access is unavailable.")).toBeVisible();
  await expect(comments).toHaveValue("Synthetic unsaved content.");
  await expect(page.locator("footer.report-action-footer")).toContainText("Save could not be confirmed");
  await expect(comments).toHaveAttribute("readonly", "");
  await expect(overflow).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save draft" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Add specimen", exact: true })).toBeDisabled();
  await page.getByRole("button", { name: /Synthetic specimen B/ }).click();
  const gross = page.getByLabel("Gross description", { exact: true });
  await expect(gross).toHaveValue("Gross findings B");
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await expect(page.getByLabel("Specimen identifier")).toHaveValue("B");
  await expect(page.getByLabel("Specimen identifier")).toHaveAttribute("readonly", "");
  await expect(page.getByRole("button", { name: /Actions for specimen/ })).toHaveCount(0);
  await gross.selectText();
  expect(await gross.evaluate(element => (element as HTMLTextAreaElement).selectionEnd)).toBe("Gross findings B".length);
  await expect(page.getByRole("button", { name: "Open templates for Gross description" })).toBeDisabled();
  expect(saved.draft.sections.comments).toBe("Synthetic saved content.");
  await page.getByRole("button", { name: "Reopen saved draft" }).click();
  await page.getByRole("dialog", { name: "Unsaved report changes", exact: true }).getByRole("button", { name: "Discard unsaved changes and continue", exact: true }).click();
  await expect(comments).toHaveValue("Synthetic saved content.");
  await expect(comments).toBeEditable();
  // Reopening can renew a retained lease before the scheduled heartbeat.
  const renewalsAfterReopen = leaseRenewals;
  await page.clock.fastForward(121_000);
  await expect.poll(() => leaseRenewals).toBe(renewalsAfterReopen + 1);
  await comments.fill("Synthetic unsaved after renewal.");
  unavailable = true;
  failRenewal = true;
  await page.clock.fastForward(121_000);
  await expect(page.getByText("Read-only. Editing access is unavailable.")).toBeVisible();
  await expect(comments).toHaveValue("Synthetic unsaved after renewal.");
  caseTimestamp = "2026-01-03T11:00:00.123457Z";
  failRenewal = false;
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await expect(page.getByText(/The saved draft has changed/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Save draft" })).toBeDisabled();
  expect(temporary).toEqual([]);
});

test("patient registration uncertainty and demographic conflicts require explicit review", async ({ page }) => {
  const id = "10000000-0000-4000-8000-000000000011";
  const person = { id, first_name: "Synthetic", last_name: "Review", birth_date: "1980-05-12",
    telephone: "000-111", identifiers: [], revision: 1 };
  let registrations = 0;
  let corrections = 0;
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/persistent/**", async route => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    if (url.pathname.endsWith("/cases")) return route.fulfill({ json: [] });
    if (url.pathname.endsWith(`/patients/${id}`)) {
      if (method === "PATCH") {
        corrections++;
        if (corrections === 1) return route.fulfill({ status: 409, json: { detail: { code: "stale_patient_revision" } } });
        expect(route.request().postDataJSON()).toMatchObject({ revision: 2, middle_names: "Pending", telephone: "000-222" });
      }
      return route.fulfill({ json: corrections ? { ...person, telephone: "000-222", revision: 2 } : person });
    }
    if (method === "POST") {
      registrations++;
      return route.abort("connectionreset");
    }
    return route.fulfill({ json: registrations ? [person] : [] });
  });
  await page.goto("/");
  await page.getByRole("link", { name: "Patients" }).click();
  await page.getByRole("button", { name: "Register new patient" }).click();
  let form = page.getByRole("dialog");
  await form.getByLabel("First name", { exact: true }).fill("Synthetic");
  await form.getByLabel("Last name", { exact: true }).fill("Review");
  await form.getByLabel("Date of birth", { exact: true }).fill("1980-05-12");
  await form.getByRole("button", { name: "Register patient", exact: true }).click();
  await expect(form.getByText(/Registration may already have succeeded/)).toBeVisible();
  await expect(form.getByRole("button", { name: "Register patient", exact: true })).toBeDisabled();
  await expect(form.getByLabel("Last name", { exact: true })).toHaveValue("Review");
  await form.getByRole("button", { name: "Retrieve current patient records" }).click();
  await form.getByRole("button", { name: "Synthetic Review" }).click();
  expect(registrations).toBe(1);
  await page.getByRole("button", { name: "Edit patient details" }).click();
  form = page.getByRole("dialog");
  await form.getByLabel("Middle names").fill("Pending");
  await form.getByRole("button", { name: "Save patient details" }).click();
  await form.getByRole("button", { name: "Retrieve current patient records" }).click();
  await expect(form.getByText("Previously 000-111 · Current 000-222")).toBeVisible();
  await expect(form.getByLabel("Middle names")).toHaveValue("Pending");
  await form.getByRole("button", { name: "Keep my corrections after review" }).click();
  await form.getByRole("button", { name: "Save patient details" }).click();
  await expect(form).toBeHidden();
  expect(corrections).toBe(2);
});

test("patient case pages and uncertain case registration remain reviewable", async ({ page }) => {
  const person = { id: "10000000-0000-4000-8000-000000000022", first_name: "Synthetic", last_name: "Cases",
    birth_date: "1980-05-12", identifiers: [], revision: 1 };
  const cases = Array.from({ length: 26 }, (_, index) => ({
    report_id: `report-${index + 1}`, accession_number: `SYN-C${index + 1}`, specimens: [], created_at: "2026-01-03T11:00:00Z",
  }));
  let submissions = 0;
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/persistent/**", route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/organizations")) return route.fulfill({ json: [] });
    if (url.pathname.endsWith("/cases")) {
      if (route.request().method() === "POST") {
        submissions++;
        return route.abort("connectionreset");
      }
      const start = Number(url.searchParams.get("offset") || 0);
      return route.fulfill({ json: cases.slice(start, start + 25) });
    }
    return route.fulfill({ json: url.pathname.endsWith("/patients") ? [person] : person });
  });
  await page.goto("/");
  await page.getByRole("link", { name: "Patients" }).click();
  await page.getByRole("button", { name: "Synthetic Cases" }).click();
  await page.getByRole("button", { name: "Load more cases" }).click();
  await expect(page.getByRole("button", { name: "Open report SYN-C26", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open report SYN-C1", exact: true })).toHaveCount(1);
  await page.getByRole("button", { name: "New case", exact: true }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel("Date received").fill("2025-01-02");
  await form.getByRole("button", { name: "Create", exact: true }).click();
  await expect(form.getByText(/may already have succeeded/)).toBeVisible();
  await form.getByRole("button", { name: "Review registered cases" }).click();
  await expect(form.getByRole("button", { name: "Open report SYN-C1", exact: true })).toBeVisible();
  await expect(form.getByLabel("Date received")).toHaveValue("2025-01-02");
  await expect(form.getByRole("button", { name: "Create", exact: true })).toHaveCount(0);
  expect(submissions).toBe(1);
});
