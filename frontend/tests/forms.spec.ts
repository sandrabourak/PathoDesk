import { expect, test, type Page } from "@playwright/test";

test.use({ launchOptions: { ignoreDefaultArgs: ["--hide-scrollbars"] } });

async function openForms(page: Page) {
  await page.goto("/component-playground");
  await page.getByRole("button", { name: "Form controls", exact: true }).click();
  return page.getByRole("region", { name: "Form controls and dialogs" });
}

test("forms validate at submission and use explicit searchable and select-only choices", async ({ page }, testInfo) => {
  const form = await openForms(page);
  const last = form.getByLabel("Last name", { exact: true });
  const service = form.getByLabel("Service");
  const search = form.getByRole("combobox", { name: "Referring institution" });
  await expect(last).not.toHaveAttribute("aria-invalid");
  await expect(service).toHaveText("Choose…");
  await expect(form.getByLabel("Reference")).toHaveAttribute("readonly", "");
  await expect(form.getByLabel("Finalized value")).toBeDisabled();
  await expect(last).toHaveAttribute("required", "");
  const size = (await last.boundingBox())!;
  expect(size.height).toBe(34);
  await expect(last.locator("..").locator("label")).toHaveCSS("font-weight", "500");
  await expect(form.getByLabel("Reference").locator("..").locator("label")).toHaveCSS("font-weight", "400");
  await form.getByRole("button", { name: "Review example" }).click();
  await expect(last).toBeFocused();
  await expect(last).toHaveAccessibleDescription("Please enter a last name.");
  expect((await last.boundingBox())!.height).toBe(size.height);
  await last.fill("Synthetic");
  await expect(last).not.toHaveAttribute("aria-invalid");
  await service.press("Enter");
  await service.press("End");
  await service.press("Enter");
  await expect(service).toHaveText("Surgery");
  await expect(service).toBeFocused();
  expect(await service.evaluate(button => new FormData(button.closest("form")!).get("service"))).toBe("surgery");
  await service.press("Enter");
  const committedService = form.getByRole("option", { name: "Surgery" });
  await expect(committedService).toHaveAttribute("aria-selected", "true");
  await expect(committedService.locator("svg")).toHaveCount(1);
  await expect(committedService).toHaveCSS("box-shadow", "none");
  await service.press("Home");
  await expect(form.getByRole("option", { name: "Dermatology" })).toHaveAttribute("data-active", "true");
  await expect(committedService).toHaveAttribute("aria-selected", "true");
  await page.screenshot({ path: testInfo.outputPath("standard-selected.png") });
  await service.press("Escape");
  await expect(service).toHaveText("Surgery");
  await search.fill("university");
  await expect(form.getByRole("option", { name: "Synthetic University Hospital" })).toBeVisible();
  expect((await form.getByRole("option", { name: "Synthetic University Hospital" }).boundingBox())!.height).toBe(30);
  await page.screenshot({ path: testInfo.outputPath("search-options.png") });
  await search.press("ArrowDown");
  await search.press("Enter");
  await expect(search).toHaveValue("Synthetic University Hospital");
  await search.click();
  const committedInstitution = form.getByRole("option", { name: "Synthetic University Hospital" });
  await expect(committedInstitution).toHaveAttribute("aria-selected", "true");
  await expect(committedInstitution.locator("svg")).toHaveCount(1);
  await expect(committedInstitution).toHaveCSS("box-shadow", "none");
  await page.screenshot({ path: testInfo.outputPath("search-selected.png") });
  await expect(search).toHaveCSS("font-size", "14px");
  await expect(service).toHaveCSS("font-size", "14px");
  await expect(last).toHaveCSS("font-size", "14px");
  await expect(form.getByText("Synthetic form accepted locally.")).toHaveCount(0);
  await search.fill("missing");
  await expect(form.getByText("No matching options.")).toBeVisible();
  await search.press("Escape");
  await expect(search).toHaveValue("Synthetic University Hospital");
  await form.getByRole("button", { name: "Clear Referring institution" }).click();
  await expect(search).toHaveValue("");
  await form.getByRole("button", { name: "Review example" }).click();
  await expect(form.getByText("Synthetic form accepted locally.")).toBeVisible();

  await page.setViewportSize({ width: 1050, height: 900 });
  await page.getByRole("button", { name: "Case workspace" }).click();
  const institution = page.getByRole("combobox", { name: "Referring institution" });
  const pathologist = page.getByRole("combobox", { name: "Reporting pathologist" });
  await pathologist.press("d");
  await pathologist.press("Enter");
  await expect(pathologist).toHaveText("Dr. Example");
  expect(await pathologist.evaluate(button => new FormData(button.closest("form")!).get("pathologist"))).toBe("example");
  await pathologist.click();
  await page.screenshot({ path: testInfo.outputPath("narrow-standard.png") });
  await pathologist.press("Escape");
  await pathologist.evaluate(button => button.closest("form")!.reset());
  await expect(pathologist).toHaveText("Select pathologist");
  await institution.click();
  const panel = page.getByRole("listbox", { name: "Referring institution options" });
  const control = (await institution.boundingBox())!;
  const bounds = (await panel.boundingBox())!;
  expect(bounds.width).toBeGreaterThan(control.width);
  expect(bounds.width).toBeLessThan(240);
  expect(bounds.x).toBeCloseTo(control.x, 0);
  expect(bounds.y - control.y - control.height).toBeCloseTo(4, 0);
  expect(bounds.x + bounds.width).toBeLessThanOrEqual(1050);
  const option = panel.getByRole("option").first();
  await expect(option).toHaveCSS("font-size", "14px");
  await expect(option).toHaveCSS("font-weight", "400");
  expect((await option.boundingBox())!.height).toBe(30);
  await page.screenshot({ path: testInfo.outputPath("narrow-search-options.png") });
  await institution.press("Escape");
  await page.setViewportSize({ width: 1050, height: 500 });
  await pathologist.evaluate(el => el.scrollIntoView({ block: "end" }));
  await pathologist.click();
  const flipped = (await page.getByRole("listbox").boundingBox())!;
  const lowControl = (await pathologist.boundingBox())!;
  expect(lowControl.y - flipped.y - flipped.height).toBeCloseTo(4, 0);
});

