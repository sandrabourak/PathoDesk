import { expect, test, type Page } from "@playwright/test";

async function openForms(page: Page) {
  await page.goto("/component-playground");
  await page.getByRole("button", { name: "Form controls", exact: true }).click();
  return page.getByRole("region", { name: "Form controls and dialogs" });
}

test("forms validate at submission and use explicit searchable and native selections", async ({ page }, testInfo) => {
  const form = await openForms(page);
  const last = form.getByLabel("Last name", { exact: true });
  const service = form.getByLabel("Service");
  const search = form.getByRole("combobox", { name: "Referring institution" });
  await expect(last).not.toHaveAttribute("aria-invalid");
  await expect(service).toHaveValue("");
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
  await service.selectOption("surgery");
  await search.fill("university");
  await expect(form.getByRole("option", { name: "Synthetic University Hospital" })).toBeVisible();
  expect((await form.getByRole("option", { name: "Synthetic University Hospital" }).boundingBox())!.height).toBe(30);
  await page.screenshot({ path: testInfo.outputPath("search-options.png") });
  await search.press("ArrowDown");
  await search.press("Enter");
  await expect(search).toHaveValue("Synthetic University Hospital");
  await expect(form.getByText("Synthetic form accepted locally.")).toHaveCount(0);
  await search.fill("missing");
  await expect(form.getByText("No matching options.")).toBeVisible();
  await search.press("Escape");
  await expect(search).toHaveValue("Synthetic University Hospital");
  await form.getByRole("button", { name: "Clear Referring institution" }).click();
  await expect(search).toHaveValue("");
  await form.getByRole("button", { name: "Review example" }).click();
  await expect(form.getByText("Synthetic form accepted locally.")).toBeVisible();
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
  for (const input of ["31.02.1990", "29.02.2025", "21.02.07", "21.02.20071", "01.01.0000", "21.12.2026"]) {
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
  const month = picker.getByRole("combobox", { name: "Month" });
  await month.fill("13");
  await month.press("Enter");
  await expect(month).toHaveAttribute("aria-invalid", "true");
  await expect(picker.getByRole("status")).toHaveText("December 1920");
  await month.fill("dEc");
  await page.screenshot({ path: testInfo.outputPath("calendar-period-options.png") });
  await month.press("Enter");
  await expect(month).toHaveValue("December");
  await picker.getByRole("button", { name: "Clear date" }).click();
  await expect(date).toHaveValue("");
  await expect(date).not.toHaveAttribute("aria-invalid");
  await expect(picker).toBeVisible();
  await expect(picker.getByRole("status")).toHaveText("December 1920");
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
  for (const [appearance, size] of [
    ["hematoxylin-light", "comfortable"], ["hematoxylin-dark", "compact"],
    ["eosin-light", "large"], ["eosin-dark", "extra-large"],
  ]) {
    await page.getByLabel("Appearance").selectOption(appearance);
    await page.getByLabel("Reading size").selectOption(size);
    const ratio = await form.getByLabel("Last name").evaluate(el => {
      function luminance(value: string) {
        return value.match(/\d+/g)!.slice(0, 3).map(Number).map(value => value / 255)
          .map(c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4)
          .reduce((sum, channel, index) => sum + channel * [.2126, .7152, .0722][index], 0);
      }
      const { borderTopColor, backgroundColor } = getComputedStyle(el);
      const pair = [luminance(borderTopColor), luminance(backgroundColor)];
      return (Math.max(...pair) + .05) / (Math.min(...pair) + .05);
    });
    expect(ratio).toBeGreaterThanOrEqual(3);
    await page.screenshot({ path: testInfo.outputPath(`forms-${appearance}.png`), fullPage: true });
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
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  await form.getByLabel("Last name").scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("forms-narrow.png") });
});
