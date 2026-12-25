import { expect, test } from "@playwright/test";
import { captureVisualBaseline } from "./captureVisualBaseline";

const account = "12000000-0000-4000-8000-000000000001";
const patient = "12000000-0000-4000-8000-000000000002";
const caseId = "12000000-0000-4000-8000-000000000003";
const reportId = "12000000-0000-4000-8000-000000000004";
const pathologist = "12000000-0000-4000-8000-000000000005";

for (const [kind, impact] of [["amendment", "urgent"], ["addendum", "urgent"], ["amendment", "potential"]] as const) {
  test(`${impact} ${kind} notification starts only after successful issuance`, async ({ page }) => {
    const base = "12000000-0000-4000-8000-000000000006";
    const version = "12000000-0000-4000-8000-000000000007";
    const metadata = { revision_id: caseId, base_version_id: base, revision_type: kind, reason: "Synthetic reason", impact };
    const draft = { id: reportId, patient: { id: patient, identifiers: [] },
      case: { id: caseId, accession_number: "SYN-NOTIFY", specimens: [], requesting_physician: "Dr Synthetic Referrer",
        requesting_service: "Synthetic service" },
      sections: { diagnosis: "Synthetic diagnosis", clinical_information: "", comments: "" },
      template_contributions: [], supplementary_findings: kind === "addendum" ? "Synthetic finding" : "" };
    const document = { draft, version_id: version, version_number: 2, revision_metadata: metadata,
      authorized_at: "2026-01-03T08:30:00Z", issued_at: "2026-01-03T08:30:01Z",
      letterhead: { name: "Synthetic Laboratory", address: [], timezone: "Europe/Berlin" } };
    let issued = false;
    let permitted = impact !== "urgent";
    let warningDocumented = false;
    await page.route("**/api/auth/session", route => route.fulfill({ json: {
      id: account, name: "Synthetic Pathologist", roles: ["Pathologist"], csrf: "fixture",
      permissions: ["patient.read", "case.read", "report.read", "draft.edit", "report.authorize"],
    } }));
    await page.route("**/api/health/ready", route => route.fulfill({
      json: { database: "ready", persistent_api_storage: "postgresql" },
    }));
    await page.route("**/api/workspace/recent/**", route => route.fulfill({ status: 204 }));
    await page.route("**/api/persistent/**", route => {
      const path = new URL(route.request().url()).pathname;
      if (path.endsWith("/cases/" + caseId)) return route.fulfill({ json: {
        id: caseId, report_id: reportId, accession_number: "SYN-NOTIFY", assigned_pathologist_id: account, specimens: [],
      } });
      if (path.endsWith("/reports/" + reportId)) return route.fulfill({ json: {
        case_id: caseId, status: issued ? "amended" : `${kind}_in_progress`, has_authorized_snapshot: true,
        working_revision_active: !issued, can_edit: !issued, can_finalize: !issued,
        assigned_pathologist_id: account, current_issued_version_id: issued ? version : base,
      } });
      if (path.endsWith("/lease")) return route.fulfill({ json: { lease_id: caseId, expires_at: "2030-01-01T12:00:00Z" } });
      if (path.endsWith("/draft")) return route.fulfill({ json: { draft, revision: 3, templates: {}, revision_metadata: metadata } });
      if (path.endsWith("/issued-versions")) return route.fulfill({ json: [{ id: issued ? version : base, version_number: issued ? 2 : 1 }] });
      if (path.endsWith("/versions/" + base) || path.endsWith("/finalized")) return route.fulfill({ json: document });
      if (path.endsWith("/revision-followup")) return route.fulfill({ json: [{
        ...metadata, issued_version_id: issued ? version : null, version_number: issued ? 2 : null,
        notification_outstanding: issued, urgent_pending: impact === "urgent" && !issued,
        warning_outstanding: !warningDocumented, physician: "Dr Synthetic Referrer", service: "Synthetic service",
        attempts: [],
      }] });
      if (path.endsWith("/revision-notifications")) {
        expect(route.request().postDataJSON().notification_kind).toBe("error_warning");
        warningDocumented = true;
        return route.fulfill({ status: 204 });
      }
      if (path.endsWith("/finalize")) {
        if (!permitted) return route.fulfill({ status: 403, json: { detail: { code: "fresh_authentication_required" } } });
        issued = true;
        return route.fulfill({ json: document });
      }
      return route.fulfill({ status: 404 });
    });
    await page.goto("/reports/" + reportId);
    const authorize = page.getByRole("button", { name: `Authorize ${kind}` });
    const signing = page.getByRole("dialog", { name: `Authorize ${kind}` });
    const prompt = page.getByRole("dialog", { name: new RegExp(`${kind} successfully authorized`, "i") });
    await expect(authorize).toBeVisible();
    await expect(page.getByRole("button", { name: "Document notification", exact: true })).toHaveCount(0);
    if (impact === "urgent") {
      await page.getByRole("button", { name: "Record urgent safety communication" }).click();
      const safety = page.getByRole("dialog", { name: "Record urgent safety communication" });
      await expect(safety.getByLabel("Notification type")).toHaveCount(0);
      await safety.getByLabel("Communication method").selectOption("Telephone");
      await safety.getByLabel("Outcome").selectOption("successful");
      await safety.getByRole("button", { name: "Use suggested wording" }).click();
      await safety.getByRole("button", { name: "Record communication" }).click();
      await expect(safety).toContainText("Urgent safety communication documented.");
      await safety.getByRole("button", { name: "Close", exact: true }).last().click();
      await authorize.click();
      await signing.getByRole("button", { name: `Authorize ${kind}` }).click();
      await expect(signing.getByRole("link", { name: "Verify identity to continue" })).toBeVisible();
      await signing.getByRole("button", { name: "Cancel", exact: true }).click();
      await expect(prompt).toHaveCount(0);
      permitted = true;
    }
    await authorize.click();
    await signing.getByRole("button", { name: `Authorize ${kind}` }).click();
    if (impact === "urgent") {
      await expect(prompt).toContainText("Version 2");
      await expect(prompt).toContainText("Dr Synthetic Referrer");
      if (kind === "amendment") {
        await prompt.getByRole("button", { name: "Document notification" }).click();
        const notification = page.getByRole("dialog", { name: "Document notification" });
        await expect(notification).toContainText("Version 2");
        await expect(notification.getByLabel("Notification type")).toHaveCount(0);
        await notification.getByRole("button", { name: "Close", exact: true }).last().click();
      } else {
        await prompt.getByRole("button", { name: "Document later" }).click();
      }
    }
    await expect(page.getByText("Clinician notification outstanding — Version 2.")).toBeVisible();
    await expect(prompt).toHaveCount(0);
    await page.reload();
    await expect(page.getByText("Clinician notification outstanding — Version 2.")).toBeVisible();
    await expect(prompt).toHaveCount(0);
  });
}

