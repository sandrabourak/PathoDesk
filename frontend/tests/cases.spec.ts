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
  await page.route("**/api/persistent/case-registry/count", route => route.fulfill({ json: { count: 1 } }));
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
  await page.getByRole("combobox", { name: "Report status" }).click();
  await page.getByRole("option", { name: "Ready for review" }).click();
  await expect(page.getByRole("option", { name: "Ready for review" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Escape");
  await page.getByRole("combobox", { name: "Material" }).fill("Gall");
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
  let counts = 0;
  await page.route("**/api/persistent/case-registry/count", async route => {
    counts++;
    const { search } = route.request().postDataJSON();
    if (search === "slow") await wait;
    if (search === "denied") return route.fulfill({ status: 403, json: {} });
    return route.fulfill({ json: { count: search ? 123 : 5000 } });
  });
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
  await expect(page.locator(".registry-count")).toHaveText(`${(5000).toLocaleString()} cases`);
  expect(counts).toBe(1);
  await page.locator(".shell-workspace").evaluate(el => { el.scrollTop = 0; });
  await expect(rows.first()).toContainText("SYN-550");
  await page.getByRole("button", { name: "Patient", exact: true }).click();
  await expect.poll(() => calls).toBeGreaterThan(22);
  await expect(page.locator(".registry-count")).toHaveText(`${(5000).toLocaleString()} cases`);
  expect(counts).toBe(1);
  const input = page.getByPlaceholder("Search cases...");
  const pending = page.waitForRequest(request => request.url().endsWith("/count") && request.postDataJSON()?.search === "slow");
  await input.fill("slow");
  await pending;
  await input.fill("denied");
  await input.press("Enter");
  await expect(page.getByRole("alert")).toContainText("access denied");
  release();
  await expect(rows).toHaveCount(0);
  await expect(page.locator(".registry-count")).toHaveText("Case count unavailable.");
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

test("multi-select, internal clears, range bounds and anchored calendar", async ({ page }) => {
  await ready(page);
  await page.route("**/api/persistent/case-registry/options", route =>
    route.fulfill({ json: ["Colon biopsy", "Colon polyp"].map(name => ({ name, id: name })) }));
  await page.route("**/api/persistent/case-registry/search", route =>
    route.fulfill({ json: { rows: [sample(1)], cursor: null } }));
  await page.goto("/cases");
  await expect(page.locator(".registry-count")).toHaveText("1 case");
  await page.getByRole("button", { name: "Filters" }).click();
  const material = page.getByRole("combobox", { name: "Material" });
  await material.fill("colon");
  for (const name of ["Colon biopsy", "Colon polyp"]) await page.getByRole("option", { name }).click();
  await expect(material).toHaveValue("2 selected");
  await material.press("Escape");
  const status = page.getByRole("combobox", { name: "Report status" });
  await status.click();
  await expect(page.getByRole("option")).toHaveCount(10);
  for (const key of ["ArrowDown", "Enter", "ArrowDown", "Space"]) await status.press(key);
  await expect(status).toHaveValue("2 selected");
  await status.press("Escape");
  await page.getByRole("button", { name: "Clear material filter" }).click();
  await expect(status).toHaveValue("2 selected");
  await expect(material).toHaveAttribute("aria-expanded", "false");
  await page.getByRole("button", { name: "Clear Report status" }).click();
  await page.getByRole("radiogroup", { name: "Date received" }).getByText("Date range", { exact: true }).click();
  await expect(page.locator(".case-filters input[autocomplete=off]")).toHaveCount(5);
  const from = page.getByLabel("From", { exact: true });
  const until = page.getByLabel("Until", { exact: true });
  await from.fill("10.03.2026");
  await until.fill("20.03.2026");
  for (const [width, height] of [[2560, 1440], [1366, 768], [1280, 720], [1024, 576], [900, 480]]) {
    await page.setViewportSize({ width, height });
    if (width === 1024) await page.getByRole("button", { name: "Hide sidebar" }).click();
    if (width === 900) await page.getByRole("button", { name: "Show sidebar" }).click();
    await page.getByRole("button", { name: "Open From calendar" }).click();
    const modal = page.getByRole("dialog");
    await expect(modal.getByLabel("21.03.2026")).toBeDisabled();
    await expect(modal.getByLabel("20.03.2026")).toBeEnabled();
    const anchor = (await from.boundingBox())!;
    const box = (await modal.boundingBox())!;
    if (width === 2560) expect(box.y).toBeGreaterThan(anchor.y);
    expect(box.y + box.height).toBeLessThanOrEqual(height);
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(Math.abs(box.x - anchor.x)).toBeLessThan(2);
    expect(Math.min(Math.abs(box.y - anchor.y - anchor.height - 8),
      Math.abs(anchor.y - box.y - box.height - 8))).toBeLessThan(2);
    if (width === 2560) {
      // Resize around the actual anchor to require placement above the field.
      await page.setViewportSize({ width, height: Math.ceil(anchor.y + anchor.height + 60) });
      await expect.poll(async () => {
        const input = (await from.boundingBox())!;
        const popup = (await modal.boundingBox())!;
        return Math.abs(input.y - popup.y - popup.height - 8);
      }).toBeLessThan(2);
    }
    await page.keyboard.press("Escape");
  }
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.getByRole("button", { name: "Open Until calendar" }).click();
  const session = await page.context().newCDPSession(page);
  for (const scale of [1.25, 1.5, 1]) {
    await session.send("Emulation.setPageScaleFactor", { pageScaleFactor: scale });
    await expect.poll(() => page.getByRole("dialog").evaluate(dialog => {
      const box = dialog.getBoundingClientRect();
      const viewport = window.visualViewport!;
      return box.bottom <= viewport.offsetTop + viewport.height && box.right <= viewport.offsetLeft + viewport.width;
    })).toBe(true);
  }
  await expect(page.getByLabel("09.03.2026")).toBeDisabled();
  await page.keyboard.press("Escape");
  await until.fill("09.03.2026");
  await until.press("Tab");
  await expect(page.getByText("From must be on or before Until.")).toBeVisible();
  await expect(until).toHaveValue("09.03.2026");
  await page.getByRole("button", { name: "Clear From date" }).click();
  await expect(from).toHaveValue("");
  await expect(until).toHaveValue("09.03.2026");
});

test("Cases heading geometry and inline status contrast across appearances", async ({ page }) => {
  await ready(page);
  const codes = ["draft", "in_progress", "ready_for_review", "completed", "finalized", "amendment_in_progress",
    "amended", "addendum_in_progress", "appended", "cancelled"];
  await page.route("**/api/persistent/case-registry/search", route => route.fulfill({
    json: { rows: codes.map((status, i) => ({ ...sample(i), status })), cursor: null },
  }));
  await page.goto("/cases");
  await expect(page.locator(".inline-report-status svg")).toHaveCount(10);
  for (const link of await page.locator("tbody tr").first().locator("a").all()) {
    await expect(link).toHaveCSS("text-decoration-line", "none");
    await link.hover();
    await expect(link).toHaveCSS("text-decoration-line", "underline");
    await page.mouse.move(0, 0);
  }
  await page.getByRole("button", { name: "Filters" }).click();
  await page.getByRole("radiogroup", { name: "Date received" }).getByText("Date range", { exact: true }).click();
  const controls = page.locator(".case-filters input[autocomplete=off]");
  const positions = await controls.evaluateAll(inputs => inputs.map(input => input.getBoundingClientRect().top));
  expect(positions[0]).toBe(positions[1]);
  expect(positions[1]).toBe(positions[2]);
  expect(positions[3]).toBeGreaterThan(positions[2]);
  expect(positions[4]).toBe(positions[3]);
  await expect(page.getByRole("button", { name: "Clear all filters" })).toHaveCount(1);
  for (const [i, theme] of ["hematoxylin-light", "hematoxylin-dark", "eosin-light", "eosin-dark"].entries()) {
    await page.setViewportSize({ width: [1366, 1280, 1920, 2560][i], height: 768 });
    const metrics = await page.evaluate(({ theme, i }) => {
      document.documentElement.dataset.appearance = theme;
      document.documentElement.dataset.reportReadingSize = ["compact", "comfortable", "large", "extra-large"][i];
      const rect = (selector: string) => document.querySelector(selector)!.getBoundingClientRect();
      const heading = rect(".cases-heading");
      const view = rect(".case-controls");
      const action = rect(".cases-heading button");
      function luminance(rgb: string) {
        return rgb.match(/\d+/g)!.slice(0, 3).reduce((sum, channel, j) => {
          const c = Number(channel) / 255;
          return sum + [0.2126, 0.7152, 0.0722][j] * (c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4);
        }, .05);
      }
      const node = document.querySelector<HTMLElement>(".registry-count")!;
      const contrasts = ["--surface-workspace", "--table-stripe", "--selection-surface"].flatMap(token => {
        node.style.backgroundColor = "var(" + token + ")";
        const bg = luminance(getComputedStyle(node).backgroundColor);
        return Array.from(document.querySelectorAll(".inline-report-status"), el => {
          const ratio = luminance(getComputedStyle(el).color) / bg;
          return Math.max(ratio, 1 / ratio);
        });
      });
      node.style.backgroundColor = "";
      const filters = document.querySelector(".case-filters")!;
      const dateLabel = rect(".registry-date-heading > span");
      const dateMode = rect(".registry-date-mode");
      const dates = rect(".registry-date-filters > .calendar-field");
      return { contrast: Math.min(...contrasts), filtersFit: filters.scrollWidth <= filters.clientWidth,
        dateModeFits: dateLabel.right < dateMode.left && dateMode.bottom <= dates.top &&
          Math.abs(dateLabel.y + dateLabel.height / 2 - dateMode.y - dateMode.height / 2) < 1,
        gap: view.top - heading.bottom,
        center: Math.abs(action.top + action.height / 2 - heading.top - heading.height / 2),
        searchGap: rect("form.case-controls").top - view.bottom };
    }, { theme, i });
    expect(metrics.contrast, theme).toBeGreaterThanOrEqual(4.5);
    expect(metrics.filtersFit, theme).toBe(true);
    expect(metrics.dateModeFits, theme).toBe(true);
    expect(metrics.center).toBeLessThan(1);
    expect(metrics.gap).toBe(16);
    expect(metrics.searchGap).toBe(12);
  }
});

test("received-date modes preserve only effective criteria and enforce laboratory today", async ({ page }) => {
  await ready(page);
  await page.clock.setFixedTime(new Date("2026-03-21T02:00:00Z"));
  const queries: { start: string | null; end: string | null }[] = [];
  const counts: object[] = [];
  await page.route("**/api/persistent/case-registry/search", route => {
    queries.push(route.request().postDataJSON());
    return route.fulfill({ json: { rows: [sample(1)], cursor: null, laboratory_timezone: "America/Los_Angeles" } });
  });
  await page.route("**/api/persistent/case-registry/count", route => {
    counts.push(route.request().postDataJSON());
    return route.fulfill({ json: { count: 1 } });
  });
  await page.goto("/cases");
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await page.getByRole("button", { name: "Filters", exact: true }).click();
  const mode = page.getByRole("radiogroup", { name: "Date received" });
  const exactMode = mode.getByRole("radio", { name: "Exact date" });
  const rangeMode = mode.getByRole("radio", { name: "Date range" });
  const date = page.getByLabel("Date", { exact: true });
  const from = page.getByLabel("From", { exact: true });
  const until = page.getByLabel("Until", { exact: true });
  async function selectMode(name: string) {
    await mode.getByText(name, { exact: true }).click();
  }
  await expect(exactMode).toBeChecked();
  await page.getByRole("button", { name: "Open Date calendar" }).click();
  const calendar = page.getByRole("dialog");
  await expect(calendar.getByLabel("21.03.2026")).toBeDisabled();
  const today = calendar.getByLabel("20.03.2026");
  await expect(today).toBeFocused();
  await today.press("ArrowRight");
  await expect(today).toBeFocused();
  await today.press("Enter");
  await expect(date).toHaveValue("20.03.2026");
  await expect.poll(() => queries.at(-1)).toMatchObject({ start: "2026-03-20", end: "2026-03-20" });
  await expect(page.locator(".registry-count")).toHaveText("1 matching case");
  await expect(page.getByRole("button", { name: "Remove Date received: 20.03.2026" })).toBeVisible();

  await expect(exactMode).toBeVisible();
  await expect(rangeMode).toBeVisible();
  // Native radio arrows update selection and keep focus within the group.
  await exactMode.focus();
  await exactMode.press("ArrowRight");
  await expect(rangeMode).toBeFocused();
  await expect(rangeMode).toBeChecked();
  await expect(from).toHaveValue("20.03.2026");
  await expect(until).toHaveValue("20.03.2026");
  await page.getByRole("button", { name: "Filters (2)" }).click();
  await page.getByRole("button", { name: "Filters (2)" }).click();
  await expect(from).toHaveValue("20.03.2026");
  expect(counts).toHaveLength(2);
  expect(queries).toHaveLength(2);
  await rangeMode.focus();
  await rangeMode.press("ArrowLeft");
  await expect(exactMode).toBeFocused();
  await expect(exactMode).toBeChecked();
  await expect(date).toHaveValue("20.03.2026");
  await selectMode("Date range");
  await page.getByRole("button", { name: "Remove From 20.03.2026" }).click();
  await expect.poll(() => queries.at(-1)).toMatchObject({ start: null, end: "2026-03-20" });
  await selectMode("Exact date");
  await expect(date).toHaveValue("");
  await expect.poll(() => queries.at(-1)).toMatchObject({ start: null, end: null });

  await date.fill("21.03.2026");
  await date.press("Tab");
  await expect(page.getByText("Date received cannot be in the future.")).toBeVisible();
  await expect(date).toHaveValue("21.03.2026");
  expect(queries.find(query => query.start === "2026-03-21" || query.end === "2026-03-21")).toBeUndefined();
  await page.getByRole("button", { name: "Clear all filters" }).click();
  await expect(date).toHaveValue("");
  await selectMode("Date range");
  await from.fill("10.03.2026");
  await expect.poll(() => queries.at(-1)).toMatchObject({ start: "2026-03-10", end: null });
  await page.getByRole("button", { name: "Clear all filters" }).click();
  await expect(exactMode).toBeChecked();
  await expect(date).toHaveValue("");
  await expect(page.getByRole("button", { name: "Filters", exact: true })).toBeVisible();
});