test("dates preserve segments, distinguish ambiguity and operate inside patient dialogs", async ({ page }, testInfo) => {
  const form = await openForms(page);
  const date = form.getByLabel("Collection date", { exact: true });
  await expect(date).toHaveAccessibleDescription("DD.MM.YYYY");
  for (const [input, output] of [
    ["21022007", "21.02.2007"], ["21.2.2007", "21.02.2007"], ["21/2/2007", "21.02.2007"],
    ["1.2.2007", "01.02.2007"], ["2007-02-21", "21.02.2007"], ["29.02.2024", "29.02.2024"],
  ]) {
    await date.fill(input);
    await date.press("Tab");
    await expect(date).toHaveValue(output);
    await expect(date).not.toHaveAttribute("aria-invalid");
  }
  for (const input of ["31.02.1990", "29.02.2025", "21.02.07", "01.01.0000", "21.12.2026"]) {
    await date.fill(input);
    await date.press("Tab");
    await expect(date).toHaveValue(input);
    await expect(date).toHaveAttribute("aria-invalid", "true");
  }
  for (const input of ["2122007", "1122007"]) {
    await date.fill(input);
    await date.press("Tab");
    await expect(form.getByRole("group", { name: "Possible dates" }).getByRole("button")).toHaveCount(2);
  }
  await form.getByRole("button", { name: "01.12.2007" }).click();
  await expect(date).toHaveValue("01.12.2007");
  await form.getByRole("button", { name: "Open calendar" }).click();
  const picker = page.getByRole("dialog", { name: "Choose a date" });
  await expect(picker.getByRole("button", { name: "01.12.2007" })).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await expect(picker.getByRole("button", { name: "02.12.2007" })).toBeFocused();
  await picker.getByRole("combobox", { name: "Year" }).fill("1980");
  await picker.getByRole("combobox", { name: "Year" }).press("Enter");
  await expect(picker.getByRole("status")).toHaveText("December 1980");
  const year = picker.getByRole("combobox", { name: "Year" });
  await year.fill("199");
  await year.press("Enter");
  await expect(year).toHaveAttribute("aria-invalid", "true");
  await year.fill("19999");
  await year.press("Enter");
  await expect(year).toHaveAttribute("aria-invalid", "true");
  await year.fill("1920");
  await picker.getByRole("option", { name: "1920", exact: true }).click();
  await expect(picker.getByRole("status")).toHaveText("December 1920");
  await expect(date).toHaveValue("01.12.2007");
  await page.screenshot({ path: testInfo.outputPath("calendar.png") });
  await year.click();
  const options = picker.getByRole("listbox", { name: "Year options" });
  await expect.poll(() => options.evaluate(el => getComputedStyle(el, "::-webkit-scrollbar").width)).toBe("5px");
  const selectedYear = options.getByRole("option", { name: "1920", exact: true });
  await expect(selectedYear).toBeVisible();
  await expect(selectedYear).toHaveAttribute("aria-selected", "true");
  await expect(selectedYear.locator("svg")).toHaveCount(1);
  await expect(selectedYear).toHaveCSS("box-shadow", "none");
  expect(await options.getByRole("option").count()).toBeLessThanOrEqual(40);
  expect((await options.boundingBox())!.width).toBeGreaterThanOrEqual(88);
  await expect(options.getByRole("option", { name: "1920", exact: true })).toHaveCSS("white-space", "nowrap");
  await expect(options.getByRole("option", { name: "1920", exact: true })).toHaveCSS("font-size", "14px");
  await page.screenshot({ path: testInfo.outputPath("year-dropdown.png") });
  for (let step = 0; step < 5; step++) await year.press("PageUp");
  await expect(options.getByRole("option", { name: "1870", exact: true })).toHaveAttribute("data-active", "true");
  await expect(year).toHaveAttribute("aria-activedescendant", /-1869$/);
  for (let step = 0; step < 5; step++) await year.press("PageDown");
  await expect(selectedYear).toHaveAttribute("data-active", "true");
  await year.press("ArrowDown");
  await year.press("Enter");
  await expect(picker.getByRole("status")).toHaveText("December 1921");
  const month = picker.getByRole("combobox", { name: "Month" });
  await month.fill("13");
  await month.press("Enter");
  await expect(month).toHaveAttribute("aria-invalid", "true");
  await expect(picker.getByRole("status")).toHaveText("December 1921");
  await month.fill("dEc");
  await page.screenshot({ path: testInfo.outputPath("calendar-period-options.png") });
  await month.press("Enter");
  await expect(month).toHaveValue("December");
  await picker.getByRole("button", { name: "Clear date" }).click();
  await expect(date).toHaveValue("");
  await expect(date).not.toHaveAttribute("aria-invalid");
  await expect(picker).toBeVisible();
  await expect(picker.getByRole("status")).toHaveText("December 1921");
  await expect(picker.getByRole("button", { pressed: true })).toHaveCount(0);
  await picker.getByRole("button", { name: "Close", exact: true }).click();
  await form.getByRole("button", { name: "Example patient registration" }).click();
  const patient = page.getByRole("dialog", { name: "Example patient registration" });
  await page.screenshot({ path: testInfo.outputPath("patient-registration.png") });
  await patient.getByLabel("First name").fill("anna");
  await patient.getByLabel("Last name").fill("müller");
  await expect(patient.getByLabel("First name")).toHaveValue("Anna");
  await patient.getByRole("button", { name: "Open calendar" }).click();
  await expect(picker.getByRole("button", { name: "Clear date" })).toHaveCount(0);
  await expect(picker.getByRole("button", { name: "21.12.2026" })).toBeDisabled();
  await page.keyboard.press("Escape");
  await expect(picker).toBeHidden();
  await expect(patient).toBeVisible();
  await patient.getByLabel("Last name").focus();
  await expect(patient.getByRole("tooltip")).toBeHidden();
  await page.keyboard.press("Escape");
  const discard = page.getByRole("dialog", { name: "Discard example changes?" });
  await expect(discard).toBeVisible();
  await discard.getByRole("button", { name: "Cancel" }).click();
  await expect(patient.getByLabel("Last name")).toHaveValue("Müller");
});