test("the authorized preview pins its version and asks for review when it becomes superseded", async ({ page }) => {
  const version = "12000000-0000-4000-8000-000000000006";
  const replacement = "12000000-0000-4000-8000-000000000007";
  const document = {
    draft: { id: reportId, patient: { id: patient, identifiers: [], given_names: "Synthetic", family_name: "Patient",
      birth_date: null, administrative_gender: null },
      case: { id: caseId, accession_number: "SYN-REVISED", specimens: [] },
      sections: { diagnosis: "Synthetic original diagnosis", clinical_information: "", comments: "" },
      reporting_pathologist: "Synthetic Original signer",
      template_contributions: [] },
    version_id: version, version_number: 1, authorized_at: "2026-01-03T08:30:00Z",
    issued_at: "2026-01-03T08:30:01Z", letterhead: { name: "Synthetic Laboratory", address: [], timezone: "Europe/Berlin" },
  };
  let superseded = false;
  const communications: Record<string, unknown>[] = [];
  const requests: string[] = [];
  await page.addInitScript(() => { window.print = () => document.body.setAttribute("data-printed", "yes"); });
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: account, name: "Synthetic Pathologist", roles: ["Pathologist"], csrf: "fixture",
    permissions: ["patient.read", "case.read", "report.read", "draft.edit", "report.authorize"],
  } }));
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/workspace/recent/**", route => route.fulfill({ status: 204 }));
  await page.route("**/api/persistent/**", route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/cases/" + caseId)) return route.fulfill({ json: {
      id: caseId, report_id: reportId, accession_number: "SYN-REVISED", specimens: [],
    } });
    if (url.pathname.endsWith("/reports/" + reportId)) return route.fulfill({ json: {
      case_id: caseId, status: "finalized", can_edit: false, has_authorized_snapshot: true, can_start_revision: true,
      current_issued_version_id: superseded ? replacement : version,
    } });
    if (url.pathname.endsWith("/issued-versions")) return route.fulfill({ json: [{ id: version, version_number: 1 }] });
    if (url.pathname.endsWith("/revision-followup")) return route.fulfill({ json: [{
      revision_id: version, base_version_id: version, revision_type: "amendment", reason: "Synthetic correction",
      impact: "potential", issued_version_id: version, urgent_pending: false, notification_outstanding: !communications.length,
      version_number: 1, physician: "Dr Synthetic Referrer", organization: "Synthetic Hospital", timezone: "Europe/Berlin",
      attempts: communications.map(entry => ({ ...entry, recorded_by: "Synthetic Pathologist" })),
    }] });
    if (url.pathname.endsWith("/revision-notifications")) {
      communications.push(route.request().postDataJSON());
      return route.fulfill({ status: 204 });
    }
    if (url.pathname.endsWith("/finalized")) return route.fulfill({ json: document });
    if (url.pathname.endsWith("/versions/" + version)) {
      if (url.searchParams.get("intent") === "export") {
        requests.push(url.pathname);
        if (url.searchParams.get("expected_superseded") !== String(superseded))
          return route.fulfill({ status: 409, json: { detail: { code: "report_superseded_review_required" } } });
      }
      return route.fulfill({ json: { ...document, superseded } });
    }
    return route.fulfill({ status: 404 });
  });
  await page.goto("/reports/" + reportId);
  const more = page.getByRole("button", { name: "More report actions" });
  await more.click();
  await expect(page.getByRole("button", { name: "Amend report" })).toBeVisible();
  await expect(page.locator(".report-overflow:popover-open").locator("button:enabled, select:enabled").first()).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(more).toBeFocused();
  await more.click();
  await page.getByRole("button", { name: "Add addendum" }).click();
  await expect(page.getByLabel("Reason for addendum")).toBeVisible();
  await page.getByLabel("Suggested reason").selectOption("Additional immunohistochemical findings.");
  await expect(page.getByLabel("Reason for addendum")).toHaveValue("Additional immunohistochemical findings.");
  await expect(page.getByRole("button", { name: "Start addendum" })).toBeDisabled();
  await page.getByLabel("Reason for addendum").fill("Synthetic custom reason");
  await page.getByLabel("Suggested reason").selectOption("Additional special stain results.");
  await expect(page.getByLabel("Reason for addendum")).toHaveValue("Synthetic custom reason");
  await page.getByLabel("Clinical impact").selectOption("potential");
  await expect(page.getByRole("button", { name: "Start addendum" })).toBeEnabled();
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(page.getByText("Clinician notification outstanding — Version 1.")).toBeVisible();
  await page.getByRole("button", { name: "Document notification", exact: true }).click();
  const followup = page.getByRole("dialog", { name: "Document notification" });
  await expect(followup.getByLabel("Notification type")).toHaveCount(0);
  await expect(followup.getByLabel("Recipient")).toHaveValue("Dr Synthetic Referrer");
  await expect(followup.getByLabel("Service or organization")).toHaveValue("Synthetic Hospital");
  await followup.getByLabel("Communication method").selectOption("Other");
  await followup.getByLabel("Method details").fill("Synthetic direct handoff");
  await followup.getByRole("button", { name: "Use suggested wording" }).click();
  await expect(followup.getByRole("button", { name: "Record communication" })).toBeDisabled();
  await followup.getByLabel("Outcome").selectOption("successful");
  await followup.getByRole("button", { name: "Record communication" }).click();
  await expect(followup).toContainText("Recorded by Synthetic Pathologist");
  await expect(followup).not.toContainText("Notification of the issued revision is outstanding.");
  expect(communications[0].method).toBe("Synthetic direct handoff");
  expect(communications[0].notification_kind).toBe("issued_revision");
  await followup.getByRole("button", { name: "Close", exact: true }).last().click();
  await expect(page.getByText("Clinician notification outstanding — Version 1.")).toHaveCount(0);
  await more.click();
  await page.getByRole("button", { name: "Amend report" }).click();
  await page.getByLabel("Reason category").selectOption("documentation");
  await page.getByLabel("Suggested reason").selectOption("Transcription error corrected.");
  await expect(page.getByLabel("Reason for amendment")).toHaveValue("Transcription error corrected.");
  await page.getByLabel("Reason category").selectOption("diagnostic");
  await expect(page.getByLabel("Reason for amendment")).toHaveValue("Transcription error corrected.");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await page.setViewportSize({ width: 410, height: 900 });
  const heading = page.getByRole("heading", { name: "Report editor", exact: true });
  const previewButton = page.getByRole("button", { name: "Preview report" });
  expect((await previewButton.boundingBox())!.y).toBeGreaterThan((await heading.boundingBox())!.y);
  await page.getByRole("button", { name: "Preview report" }).click();
  const preview = page.getByRole("dialog", { name: "Report preview" });
  await expect(preview).toContainText("Synthetic Original signer");
  await expect(preview).not.toContainText("NON-FINAL");
  superseded = true;
  await preview.getByRole("button", { name: "Print / Save PDF" }).click();
  await expect(preview).toContainText("SUPERSEDED VERSION");
  await expect(page.locator("body")).not.toHaveAttribute("data-printed", "yes");
  await preview.getByRole("button", { name: "Print / Save PDF" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-printed", "yes");
  expect(requests).toEqual(Array(2).fill("/api/persistent/reports/" + reportId + "/versions/" + version));
});

test("the account directory is reachable without clinical access and denies an unprivileged user", async ({ page }, testInfo) => {
  let allowed = true;
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: account, name: "Synthetic administrator", roles: ["Administrator"], csrf: "fixture",
    permissions: allowed ? ["account.directory", "audit.administrative"] : [],
  } }));
  await page.route("**/api/administration/users?*", route => {
    const query = new URL(route.request().url()).searchParams;
    return route.fulfill({ json: query.has("name") ? [] : [{
      id: pathologist, first_name: "Synthetic", last_name: "Pathologist", active: true, roles: ["Pathologist"],
    }] });
  });
  await page.route("**/api/audit/administrative?*", route => route.fulfill({ json: {
    events: [{ id: "system-audit", action: "account.mfa_reset", occurred_at: "2026-03-01T10:00:00Z",
      actor_display_name: "System", details: { reason: "Synthetic recovery" } }],
    timezone: "Europe/Berlin", next_cursor: null,
  } }));
  await page.goto("/administration");
  await expect(page.getByRole("heading", { name: "User accounts" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Synthetic Pathologist" })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  await expect(nav.getByRole("link")).toHaveCount(1);
  await expect(nav.getByRole("link", { name: "Administration" })).toHaveAttribute("aria-current", "page");
  await page.screenshot({ path: testInfo.outputPath("administration.png") });
  await page.getByRole("button", { name: "Audit log" }).click();
  const audit = page.getByRole("dialog", { name: "Audit log" });
  await expect(audit.getByRole("heading", { name: "MFA reset" })).toBeVisible();
  await expect(audit).toContainText("Synthetic recovery");
  await expect(audit.getByRole("button", { name: "Issued versions" })).toHaveCount(0);
  await audit.getByRole("button", { name: "Close dialog" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Abc");
  await page.getByRole("button", { name: "Search accounts" }).click();
  await expect(page.getByText("No matching accounts.")).toBeVisible();
  allowed = false;
  await page.reload();
  await expect(page.getByText("You do not have permission to access Administration.")).toBeVisible();
  await expect(nav.getByRole("link")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Audit log" })).toHaveCount(0);
});

test("an administrator can prepare a local invitation and the recipient can activate it", async ({ page }) => {
  const activationCode = "a".repeat(43);
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", { value: {
      writeText: async (value: string) => { document.body.dataset.clipboard = value; },
    } });
    const getter = Object.getOwnPropertyDescriptor(HTMLIFrameElement.prototype, "contentWindow")!.get!;
    Object.defineProperty(HTMLIFrameElement.prototype, "contentWindow", { get() {
      const current = getter.call(this) as Window;
      if (current) current.print = () => { document.body.dataset.invitationPrint = "requested"; };
      return current;
    } });
  });
  let verified = false;
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: account, name: "Synthetic administrator", roles: ["Administrator"], csrf: "fixture",
    permissions: ["account.directory", "account.manage"], workspace_preferences: true,
  } }));
  await page.route("**/api/workspace/preferences", route => route.fulfill({ json: {
    appearance: "hematoxylin-dark", reading_size: "comfortable",
  } }));
  await page.route("**/api/administration/users?*", route => route.fulfill({ json: [] }));
  await page.route("**/api/persistent/organizations?*", route => route.fulfill({ json: [] }));
  await page.route("**/api/administration/invitations", route => {
    expect(route.request().postDataJSON()).toMatchObject({
      first_name: "Synthetic", last_name: "Invite", roles: ["Pathologist"],
    });
    expect(route.request().headers()["x-pathodesk-csrf"]).toBe("fixture");
    if (!verified) return route.fulfill({ status: 403, json: { detail: { code: "fresh_authentication_required" } } });
    return route.fulfill({ json: {
      activation_code: activationCode, username: "synthetic-invite", expires_at: "2030-01-01T12:00:00Z",
      recipient: "Synthetic Invite", roles: ["Pathologist"], activation_url: new URL("/activate", route.request().url()).href,
    } });
  });
  await page.goto("/administration");
  await expect(page.locator("html")).toHaveAttribute("data-appearance", "hematoxylin-dark");
  await page.getByRole("button", { name: "Invite user" }).click();
  const invite = page.getByRole("dialog", { name: "Invite user" });
  await expect(invite.getByRole("checkbox", { name: "Administrator" })).toHaveCount(0);
  await invite.getByLabel("First name").fill("Synthetic");
  await invite.getByLabel("Last name").fill("Invite");
  await invite.getByLabel("Email").fill("invite@example.invalid");
  await invite.getByLabel("Pathologist").check();
  await invite.getByRole("button", { name: "Create invitation" }).click();
  await expect(invite.getByRole("link", { name: "Verify identity to continue" }))
    .toHaveAttribute("href", "/api/auth/login?step_up=true");
  await expect(invite.getByLabel("First name")).toHaveValue("Synthetic");
  await expect(invite.getByLabel("Pathologist")).toBeChecked();
  verified = true;
  await invite.getByRole("button", { name: "Create invitation" }).click();
  await expect(invite.getByLabel("Activation code")).toHaveValue(activationCode);
  await invite.getByRole("button", { name: "Copy username", exact: true }).click();
  await expect(page.locator("body")).toHaveAttribute("data-clipboard", "synthetic-invite");
  await invite.getByRole("button", { name: "Copy activation code" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-clipboard", activationCode);
  await invite.getByRole("button", { name: "Copy invitation", exact: true }).click();
  await expect(page.locator("body")).toHaveAttribute("data-clipboard", /Assigned roles: Pathologist/);
  await invite.getByRole("button", { name: "Print / Save invitation as PDF" }).click();
  await expect(page.frameLocator('iframe[title="Printable PathoDesk invitation"]').getByText("Recipient: Synthetic Invite")).toHaveCount(1);
  const printedLogo = page.frameLocator('iframe[title="Printable PathoDesk invitation"]').getByRole("img", { name: "PathoDesk" });
  await expect(printedLogo).toHaveAttribute("src", /\/brand\/pathodesk-horizontal\.svg$/);
  expect(await printedLogo.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  await expect(page.locator("body")).toHaveAttribute("data-invitation-print", "requested");
  await invite.getByRole("button", { name: "Done" }).click();

  await page.route("**/api/administration/activate", route => {
    expect(route.request().postDataJSON()).toEqual({ token: activationCode, password: "Synthetic-only-fixture!" });
    return route.fulfill({ status: 204 });
  });
  await page.goto("/activate");
  await page.getByLabel("Activation code").fill(activationCode);
  await page.getByLabel("New password", { exact: true }).fill("Synthetic-only-fixture!");
  await page.getByLabel("Repeat new password", { exact: true }).fill("Synthetic-only-fixture!");
  await page.getByRole("button", { name: "Activate account" }).click();
  await expect(page.getByRole("link", { name: "Continue to sign in" })).toBeVisible();
});

test("accessioning prepares and assigns a case without opening the draft editor", async ({ page }) => {
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: account, name: "Synthetic accessioner", roles: ["Accessioning Staff"], csrf: "fixture",
    permissions: ["patient.read", "patient.register", "patient.correct", "case.read", "case.register", "case.prepare", "case.assign"],
  } }));
  await page.route("**/api/health/ready", route => route.fulfill({ json: { database: "ready", persistent_api_storage: "postgresql" } }));
  const record = { id: caseId, report_id: reportId, accession_number: "SYN-001", created_at: "2025-01-03",
    date_received: "2025-01-02", assigned_pathologist_id: null as string | null,
    assigned_pathologist_name: null as string | null, specimens: [] as { id: string; specimen_name: string }[] };
  const entry = { id: patient, first_name: "Synthetic", last_name: "Patient", birth_date: "1980-01-01", identifiers: [] };
  let created = false;
  await page.route("**/api/persistent/**", route => {
    const path = new URL(route.request().url()).pathname;
    const method = route.request().method();
    if (path.endsWith("/organizations")) return route.fulfill({ json: [] });
    if (path.endsWith("/pathologists")) return route.fulfill({ json: [{ id: pathologist, name: "Synthetic pathologist" }] });
    if (path.endsWith("/patients")) return route.fulfill({ json: [entry] });
    if (path.endsWith("/patients/" + patient)) return route.fulfill({ json: entry });
    if (path.endsWith(patient + "/cases")) {
      if (method === "POST") {
        expect(route.request().postDataJSON()).toMatchObject({ clinical_information: "Synthetic referral." });
        created = true;
        return route.fulfill({ status: 201, json: record });
      }
      return route.fulfill({ json: created ? [record] : [] });
    }
    if (path.endsWith(caseId + "/specimens")) {
      expect(route.request().postDataJSON()).toMatchObject({ specimen_name: "Synthetic biopsy" });
      record.specimens.push({ id: "synthetic-specimen", specimen_name: "Synthetic biopsy" });
      return route.fulfill({ status: 201, json: record.specimens[0] });
    }
    if (path.endsWith(caseId + "/assignment")) {
      expect(route.request().postDataJSON()).toEqual({
        expected_pathologist_id: null, pathologist_id: pathologist, reason: "",
      });
      record.assigned_pathologist_id = pathologist;
      record.assigned_pathologist_name = "Synthetic pathologist";
      return route.fulfill({ json: record });
    }
    if (path.endsWith("/cases/" + caseId)) return route.fulfill({ json: record });
    return route.fulfill({ status: 403, json: { detail: { code: "permission_denied" } } });
  });

  await page.goto("/patients");
  await page.getByRole("button", { name: "Synthetic Patient", exact: true }).click();
  await page.getByRole("region", { name: "Patient details" }).getByRole("button", { name: "New case" }).click();
  const registration = page.getByRole("dialog", { name: "New case" });
  await registration.getByLabel("Date received").fill("2025-01-02");
  await registration.getByLabel("Supplied clinical information").fill("Synthetic referral.");
  await registration.getByRole("button", { name: "Create", exact: true }).click();
  const prepared = page.getByRole("dialog", { name: "Prepare case" });
  await expect(prepared).toBeVisible();
  await expect(prepared.getByRole("status").filter({ hasText: "Case created successfully." })).toBeVisible();
  await expect(registration).toBeHidden();
  await prepared.getByRole("button", { name: "Register specimen" }).click();
  const specimen = page.getByRole("dialog", { name: "Register specimen" });
  await specimen.getByRole("combobox", { name: "Specimen name" }).fill("Synthetic biopsy");
  await specimen.getByRole("button", { name: "Register specimen" }).click();
  await expect(prepared.getByText("Synthetic biopsy", { exact: true })).toBeVisible();
  await prepared.getByRole("button", { name: "Case assignment" }).click();
  const assignment = page.getByRole("dialog", { name: "Case assignment" });
  await assignment.getByLabel("Assigned pathologist").selectOption({ label: "Synthetic pathologist" });
  await expect(assignment.getByLabel("Reason")).toHaveCount(0);
  await assignment.getByRole("button", { name: "Save assignment" }).click();
  await expect(prepared.getByText("Synthetic pathologist", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Report editor" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Templates" })).toHaveCount(0);
});

