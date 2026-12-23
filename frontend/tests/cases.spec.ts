import { expect, test, type Page } from "@playwright/test";

const sample = (i: number) => ({
  id: String(i), patient_id: "10000000-0000-4000-8000-000000000091",
  report_id: "10000000-0000-4000-8000-000000000092", accession: "SYN-" + i,
  first_name: "Synthetic", middle_names: null, last_name: "Example", received: "2026-01-02",
  materials: ["Colon biopsy", "Gallbladder"], specimen_count: 2,
  assigned_pathologist_id: null, pathologist: null, status: "ready_for_review",
});

async function ready(page: Page) {
  await page.route("**/api/health/ready", route => route.fulfill({
    json: { database: "ready", persistent_api_storage: "postgresql" },
  }));
  await page.route("**/api/persistent/case-registry/options", route =>
    route.fulfill({ json: [{ id: "Gallbladder", name: "Gallbladder" }] }));
}

test("Cases query, material disclosure, filters, sorting and new patient flow", async ({ page }) => {
  await ready(page);
  const calls: object[] = [];
  await page.route("**/api/persistent/patients?*", route => route.fulfill({ json: [] }));
  await page.route("**/api/persistent/case-registry/search", route => {
    calls.push(route.request().postDataJSON());
    return route.fulfill({ json: { rows: [sample(0)], cursor: null } });
  });
  await page.goto("/reports");
  await expect(page.getByRole("link", { name: "Cases" })).toHaveAttribute("href", "/cases");
  await expect(page.getByRole("columnheader", { name: "Date received" })).toHaveAttribute("aria-sort", "descending");
  expect(calls.at(-1)).toMatchObject({ sort: "received", descending: true });
  await expect(page.getByText("Start a pathology report")).toBeHidden();
  await page.locator("summary").press("Enter");
  await expect(page.locator("details")).toContainText("Gallbladder");
  await expect(page.getByRole("link", { name: "Synthetic Example" })).toHaveAttribute("href", /patients\//);
  await page.getByRole("button", { name: "Unassigned" }).click();
  const search = page.getByPlaceholder("Search cases...");
  await search.pressSequentially("colon");
  await expect.poll(() => calls.at(-1)).toMatchObject({ search: "colon", view: "unassigned" });
  expect(calls.filter(item => (item as {search: string}).search)).toHaveLength(1);
  await page.getByRole("button", { name: "Filters", exact: true }).click();
  await page.getByLabel("Ready for review").check();
  await page.getByRole("combobox", { name: "Add material" }).fill("Gall");
  await page.getByRole("option", { name: "Gallbladder" }).click();
  await page.getByRole("button", { name: "Filters (2)" }).click();
  await expect.poll(() => calls.at(-1)).toMatchObject({ materials: ["Gallbladder"], statuses: ["ready_for_review"] });
  await page.getByRole("button", { name: "Remove Gallbladder" }).click();
  await page.getByRole("button", { name: "Patient", exact: true }).press("Enter");
  await page.getByRole("button", { name: "Clear all filters" }).click();
  await expect.poll(() => calls.at(-1)).toMatchObject({
    search: "colon", view: "unassigned", sort: "patient", descending: false, materials: [], statuses: [],
  });
  await page.getByRole("button", { name: "Clear search" }).click();
  const create = page.getByRole("button", { name: "New case" });
  await create.click();
  await page.getByRole("dialog").press("Escape");
  await expect(create).toBeFocused();
  await create.click();
  await page.getByRole("button", { name: "Register new patient" }).click();
  await expect(page.getByRole("dialog", { name: "Register patient" })).toBeVisible();
});

test("continuous loading retries without duplicates, preserves keyboard links and fits all sizes", async ({ page }) => {
  await ready(page);
  let attempts = 0;
  await page.route("**/api/persistent/case-registry/search", route => {
    if (!route.request().postDataJSON().cursor) return route.fulfill({ json: {
      rows: Array.from({ length: 50 }, (_, i) => sample(i)), cursor: "next",
    } });
    if (++attempts === 1) return route.fulfill({ status: 503, json: {} });
    return route.fulfill({ json: { rows: [sample(49), sample(50)], cursor: null } });
  });
  await page.goto("/cases");
  const rows = page.locator("tbody tr");
  await expect(rows).toHaveCount(50);
  for (const theme of ["hematoxylin-light", "hematoxylin-dark", "eosin-light", "eosin-dark"]) {
    for (const [i, size] of ["compact", "comfortable", "large", "extra-large"].entries()) {
      await page.setViewportSize({ width: [1920, 1366, 1024, 960][i], height: 768 });
      expect(await page.evaluate(([theme, size]) => {
        document.documentElement.dataset.appearance = theme;
        document.documentElement.dataset.reportReadingSize = size;
        return document.documentElement.scrollWidth <= innerWidth &&
          document.querySelector(".shell-workspace")!.scrollWidth <= document.querySelector(".shell-workspace")!.clientWidth;
      }, [theme, size])).toBeTruthy();
    }
  }
  await rows.last().scrollIntoViewIfNeeded();
  await expect(page.getByRole("alert")).toContainText("could not be retrieved");
  await expect(rows).toHaveCount(50);
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(rows).toHaveCount(51);
  await expect(page.getByText(/End of results/)).toBeVisible();
  expect(attempts).toEqual(2);
  await expect(page.locator("thead")).toBeInViewport();
});

test("rapid replacement, permission loss and bounded extended scrolling", async ({ page }) => {
  await ready(page);
  let release = () => {};
  const wait = new Promise<void>(resolve => { release = resolve; });
  let calls = 0;
  await page.route("**/api/persistent/case-registry/search", async route => {
    const { cursor, search } = route.request().postDataJSON();
    if (search === "slow") await wait;
    if (search === "denied") return route.fulfill({ status: 403, json: { detail: "permission_denied" } });
    const first = Number(cursor ?? 0);
    calls++;
    return route.fulfill({ json: {
      rows: Array.from({ length: 50 }, (_, i) => sample(search ? -1 : first + i)),
      cursor: first < 4950 ? String(first + 50) : null,
    } });
  });
  const start = Date.now();
  await page.goto("/cases");
  const rows = page.locator("tbody tr");
  await expect(rows).toHaveCount(50);
  const cdp = await page.context().newCDPSession(page);
  const heap = async () => {
    await cdp.send("HeapProfiler.collectGarbage");
    return (await cdp.send("Runtime.getHeapUsage")).usedSize;
  };
  console.log("First 50 including boot (ms), JS bytes", Date.now() - start, await heap());
  for (let i = 1; i < 22; i++) {
    await page.locator(".shell-workspace").evaluate(el => { el.scrollTop = el.scrollHeight; });
    await expect(rows.last()).toContainText("SYN-" + (50 * i + 49));
    if (i === 9 || i === 21) console.log("Rows traversed, JS bytes", 50 * (i + 1), await heap());
  }
  expect(calls).toBe(22);
  await expect(rows).toHaveCount(500);
  await page.locator(".shell-workspace").evaluate(el => { el.scrollTop = 0; });
  await expect(rows.first()).toContainText("SYN-550");
  const input = page.getByPlaceholder("Search cases...");
  const pending = page.waitForRequest(request => request.postDataJSON()?.search === "slow");
  await input.fill("slow");
  await pending;
  await input.fill("denied");
  await input.press("Enter");
  await expect(page.getByRole("alert")).toContainText("access denied");
  release();
  await expect(rows).toHaveCount(0);
});

test("personal assignment, authorized history and isolated patient navigation", async ({ page }) => {
  await ready(page);
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: "12000000-0000-4000-8000-000000000001", name: "Synthetic", roles: ["Pathologist"], csrf: "fixture",
    permissions: ["patient.read", "case.read", "report.read"],
  } }));
  let recent = 0;
  let opens = 0;
  await page.route("**/api/workspace/recent**", route => {
    recent++;
    return route.fulfill({ json: [] });
  });
  const views: string[] = [];
  await page.route("**/api/persistent/**", route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("case-registry/search")) {
      views.push(route.request().postDataJSON().view);
      return route.fulfill({ json: { rows: [sample(5)], cursor: null } });
    }
    if (path.includes("/reports/")) opens++;
    if (path.endsWith("/cases")) return route.fulfill({ json: [] });
    return route.fulfill({ json: {
      id: sample(5).patient_id, first_name: "Synthetic", last_name: "Example", birth_date: "1980-01-02",
      identifiers: [{ system: "urn:synthetic", value: "LAB-000105-5" }], revision: 1,
    } });
  });
  await page.goto("/");
  await expect.poll(() => recent).toBe(1);
  await page.getByRole("link", { name: "Cases", exact: true }).click();
  await expect.poll(() => views).toEqual(["mine"]);
  await page.getByRole("button", { name: "All cases" }).click();
  await expect.poll(() => views).toEqual(["mine", "all"]);
  await page.getByRole("link", { name: "Synthetic Example" }).click();
  await expect(page).toHaveURL(/patients\//);
  expect(opens).toBe(0);
  expect(recent).toBe(1);
  await page.goBack();
  await expect(page.getByRole("button", { name: "All cases" })).toHaveAttribute("aria-pressed", "true");
});