test("textarea growth is bounded and keeps manual height", async ({ page }, testInfo) => {
  const form = await openForms(page);
  const notes = form.getByLabel("Clinical information");
  const small = (await notes.boundingBox())!.height;
  await notes.focus();
  const pasted = "Synthetic line one\nSynthetic line two\n".repeat(12);
  await notes.evaluate((element, value) => document.execCommand("insertText", false, value), pasted);
  await expect(notes).toHaveValue(pasted);
  expect(await notes.evaluate((element: HTMLTextAreaElement) => element.selectionEnd)).toBe(pasted.length);
  const large = (await notes.boundingBox())!;
  expect(large.height).toBeGreaterThan(small);
  await expect.poll(() => notes.evaluate(element => element.scrollHeight - element.clientHeight)).toBeGreaterThan(0);
  await page.screenshot({ path: testInfo.outputPath("textarea-expanded.png") });
  await notes.scrollIntoViewIfNeeded();
  const box = (await notes.boundingBox())!;
  await page.mouse.move(box.x + box.width - 4, box.y + box.height - 4);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width - 4, box.y + box.height + 35, { steps: 6 });
  await page.mouse.up();
  const manual = (await notes.boundingBox())!.height;
  expect(manual).toBeGreaterThan(large.height);
  await notes.fill("Shorter edit");
  expect((await notes.boundingBox())!.height).toBe(manual);
  await page.screenshot({ path: testInfo.outputPath("textarea-manual.png") });
});