test("external access opens the issued list without patient search or draft actions", async ({ page }) => {
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: account, name: "Synthetic external clinician", roles: ["External Clinician"], csrf: "fixture",
    permissions: ["issued.read"],
  } }));
  await page.route("**/api/persistent/issued-reports**", route => route.fulfill({ json: [] }));
  await page.goto("/patients");
  await expect(page.getByRole("heading", { name: "Issued reports" })).toBeVisible();
  await expect(page.getByText("No authorized issued reports.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Patients", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "New case" })).toHaveCount(0);
});

test("an eligible pathologist can claim an empty case without a premature editing lease", async ({ page }) => {
  let assigned = false;
  let leases = 0;
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: account, name: "Synthetic pathologist", roles: ["Pathologist"], csrf: "fixture",
    permissions: ["patient.read", "case.read", "report.read", "draft.edit", "case.handover"],
  } }));
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/persistent/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/assignment")) {
      expect(request.postDataJSON()).toEqual({ expected_pathologist_id: null, pathologist_id: account });
      assigned = true;
      return route.fulfill({ json: { assigned_pathologist_id: account, assigned_pathologist_name: "Synthetic pathologist" } });
    }
    if (path.endsWith("/lease")) {
      expect(assigned).toBe(true);
      leases++;
      return route.fulfill({ json: { lease_id: pathologist, expires_at: "2030-01-01T12:00:00Z" } });
    }
    if (path.endsWith("/draft") && request.method() === "POST") {
      return route.fulfill({ json: { revision: 1, templates: {}, draft: {
        id: reportId, patient: { id: patient, identifiers: [] },
        case: { id: caseId, accession_number: "SYN-CLAIM", specimens: [] },
        sections: {}, template_contributions: [],
      } } });
    }
    if (path.endsWith("/draft")) return route.fulfill({ status: 404, json: { detail: { code: "record_not_found" } } });
    if (path.endsWith("/reports/" + reportId)) return route.fulfill({ json: {
      case_id: caseId, status: "draft", can_edit: assigned, can_claim: !assigned,
      assigned_pathologist_id: assigned ? account : null,
    } });
    if (path.endsWith("/cases/" + caseId)) return route.fulfill({ json: {
      id: caseId, report_id: reportId, accession_number: "SYN-CLAIM", specimens: [],
      assigned_pathologist_id: assigned ? account : null,
      assigned_pathologist_name: assigned ? "Synthetic pathologist" : null,
    } });
    if (path.endsWith("/pathologists")) return route.fulfill({ json: [{ id: account, name: "Synthetic pathologist" }] });
    return route.fulfill({ status: 404 });
  });
  await page.route("**/api/workspace/recent/**", route => route.fulfill({ status: 204 }));
  await page.goto("/reports/" + reportId);
  await expect(page.getByRole("heading", { name: "Case overview" })).toBeVisible();
  await expect(page.getByText("No working draft has been created.")).toBeVisible();
  await expect(page.getByText("Unassigned", { exact: true })).toBeVisible();
  expect(leases).toBe(0);
  await page.getByRole("button", { name: "Claim case" }).click();
  await expect(page.getByRole("heading", { name: "Report editor" })).toBeVisible();
  await expect(page.getByText("Assigned to you (Synthetic pathologist)")).toBeVisible();
  await page.getByRole("button", { name: "Case assignment" }).click();
  await expect(page.getByLabel("Assigned pathologist")).toHaveValue(account);
  expect(leases).toBe(1);
});

