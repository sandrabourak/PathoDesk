import { expect, test } from "@playwright/test";

test("four appearances and system mode preserve the active draft and white document", async ({ page }, testInfo) => {
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  const gross = page.getByLabel("Gross description", { exact: true });
  await gross.fill("Synthetic gross text kept across appearance changes.");
  const originalField = await gross.elementHandle();
  await page.getByRole("button", { name: "Show sidebar" }).click();
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const settings = page.getByRole("dialog", { name: "Settings" });
  for (const [label, value, background, scheme] of [
    ["Hematoxylin Light", "hematoxylin-light", "rgb(255, 255, 255)", "light"],
    ["Hematoxylin Dark", "hematoxylin-dark", "rgb(22, 28, 40)", "dark"],
    ["Eosin Light", "eosin-light", "rgb(255, 255, 255)", "light"],
    ["Eosin Dark", "eosin-dark", "rgb(32, 33, 36)", "dark"],
  ] as const) {
    await settings.getByRole("radio", { name: label }).check();
    await expect(page.locator("html")).toHaveAttribute("data-appearance", value);
    await expect(page.locator("html")).toHaveCSS("background-color", background);
    await expect(page.locator("html")).toHaveCSS("color-scheme", scheme);
    await page.evaluate(async () => { await document.fonts.ready; });
    await page.screenshot({ path: testInfo.outputPath(`${value}-settings.png`), animations: "disabled" });
  }
  const follow = settings.getByRole("checkbox", { name: "Follow system light or dark appearance" });
  let clinicalRequests = 0;
  page.on("request", request => {
    if (/\/api\/(?:reports|persistent|templates|patients)(?:\/|\?|$)/.test(request.url())) clinicalRequests++;
  });
  await page.emulateMedia({ colorScheme: "light" });
  await expect(page.locator("html")).toHaveAttribute("data-appearance", "eosin-dark");
  await follow.check();
  await expect(page.locator("html")).toHaveAttribute("data-appearance", "eosin-light");
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(page.locator("html")).toHaveAttribute("data-appearance", "eosin-dark");
  await settings.getByRole("radio", { name: "Hematoxylin Light" }).check();
  await follow.check();
  await expect(page.locator("html")).toHaveAttribute("data-appearance", "hematoxylin-dark");
  await page.emulateMedia({ colorScheme: "light" });
  await expect(page.locator("html")).toHaveAttribute("data-appearance", "hematoxylin-light");
  await settings.getByRole("radio", { name: "Eosin Dark" }).check();
  await settings.getByLabel("Report reading size").selectOption("extra-large");
  await settings.getByRole("button", { name: "Done" }).click();
  await expect(gross).toHaveValue("Synthetic gross text kept across appearance changes.");
  expect(await originalField?.evaluate(el => el.isConnected)).toBe(true);
  expect(clinicalRequests).toBe(0);
  await expect(gross).toHaveCSS("font-size", "22px");
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await expect(page.getByRole("combobox", { name: "Specimen name" })).toHaveCSS("font-size", "19px");
  await page.screenshot({ path: testInfo.outputPath("eosin-dark-extra-large-editor.png"), animations: "disabled" });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Open templates for Gross description" }).click();
  const template = page.getByRole("dialog", { name: "Gross description template" });
  await expect(template).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("eosin-dark-narrow-template.png"), animations: "disabled" });
  await template.getByRole("button", { name: "Cancel", exact: true }).click();
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.getByRole("button", { name: "Preview report" }).click();
  const document = page.getByRole("dialog", { name: "Report preview" }).locator(".report-preview");
  await expect(document).toHaveCSS("background-color", "rgb(255, 255, 255)");
  await expect(document).toHaveCSS("color", "rgb(0, 0, 0)");
  await expect(document).toHaveCSS("font-size", "14.6667px");
  await expect(document).toHaveCSS("color-scheme", "light");
  await page.screenshot({ path: testInfo.outputPath("eosin-dark-document.png"), animations: "disabled" });
});

test("dark appearance keeps patient search and form validation visible", async ({ page }, testInfo) => {
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByRole("radio", { name: "Hematoxylin Dark" }).check();
  await page.getByRole("button", { name: "Done" }).click();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Patients" }).click();
  await expect(page.getByLabel("Search patients")).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("hematoxylin-dark-patients.png"), animations: "disabled" });
  await page.getByRole("button", { name: "Register new patient", exact: true }).click();
  const registration = page.getByRole("dialog", { name: "Register patient" });
  await registration.getByRole("button", { name: "Register patient", exact: true }).click();
  await expect(registration.locator("[aria-invalid=true]").first()).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("hematoxylin-dark-validation.png"), animations: "disabled" });
});

test("account preferences isolate users, serialize writes and retry failures", async ({ page }) => {
  let account = "one";
  const saved: Record<string, { appearance: string; reading_size: string }> = {
    one: { appearance: "hematoxylin-dark", reading_size: "comfortable" },
    two: { appearance: "eosin-light", reading_size: "large" },
  };
  const writes: unknown[] = [];
  let reject = false;
  let release: (() => void) | undefined;
  await page.addInitScript(() => {
    Object.defineProperty(window, "localStorage", { get() { throw new Error("storage blocked"); } });
  });
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: account, name: "Synthetic " + account, csrf: "fixture", roles: ["Pathologist"], workspace_preferences: true,
  } }));
  await page.route("**/api/workspace/preferences", async route => {
    const identity = route.request().headers()["x-pathodesk-user"];
    if (route.request().method() === "GET") return route.fulfill({ json: saved[identity] });
    const patch = route.request().postDataJSON();
    writes.push(patch);
    if (reject) return route.fulfill({ status: 503, json: {} });
    if (writes.length === 2) await new Promise<void>(resolve => { release = resolve; });
    Object.assign(saved[identity], patch);
    await route.fulfill({ json: saved[identity] });
  });
  await page.goto("/?storage=temporary");
  await expect(page.locator("html")).toHaveAttribute("data-appearance", "hematoxylin-dark");
  const open = () => page.getByRole("button", { name: "Settings", exact: true }).click();
  await open();
  const dialog = page.getByRole("dialog", { name: "Settings" });
  reject = true;
  await dialog.getByRole("radio", { name: "Eosin Dark" }).check();
  await expect(dialog.getByRole("alert")).toContainText("could not be saved");
  await expect(page.locator("html")).toHaveAttribute("data-appearance", "eosin-dark");
  reject = false;
  await dialog.getByRole("button", { name: "Retry saving preferences" }).click();
  await expect.poll(() => Boolean(release)).toBe(true);
  await dialog.getByRole("radio", { name: "Hematoxylin Light" }).check();
  await dialog.getByLabel("Report reading size").selectOption("extra-large");
  expect(writes).toHaveLength(2);
  release?.();
  await expect.poll(() => saved.one).toEqual({ appearance: "hematoxylin-light", reading_size: "extra-large" });
  await expect(dialog.getByRole("status")).toHaveCount(0);
  await expect(page.locator("html")).toHaveAttribute("data-appearance", "hematoxylin-light");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-report-reading-size", "extra-large");
  account = "two";
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.locator("html")).toHaveAttribute("data-appearance", "eosin-light");
  await expect(page.locator("html")).toHaveAttribute("data-report-reading-size", "large");
});