test("forms retain contrast and dialog containment in all appearances and narrow layouts", async ({ page }, testInfo) => {
  const form = await openForms(page);
  for (const [appearance, size, outline, hover, focus, error, panelBorder, shadow] of [
    ["hematoxylin-light", "comfortable", "142, 142, 150", "115, 115, 124", "69, 69, 77", "141, 41, 57", "220, 220, 224", "16, 21, 35, 0.09"],
    ["hematoxylin-dark", "compact", "110, 120, 137", "135, 146, 165", "181, 189, 203", "255, 192, 201", "53, 64, 87", "0, 0, 0, 0.2"],
    ["eosin-light", "large", "142, 142, 150", "115, 115, 124", "69, 69, 77", "141, 41, 57", "220, 220, 224", "16, 21, 35, 0.09"],
    ["eosin-dark", "extra-large", "111, 112, 120", "137, 138, 147", "181, 182, 191", "255, 192, 201", "59, 60, 66", "0, 0, 0, 0.2"],
  ]) {
    await openForms(page);
    await page.getByLabel("Appearance").selectOption(appearance);
    await page.getByLabel("Reading size").selectOption(size);
    const field = form.getByLabel("Last name");
    await page.mouse.move(0, 0);
    for (const side of ["top", "right", "bottom", "left"]) {
      await expect(field).toHaveCSS(`border-${side}-color`, `rgb(${outline})`);
      await expect(field).toHaveCSS(`border-${side}-width`, "1px");
    }
    await expect(field).toHaveCSS("box-shadow", "none");
    await page.screenshot({ path: testInfo.outputPath(`forms-${appearance}.png`), fullPage: true });
    await field.hover();
    await expect(field).toHaveCSS("border-top-color", `rgb(${hover})`);
    await expect(field).toHaveCSS("border-bottom-color", `rgb(${hover})`);
    await page.screenshot({ path: testInfo.outputPath(`hover-${appearance}.png`) });
    await field.click();
    await page.mouse.move(0, 0);
    await field.pressSequentially("a");
    await expect(field).toHaveCSS("border-top-color", `rgb(${focus})`);
    await expect(field).toHaveCSS("outline-style", "none");
    await page.screenshot({ path: testInfo.outputPath(`pointer-${appearance}.png`) });
    await field.press("Tab");
    await page.keyboard.press("Shift+Tab");
    await expect(field).toBeFocused();
    await expect(field).toHaveCSS("outline-width", "2px");
    await expect(field).toHaveCSS("outline-style", "solid");
    await expect(field).toHaveCSS("outline-offset", "-2px");
    await page.screenshot({ path: testInfo.outputPath(`keyboard-${appearance}.png`) });
    await field.press("Tab");
    await page.mouse.move(0, 0);
    const ratio = await field.evaluate(el => {
      function luminance(value: string) {
        return value.match(/\d+/g)!.slice(0, 3).map(Number).map(value => value / 255)
          .map(c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4)
          .reduce((sum, channel, index) => sum + channel * [.2126, .7152, .0722][index], 0);
      }
      const { borderBottomColor, backgroundColor } = getComputedStyle(el);
      const sample = document.createElement("span");
      el.parentElement!.append(sample);
      const surfaces = ["--surface-secondary", "--surface-dialog"].map(token => {
        sample.style.color = `var(${token})`;
        return getComputedStyle(sample).color;
      });
      sample.remove();
      return Math.min(...[backgroundColor, ...surfaces].map(surface => {
        const pair = [luminance(borderBottomColor), luminance(surface)];
        return (Math.max(...pair) + .05) / (Math.min(...pair) + .05);
      }));
    });
    expect(ratio).toBeGreaterThanOrEqual(3);
    await field.fill("");
    await form.getByRole("button", { name: "Review example" }).click();
    await expect(field).toBeFocused();
    await expect(field).toHaveCSS("outline-width", "2px");
    await expect(field).toHaveAttribute("aria-invalid", "true");
    await expect(field).toHaveCSS("outline-color", `rgb(${error})`);
    await expect(field).toHaveCSS("border-bottom-color", `rgb(${error})`);
    await page.screenshot({ path: testInfo.outputPath(`invalid-${appearance}.png`), fullPage: true });
    await field.press("Tab");
    await field.hover();
    await expect(field).toHaveCSS("border-top-color", `rgb(${error})`);
    await expect(field).not.toBeFocused();
    await expect(field).toHaveCSS("outline-style", "none");
    await page.screenshot({ path: testInfo.outputPath(`invalid-unfocused-${appearance}.png`) });
    await field.fill("Synthetic");
    const service = form.getByRole("combobox", { name: "Service" });
    await service.click();
    await form.getByRole("option", { name: "Surgery" }).click();
    await service.click();
    const panel = form.getByRole("listbox");
    await expect(panel).toHaveCSS("border-top-color", `rgb(${panelBorder})`);
    await expect(panel).toHaveCSS("box-shadow", `rgba(${shadow}) 0px 2px 6px 0px`);
    const control = (await service.boundingBox())!;
    const menu = (await panel.boundingBox())!;
    expect(menu.width).toBeCloseTo(control.width, 0);
    expect(menu.x).toBeCloseTo(control.x, 0);
    const gap = menu.y > control.y ? menu.y - control.y - control.height : control.y - menu.y - menu.height;
    expect(gap).toBeCloseTo(4, 0);
    await form.getByRole("option", { name: "Dermatology" }).hover();
    await page.screenshot({ path: testInfo.outputPath(`standard-${appearance}.png`) });
    await service.press("Escape");
    const search = form.getByRole("combobox", { name: "Referring institution" });
    await search.fill("university");
    await form.getByRole("option", { name: "Synthetic University Hospital" }).click();
    await search.click();
    await page.screenshot({ path: testInfo.outputPath(`search-${appearance}.png`) });
    await search.press("Escape");
    await form.getByRole("button", { name: "Open calendar" }).click();
    const picker = page.getByRole("dialog", { name: "Choose a date" });
    await picker.getByRole("combobox", { name: "Year" }).click();
    await expect(picker.getByRole("option", { name: "2026", exact: true })).toBeInViewport();
    await page.screenshot({ path: testInfo.outputPath(`year-${appearance}.png`) });
    await picker.getByRole("combobox", { name: "Year" }).press("Escape");
    await picker.getByRole("combobox", { name: "Month" }).click();
    const months = picker.getByRole("listbox", { name: "Month options" });
    await expect(months.getByRole("option")).toHaveCount(12);
    expect(await months.getByRole("option").evaluateAll(rows => rows.every(row => {
      const label = row.firstElementChild!;
      return getComputedStyle(label).whiteSpace === "nowrap" && label.scrollWidth <= label.clientWidth;
    }))).toBe(true);
    await expect(months.getByRole("option", { name: "December", exact: true })).toBeInViewport();
    await page.screenshot({ path: testInfo.outputPath(`month-december-${appearance}.png`) });
    await months.getByRole("option", { name: "September", exact: true }).click();
    await picker.getByRole("combobox", { name: "Month" }).click();
    await expect(months.getByRole("option", { name: "September", exact: true })).toHaveAttribute("aria-selected", "true");
    const triggerSpace = await picker.getByRole("combobox", { name: "Month" }).evaluate((input: HTMLInputElement) => {
      const style = getComputedStyle(input);
      const canvas = document.createElement("canvas").getContext("2d")!;
      canvas.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      return { needed: canvas.measureText(input.value).width, available: input.getBoundingClientRect().width - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight) -
        parseFloat(style.borderLeftWidth) - parseFloat(style.borderRightWidth), value: input.value };
    });
    expect(triggerSpace.needed, JSON.stringify({ appearance, ...triggerSpace })).toBeLessThanOrEqual(triggerSpace.available);
    await page.screenshot({ path: testInfo.outputPath(`month-september-${appearance}.png`) });
    await picker.getByRole("combobox", { name: "Month" }).press("Escape");
    await picker.getByRole("button", { name: "Close", exact: true }).click();
  }
  for (const [trigger, name] of [["Small dialog", "Small dialog"], ["Large scrolling dialog", "Large scrolling dialog"]]) {
    await form.getByRole("button", { name: trigger }).click();
    const dialog = page.getByRole("dialog", { name });
    await expect(dialog).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath(`${name}.png`) });
    await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
    await expect(form.getByRole("button", { name: trigger })).toBeFocused();
  }
  await page.setViewportSize({ width: 320, height: 640 });
  await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0);
  await form.getByLabel("Last name").scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("forms-narrow.png") });
});