test("the editor distinguishes unassigned, assigned elsewhere, and missing edit permission", async ({ page }) => {
  let assigned: string | null = null;
  let canEditDrafts = true;
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: account, name: "Synthetic pathologist", roles: ["Pathologist"], csrf: "fixture",
    permissions: ["patient.read", "case.read", "report.read", ...(canEditDrafts ? ["draft.edit", "case.handover"] : [])],
  } }));
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/persistent/**", route => {
    const path = new URL(route.request().url()).pathname;
    const assignment = { assigned_pathologist_id: assigned, assigned_pathologist_name: assigned ? "Synthetic Colleague" : null };
    if (path.endsWith("/cases/" + caseId)) return route.fulfill({ json: {
      id: caseId, report_id: reportId, accession_number: "SYN-READ-ONLY", specimens: [], ...assignment,
    } });
    if (path.endsWith("/reports/" + reportId)) return route.fulfill({ json: {
      case_id: caseId, status: "draft", can_edit: false, can_claim: canEditDrafts && !assigned, ...assignment,
    } });
    if (path.endsWith("/draft")) return route.fulfill({ json: { revision: 1, templates: {}, draft: {
      id: reportId, patient: { id: patient, identifiers: [] },
      case: { id: caseId, accession_number: "SYN-READ-ONLY", specimens: [] }, sections: {}, template_contributions: [],
    } } });
    return route.fulfill({ status: 404 });
  });
  await page.route("**/api/workspace/recent/**", route => route.fulfill({ status: 204 }));
  await page.goto("/reports/" + reportId);
  await expect(page.getByText("Read-only. This case is unassigned.", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Claim case" })).toBeVisible();
  assigned = pathologist;
  await page.reload();
  await expect(page.getByText("Read-only. Assigned to Synthetic Colleague.", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Claim case" })).toHaveCount(0);
  canEditDrafts = false;
  await page.reload();
  await expect(page.getByText("Read-only. Your permissions do not allow editing this report.", { exact: true })).toBeVisible();
});

test("collaborating on an assigned report confirms only once per tab and keeps assignment", async ({ page }) => {
  let leases = 0;
  let finalizations = 0;
  const version = "12000000-0000-4000-8000-000000000006";
  const syntheticText = "Long synthetic historical finding. ".repeat(30);
  const observedFilters: string[] = [];
  let exportedVersion: string | undefined;
  await page.addInitScript(() => { window.print = () => {}; });
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: account, name: "Synthetic editor", roles: ["Pathologist"], csrf: "fixture",
    permissions: ["patient.read", "case.read", "report.read", "draft.edit", "case.handover", "audit.clinical"],
  } }));
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/workspace/recent/**", route => route.fulfill({ status: 204 }));
  await page.route("**/api/audit/clinical?*", route => {
    const query = new URL(route.request().url()).searchParams;
    expect(query.get("report_id")).toBe(reportId);
    observedFilters.push(query.get("category") ?? "");
    const event = { occurred_at: "2026-02-01T10:00:00.123456Z", correlation_id: caseId,
      actor_display_name: "Synthetic previous editor", actor_name_source: "current_profile", accession_number: "SYN-COLLAB" };
    return route.fulfill({ json: { timezone: "Europe/Berlin", next_cursor: null, events: [
      { ...event, id: "event1", action: "draft.save", details: { changes: [
        { field: "diagnosis", previous: "Previous synthetic diagnosis", new: syntheticText },
      ] } },
      { ...event, id: "event2", action: "report.status_change", details: { status: "draft" } },
      ...(query.get("category") === "access" ? [
        { ...event, id: "machine", correlation_id: "machine", action: "fhir.exchange",
          actor_type: "integration", actor_display_name: "Synthetic gateway", actor_name_source: "recorded" },
        { ...event, id: "system", correlation_id: "system", action: "fhir.integration_manage", actor_type: "system" },
        { ...event, id: "unknown", correlation_id: "unknown", action: "report.access", actor_type: "legacy" },
      ] : []),
    ] } });
  });
  await page.route("**/api/persistent/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const assignment = { assigned_pathologist_id: pathologist, assigned_pathologist_name: "Synthetic Colleague" };
    if (path.endsWith("/cases/" + caseId)) return route.fulfill({ json: {
      id: caseId, report_id: reportId, accession_number: "SYN-COLLAB", specimens: [], ...assignment,
    } });
    if (path.endsWith("/reports/" + reportId)) return route.fulfill({ json: {
      case_id: caseId, status: "draft", can_edit: true, can_claim: false, can_finalize: true, can_manage_review: true,
      authorizer_name: "Synthetic editor", ...assignment,
    } });
    if (path.endsWith("/status")) {
      const body = request.postDataJSON();
      expect(body).toMatchObject({ revision: 1, lease_id: caseId });
      expect(["draft", "ready_for_review"]).toContain(body.status);
      return route.fulfill({ json: { report_status: body.status } });
    }
    if (path.endsWith("/lease")) {
      if (request.method() === "POST") leases++;
      return route.fulfill({ json: { lease_id: caseId, expires_at: "2030-01-01T12:00:00Z" } });
    }
    if (path.endsWith("/draft")) return route.fulfill({ json: { revision: 1, templates: {}, draft: {
      id: reportId, patient: { id: patient, identifiers: [] },
      case: { id: caseId, accession_number: "SYN-COLLAB", specimens: [] }, sections: {}, template_contributions: [],
    } } });
    if (path.endsWith("/issued-versions")) return route.fulfill({ json: [{
      id: version, version_number: 1, revision_type: "original", authorized_at: "2026-01-03T08:30:00Z",
      authorizer_name: "Synthetic historical signer", superseded: true, document_available: true,
    }] });
    if (path.endsWith("/versions/" + version)) {
      if (new URL(request.url()).searchParams.get("intent") === "export") exportedVersion = path.split("/").at(-1);
      return route.fulfill({ json: {
      draft: { id: reportId, patient: { id: patient, identifiers: [], given_names: "Synthetic", family_name: "Patient",
        birth_date: null, administrative_gender: null },
        case: { id: caseId, accession_number: "SYN-COLLAB", specimens: [] },
        sections: { diagnosis: "Synthetic historical diagnosis", clinical_information: "", comments: "" },
        reporting_pathologist: "Synthetic historical signer", template_contributions: [] },
      version_id: version, version_number: 1, superseded: true, authorized_at: "2026-01-03T08:30:00Z",
      issued_at: "2026-01-03T08:30:01Z", letterhead: { name: "Synthetic laboratory", timezone: "Europe/Berlin", address: [] },
      } });
    }
    if (path.endsWith("/finalize")) {
      finalizations++;
      expect(request.postDataJSON()).toEqual({ lease_id: caseId, revision: 1, confirmed: true });
      return route.fulfill({ status: 403, json: { detail: { code: "fresh_authentication_required" } } });
    }
    return route.fulfill({ status: 404 });
  });
  const prompt = page.getByRole("dialog", { name: "Case assigned to another pathologist" });
  await page.goto("/reports/" + reportId);
  await expect(prompt).toContainText("This case is assigned to Synthetic Colleague.");
  expect(leases).toBe(0);
  await prompt.getByRole("button", { name: "Open read-only" }).click();
  await expect(page.getByText("Read-only. You chose to open this report without editing.")).toBeVisible();
  await captureVisualBaseline(page, "assigned-report-read-only");
  await page.reload();
  await expect(page.getByText("Read-only. You chose to open this report without editing.")).toBeVisible();
  await expect(prompt).toBeHidden();
  await page.getByRole("button", { name: "Edit report", exact: true }).click();
  await prompt.getByRole("button", { name: "Edit report", exact: true }).click();
  await expect(page.getByLabel("Comments", { exact: true })).toBeEditable();
  const assignedValue = page.getByRole("region", { name: "Assignment" }).getByText("Assigned to Synthetic Colleague", { exact: true });
  await expect(assignedValue).toHaveCSS("font-size", "14px");
  await expect(page.getByRole("region", { name: "Patient information" }).locator("dd").first()).toHaveCSS("font-size", "14px");
  expect(leases).toBe(1);
  await page.reload();
  await expect(page.getByLabel("Comments", { exact: true })).toBeEditable();
  await expect(prompt).toBeHidden();
  const footer = page.locator("footer.report-action-footer");
  await footer.getByRole("button", { name: "Mark ready for review" }).click();
  await expect(page.locator(".report-editor-header")).toContainText("Ready for review");
  await footer.getByRole("button", { name: "Return to Draft" }).click();
  await expect(page.locator(".report-editor-header")).toContainText("Draft");
  await page.getByRole("button", { name: "Finalize & sign" }).click();
  const signing = page.getByRole("dialog", { name: "Finalize & sign" });
  await expect(signing).toContainText("Assigned pathologist: Synthetic Colleague");
  await expect(signing).toContainText("Authorizing pathologist: Synthetic editor");
  await captureVisualBaseline(page, "finalize-confirmation");
  await signing.getByRole("button", { name: "Cancel" }).click();
  expect(finalizations).toBe(0);
  await page.getByRole("button", { name: "Finalize & sign" }).click();
  await signing.getByRole("button", { name: "Finalize & sign" }).click();
  await expect.poll(() => finalizations).toBe(1);
  await signing.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByLabel("Comments", { exact: true })).toBeEditable();
  const leasesBeforeHistory = leases;
  await page.getByLabel("Comments", { exact: true }).fill("Unsaved synthetic comment");
  await page.getByRole("button", { name: "Show sidebar" }).click();
  await page.getByRole("button", { name: "History", exact: true }).click();
  const history = page.getByRole("dialog", { name: "Report history" });
  await expect(history).toContainText("Previous synthetic diagnosis");
  await captureVisualBaseline(page, "report-history-comparison");
  await expect(history).toContainText("11:00:00.123456");
  await history.getByText("Show full value").click();
  await expect(history.getByText(syntheticText.trim(), { exact: true })).toBeVisible();
  await history.getByRole("button", { name: "Show related events (1)" }).click();
  await expect(history.getByRole("button", { name: /Returned to Draft/ })).toBeVisible();
  await expect(history).toContainText("Synthetic previous editor");
  await history.getByLabel("Activity filter").selectOption("access");
  await expect(history).toContainText("Machine integration · Synthetic gateway");
  await expect(history).toContainText("System");
  await expect(history).toContainText("Attribution unavailable");
  await history.getByLabel("Activity filter").selectOption("clinical");
  await expect.poll(() => observedFilters.at(-1)).toBe("clinical");
  await page.setViewportSize({ width: 390, height: 900 });
  expect(await history.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
  await history.getByRole("button", { name: "Issued versions" }).click();
  await expect(history).toContainText("Synthetic historical signer");
  await history.getByRole("button", { name: "Open report" }).click();
  const preview = page.getByRole("dialog", { name: "Report preview" });
  await expect(preview).toContainText("Synthetic historical diagnosis");
  await expect(preview).toContainText("SUPERSEDED VERSION");
  await captureVisualBaseline(page, "historical-issued-preview");
  await preview.getByRole("button", { name: "Print / Save PDF" }).click();
  await expect.poll(() => exportedVersion).toBe(version);
  await preview.getByRole("button", { name: "Back to report" }).click();
  await expect(history.getByRole("button", { name: "Open report" })).toBeVisible();
  await history.getByRole("button", { name: "Close dialog" }).click();
  await expect(page.locator(".application-shell")).toHaveAttribute("data-sidebar", "compact");
  await expect(page.getByLabel("Comments", { exact: true })).toHaveValue("Unsaved synthetic comment");
  expect(leases).toBe(leasesBeforeHistory);
});