test("guided date typing, segment changes and ambiguous clipboard input", async ({ page, context }, testInfo) => {
  const form = await openForms(page);
  const date = form.getByLabel("Collection date", { exact: true });
  for (const [keys, display] of [
    ["21022007", "21.02.2007"], ["2122007", "21.02.2007"], ["21122007", "21.12.2007"],
    ["01012000", "01.01.2000"], ["1.2.2007", "01.02.2007"],
  ]) {
    await date.press("ControlOrMeta+a");
    await date.press("Backspace");
    await date.pressSequentially(keys);
    await expect(date).toHaveValue(display);
    await date.pressSequentially("123");
    await expect(date).toHaveValue(display);
  }
  await date.press("ControlOrMeta+a");
  for (const [invalid, display] of [["21.13.2007", "21.13.2007"], ["01.01.0000", "01.01.0000"], ["21.32.2024", "21.03.2"]]) {
    await date.pressSequentially(invalid);
    await date.press("Enter");
    await expect(date).toHaveValue(display);
    await expect(date).toHaveAccessibleDescription(/Please enter a valid date/);
    await date.press("ControlOrMeta+a");
    await date.press("Backspace");
  }
  await date.click();
  await date.pressSequentially("212");
  await expect(date).toHaveValue("21.02.");
  await expect(date).toHaveCSS("outline-style", "none");
  await page.screenshot({ path: testInfo.outputPath("guided-date-entry.png") });
  await date.pressSequentially("2007");
  await date.press("Home");
  await date.press("Shift+ArrowRight");
  await date.press("Shift+ArrowRight");
  await date.pressSequentially("31");
  await expect(date).toHaveValue("31.02.2007");
  await date.press("Enter");
  await expect(date).toHaveAccessibleDescription(/Please enter a valid date/);
  await expect(date).toHaveCSS("border-bottom-color", "rgb(141, 41, 57)");
  await form.getByLabel("Last name", { exact: true }).fill("Synthetic");
  await form.getByRole("combobox", { name: "Service" }).click();
  await form.getByRole("option", { name: "Surgery" }).click();
  await form.getByRole("button", { name: "Review example" }).click();
  await expect(form.getByText("Synthetic form accepted locally.")).toHaveCount(0);
  await date.press("Home");
  await date.press("Delete");
  await date.press("2");
  await expect(date).toHaveValue("21.02.2007");
  await date.press("Tab");
  await expect(date).not.toHaveAttribute("aria-invalid");

  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.evaluate(() => navigator.clipboard.writeText("2122007"));
  await date.press("ControlOrMeta+a");
  await date.press("ControlOrMeta+v");
  await date.press("Enter");
  const clarification = form.getByRole("group", { name: "Possible dates" });
  await expect(clarification.getByRole("button")).toHaveCount(2);
  await clarification.getByRole("button", { name: "21.02.2007" }).click();
  await expect(date).toHaveValue("21.02.2007");

  const trigger = form.getByRole("button", { name: "Open calendar" });
  await trigger.click();
  const picker = page.getByRole("dialog", { name: "Choose a date" });
  const control = (await trigger.boundingBox())!;
  const bounds = (await picker.boundingBox())!;
  expect(bounds.width).toBe(290);
  expect(bounds.y).toBeGreaterThanOrEqual(control.y + control.height);
  expect(bounds.y - control.y - control.height).toBeLessThan(24);
  expect(bounds.y + bounds.height).toBeLessThanOrEqual(900);
  await picker.getByRole("button", { name: "22.02.2007" }).click();
  await expect(date).toHaveValue("22.02.2007");
  await expect(trigger).toBeFocused();

  await page.setViewportSize({ width: 800, height: 520 });
  await trigger.evaluate(element => element.scrollIntoView({ block: "end" }));
  await trigger.click();
  const lowControl = (await trigger.boundingBox())!;
  const above = (await picker.boundingBox())!;
  expect(above.y).toBeGreaterThanOrEqual(0);
  expect(above.y + above.height).toBeLessThanOrEqual(lowControl.y + 2);
  await picker.getByRole("button", { name: "Close", exact: true }).click();

  await page.setViewportSize({ width: 320, height: 640 });
  await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
  await trigger.click();
  const narrow = (await picker.boundingBox())!;
  expect(narrow.x).toBeGreaterThanOrEqual(0);
  expect(narrow.x + narrow.width).toBeLessThanOrEqual(320);
  expect(narrow.y + narrow.height).toBeLessThanOrEqual(640);
  const narrowYear = picker.getByRole("combobox", { name: "Year" });
  await narrowYear.fill("2007");
  const yearOption = picker.getByRole("option", { name: "2007", exact: true });
  await expect(yearOption).toHaveCSS("white-space", "nowrap");
  expect(await yearOption.evaluate(option => option.scrollWidth)).toBeLessThanOrEqual(
    await yearOption.evaluate(option => option.clientWidth),
  );
  await yearOption.click();
});

test("select-only controls in native dialogs support keyboard, touch and forced colors", async ({ browser, baseURL }, testInfo) => {
  const context = await browser.newContext({ baseURL, hasTouch: true, viewport: { width: 390, height: 760 },
    forcedColors: "active", isMobile: true });
  try {
    const page = await context.newPage();
    await page.goto("/component-playground");
    await page.getByRole("button", { name: "Form controls", exact: true }).tap();
    await page.getByRole("button", { name: "Example patient registration" }).tap();
    const dialog = page.getByRole("dialog", { name: "Example patient registration" });
    const service = dialog.getByRole("combobox", { name: "Service" });
    await service.tap();
    const surgery = dialog.getByRole("option", { name: "Surgery" });
    expect((await surgery.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await surgery.tap();
    await expect(service).toHaveText("Surgery");
    await service.press("Enter");
    await service.press("Home");
    await expect(dialog.getByRole("option", { name: "Dermatology" })).toHaveCSS("outline-style", "solid");
    await page.screenshot({ path: testInfo.outputPath("forced-colors-select.png") });
    await service.press("Escape");
    await expect(service).toBeFocused();
    await expect(dialog).toBeVisible();
    await expect(service).toHaveText("Surgery");
    await dialog.getByRole("button", { name: "Close dialog" }).tap();
    await page.getByRole("button", { name: "Discard changes", exact: true }).tap();
    await page.getByRole("button", { name: "Case workspace" }).tap();
    const cases = page.getByRole("navigation", { name: "Case workspace preview navigation" })
      .getByRole("button", { name: "Cases" });
    expect((await cases.boundingBox())!.width).toBeGreaterThanOrEqual(44);
    await expect(cases.locator("svg")).toHaveCSS("width", "18px");
  } finally {
    await context.close();
  }
});

test("calendar backdrop closes only the picker without activating the underlying form", async ({ page }) => {
  const form = await openForms(page);
  await form.getByRole("button", { name: "Example patient registration" }).click();
  const parent = page.getByRole("dialog", { name: "Example patient registration" });
  const date = parent.getByLabel("Date of birth", { exact: true });
  const trigger = parent.getByRole("button", { name: "Open calendar" });
  await date.fill("21.02.2007");
  await trigger.click();
  const picker = page.getByRole("dialog", { name: "Choose a date" });
  const month = picker.getByRole("combobox", { name: "Month" });
  await month.click();
  await picker.getByRole("option", { name: "September", exact: true }).click();
  await expect(month).toHaveValue("September");
  await expect(picker).toBeVisible();

  const bounds = (await picker.boundingBox())!;
  await page.mouse.move(bounds.x + 2, bounds.y + 2);
  await page.mouse.down();
  await page.mouse.move(2, 2, { steps: 4 });
  await page.mouse.up();
  await expect(picker).toBeVisible();
  const submit = (await parent.getByRole("button", { name: "Review example" }).boundingBox())!;
  const target = { x: submit.x + submit.width / 2, y: submit.y + submit.height / 2 };
  const backdrop = target.x < bounds.x || target.x > bounds.x + bounds.width ||
    target.y < bounds.y || target.y > bounds.y + bounds.height ? target : { x: 2, y: 2 };
  await page.mouse.click(backdrop.x, backdrop.y);
  await expect(picker).toBeHidden();
  await expect(parent).toBeVisible();
  await expect(parent.getByLabel("First name")).not.toHaveAttribute("aria-invalid");
  await expect(date).toHaveValue("21.02.2007");
  await expect(trigger).toBeFocused();
});
