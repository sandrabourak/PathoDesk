import { expect, test } from "@playwright/test";

test("playground uses shared actions, palettes and reading sizes without API or preference access", async ({ page }, testInfo) => {
  const requests: string[] = [];
  page.on("request", request => { if (new URL(request.url()).pathname.startsWith("/api/")) requests.push(request.url()); });
  await page.goto("/component-playground");
  await expect(page.getByRole("heading", { name: "Component playground" })).toBeVisible();
  const save = page.getByRole("button", { name: "Save example", exact: true });
  const bubble = page.getByRole("tooltip");
  for (const [label, value] of [
    ["Hematoxylin Light", "hematoxylin-light"], ["Hematoxylin Dark", "hematoxylin-dark"],
    ["Eosin Light", "eosin-light"], ["Eosin Dark", "eosin-dark"],
  ] as const) {
    await page.getByLabel("Appearance").selectOption({ label });
    await expect(page.locator("html")).toHaveAttribute("data-appearance", value);
    await page.mouse.move(0, 0);
    await save.hover();
    await expect(bubble).toBeVisible();
    await expect(bubble).toHaveText(/^(?:Ctrl|Cmd)\+S$/);
    const tipBox = (await bubble.boundingBox())!;
    const nextAction = (await page.getByRole("button", { name: "Select example" }).boundingBox())!;
    expect(tipBox.y + tipBox.height).toBeLessThanOrEqual(nextAction.y);
    for (const item of [bubble, bubble.locator("kbd")]) {
      expect(await item.evaluate(el => {
        const canvas = document.createElement("canvas");
        canvas.width = canvas.height = 1;
        const context = canvas.getContext("2d")!;
        function luminance(color: string) {
          context.fillStyle = color;
          context.fillRect(0, 0, 1, 1);
          const channels = [...context.getImageData(0, 0, 1, 1).data].slice(0, 3).map(value => {
            const channel = value / 255;
            return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4;
          });
          return channels[0] * .2126 + channels[1] * .7152 + channels[2] * .0722;
        }
        const style = getComputedStyle(el);
        const pair = [luminance(style.color), luminance(style.backgroundColor)];
        return (Math.max(...pair) + .05) / (Math.min(...pair) + .05);
      })).toBeGreaterThanOrEqual(4.5);
    }
    await page.screenshot({ path: testInfo.outputPath(`${value}-shortcut.png`) });
    await page.keyboard.press("Escape");
    await page.screenshot({ path: testInfo.outputPath(`${value}-comfortable.png`), fullPage: true });
  }
  for (const [value, text] of [["compact", 13], ["comfortable", 14], ["large", 17], ["extra-large", 19]] as const) {
    await page.getByLabel("Reading size").selectOption(value);
    await expect(save).toHaveCSS("font-size", `${text}px`);
    const distance = await save.evaluate(el => {
      const svg = el.querySelector("svg")!.getBoundingClientRect();
      const label = el.lastElementChild!.getBoundingClientRect();
      return Math.abs(svg.top + svg.height / 2 - label.top - label.height / 2);
    });
    expect(distance).toBeLessThan(1);
    if (value === "large") await page.screenshot({ path: testInfo.outputPath("large.png") });
  }
  await expect(save.locator("svg")).toHaveCSS("width", "20px");
  await expect(page.locator('[data-icon="microscope"] svg').nth(1)).toHaveCSS("width", "18px");
  await expect(page.locator('[data-icon="microscope"] svg').first()).toHaveCSS("stroke-width", "1.75px");
  await expect(page.locator(".playground-icon-group")).toHaveCount(5);
  const catalogue = await page.locator("[data-icon]").evaluateAll(elements => elements.map(el => el.getAttribute("data-icon")));
  expect(catalogue).toHaveLength(69);
  expect(catalogue).toEqual(expect.arrayContaining([
    "plus", "minus", "close", "file", "user", "specimen", "template", "eye", "chevron", "check",
    "info", "arrow", "more", "calendar", "history", "print", "microscope", "finalized", "readyForReview",
  ]));
  await expect(page.locator(".playground-status li")).toHaveText(["Finalized", "Ready for review", "Draft"]);
  const states = await page.locator(".action-button[data-variant]").evaluateAll(elements =>
    [...new Set(elements.map(element => element.getAttribute("data-variant")))].sort());
  expect(states).toEqual(["destructive", "ghost", "outlined", "primary", "secondary"]);
  const toggle = page.getByRole("button", { name: "Select example" });
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  const disabled = page.getByRole("button", { name: "Unavailable example" });
  await expect(disabled).toBeDisabled();
  await expect(disabled).toHaveAccessibleDescription("This sample action is unavailable.");
  await expect(disabled).not.toHaveAttribute("aria-keyshortcuts");
  await page.getByRole("button", { name: "Remove example" }).click();
  await expect(toggle).toBeDisabled();
  for (const [name, message] of [
    ["Ordinary action", "Example action without submitting."],
    ["Submit example", "Example form submitted."], ["Reset example", "Example form reset."],
  ]) {
    await page.getByRole("button", { name, exact: true }).click();
    await expect(page.getByRole("status")).toHaveText(message);
  }
  await expect(toggle).toBeEnabled();
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await page.getByRole("button", { name: "Narrow preview" }).click();
  await page.setViewportSize({ width: 320, height: 760 });
  await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
  await page.getByRole("button", { name: "Print", exact: true }).hover();
  await expect(bubble).toBeVisible();
  const bounds = (await bubble.boundingBox())!;
  expect(bounds.x).toBeGreaterThanOrEqual(0);
  expect(bounds.x + bounds.width).toBeLessThanOrEqual(320);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  await page.screenshot({ path: testInfo.outputPath("extra-large-narrow.png") });
  expect(requests).toEqual([]);
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
});

test("tooltips follow hover, keyboard focus and the native dialog top layer", async ({ page }, testInfo) => {
  await page.goto("/component-playground");
  const preview = page.getByRole("button", { name: "Preview example" });
  const print = page.getByRole("button", { name: "Print", exact: true });
  const tip = page.getByRole("tooltip");
  const resting = await preview.boundingBox();
  await preview.hover();
  await expect(tip).toBeHidden();
  await expect(preview).not.toHaveAttribute("title");
  await expect(preview).not.toHaveAttribute("aria-keyshortcuts");
  await preview.focus();
  await expect(preview).not.toHaveAttribute("aria-describedby");
  expect(await preview.evaluate(el => el.nextElementSibling?.hasAttribute("popover") ?? false)).toBe(false);
  expect(await preview.boundingBox()).toEqual(resting);
  const hover = await preview.evaluate(el => getComputedStyle(el).backgroundColor);
  await page.mouse.down();
  await expect.poll(() => preview.evaluate(el => getComputedStyle(el).backgroundColor)).not.toBe(hover);
  await page.mouse.up();
  await expect(tip).toBeHidden();
  await print.hover();
  await expect(tip).toHaveText("Print");
  await expect(print).not.toHaveAttribute("aria-describedby");
  await page.screenshot({ path: testInfo.outputPath("icon-hover-tooltip.png") });
  await tip.hover();
  await expect(tip).toBeVisible();
  await page.mouse.move(0, 0);
  await expect(tip).toBeHidden();
  await print.hover();
  await expect(tip).toBeVisible();
  await print.click();
  await expect(tip).toBeHidden();
  await expect(page.getByRole("status")).toContainText("No document was exported.");
  const iconSave = page.getByRole("button", { name: "Save", exact: true });
  await iconSave.hover();
  await expect(tip).toHaveText(/^Save(?:Ctrl|Cmd)\+S$/);
  await expect(iconSave).toHaveAccessibleDescription(/^(?:Ctrl|Cmd)\+S$/);
  await page.keyboard.press("ControlOrMeta+s");
  await expect(iconSave).toHaveAttribute("aria-busy", "true");
  await expect(iconSave).not.toHaveAttribute("aria-keyshortcuts");
  await expect(tip).toBeHidden();
  await expect(page.getByRole("status")).toHaveText("Example saved in this preview.");
  const trigger = page.getByRole("button", { name: "Open example dialog" });
  await trigger.click();
  const dialog = page.getByRole("dialog", { name: "Example dialog" });
  const close = dialog.getByRole("button", { name: "Close dialog" });
  await close.hover();
  await expect(tip).toBeVisible();
  expect(await tip.evaluate(el => {
    const box = el.getBoundingClientRect();
    return el.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
  })).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("native-dialog-tooltip.png") });
  await page.keyboard.press("Escape");
  await expect(tip).toBeHidden();
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(dialog.locator("[role=tooltip]")).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await trigger.press("Shift+Tab");
  const history = page.getByRole("button", { name: "Example history" });
  await expect(history).toBeFocused();
  await expect(history).toHaveCSS("outline-style", "solid");
  await page.screenshot({ path: testInfo.outputPath("keyboard-focus.png") });
});

test("comfortable actions meet computed desktop and coarse-pointer dimensions", async ({ page, browser }) => {
  for (const [view, coarse] of [[page, false], [await browser.newPage({ hasTouch: true, isMobile: true }), true]] as const) {
    try {
      await view.goto("/component-playground");
      expect(await view.evaluate(() => matchMedia("(any-pointer: coarse)").matches)).toBe(coarse);
      for (const [label, desktopSize] of [
        ["Save example", 34], ["Preview example", 34], ["Example history", 34], ["Compact action example", 30],
        ["Open example dialog", 34], ["Remove example", 34], ["Print", 34],
      ] as const) {
        const action = view.getByRole("button", { name: label, exact: true });
        const bounds = (await action.boundingBox())!;
        expect(bounds.height).toBe(coarse ? 44 : desktopSize);
        if (label === "Print") {
          expect(bounds.width).toBe(bounds.height);
          await expect(action).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
        }
      }
      await expect(view.getByRole("button", { name: "Save example", exact: true }).locator("svg")).toHaveCSS("width", "18px");
      await expect(view.getByRole("button", { name: "Compact action example", exact: true }).locator("svg")).toHaveCSS("width", "16px");
    } finally {
      if (coarse) await view.close();
    }
  }
});

test("standard borderless hover and confirmed save states preserve geometry", async ({ page }, testInfo) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/component-playground");
  const save = page.getByRole("button", { name: "Save example", exact: true });
  const history = page.getByRole("button", { name: "Example history", exact: true });
  const before = (await save.boundingBox())!;
  const ghost = (await history.boundingBox())!;
  expect(ghost.y).toBe(before.y);
  expect(ghost.height).toBe(before.height);
  await expect(save).toHaveCSS("font-weight", "500");
  await expect(history).toHaveCSS("font-weight", "400");
  await history.hover();
  await expect(history).toHaveCSS("background-color", "rgb(245, 245, 247)");
  await expect(history).toHaveCSS("background-clip", "border-box");
  expect(await history.boundingBox()).toEqual(ghost);
  await page.screenshot({ path: testInfo.outputPath("borderless-hover.png") });
  await save.click();
  await expect(save).toHaveAttribute("aria-busy", "true");
  await expect(save.locator('[data-current="true"]')).toHaveText("Saving…");
  await expect(save.locator("svg")).toHaveCSS("animation-name", "none");
  await expect(save).toHaveCSS("background-color", "rgb(76, 96, 168)");
  expect(await save.boundingBox()).toEqual(before);
  await page.screenshot({ path: testInfo.outputPath("save-pending.png") });
  await expect(save.locator('[data-current="true"]')).toHaveText("Saved");
  await expect(save).not.toHaveAttribute("aria-keyshortcuts");
  expect(await save.boundingBox()).toEqual(before);
  await page.screenshot({ path: testInfo.outputPath("save-confirmed.png") });
  await expect(save.locator('[data-current="true"]')).toHaveText("Save example");
  await page.getByLabel("Simulate save failure").check();
  await save.click();
  await expect(page.getByRole("status")).toContainText("The example could not be saved.");
  await expect(save.locator('[data-current="true"]')).toHaveText("Save example");
  await expect(save).toBeEnabled();
  await page.screenshot({ path: testInfo.outputPath("save-failure.png") });
});

test("reference composition uses shared tokens at every appearance and reading preset", async ({ page }, testInfo) => {
  const apiRequests: string[] = [];
  page.on("request", request => { if (new URL(request.url()).pathname.startsWith("/api/")) apiRequests.push(request.url()); });
  await page.setViewportSize({ width: 1177, height: 900 });
  await page.goto("/component-playground");
  const specimen = page.locator('[data-icon="specimen"]');
  await expect(specimen.locator("svg rect")).toHaveCount(2);
  await expect(specimen.locator("svg").first()).toHaveCSS("width", "22px");
  await expect(specimen.locator("svg").last()).toHaveCSS("width", "16px");
  await expect(specimen.locator("svg").last()).toHaveCSS("stroke-width", "1.75px");
  const specimenGlyph = specimen.locator("svg").first();
  const capWidth = await specimenGlyph.locator("rect").getAttribute("width");
  const internalPlus = await specimenGlyph.locator("path").last().getAttribute("d");
  await specimen.screenshot({ path: testInfo.outputPath("specimen-container.png") });
  await page.getByRole("button", { name: "Case workspace" }).click();
  const workspace = page.getByRole("region", { name: "Synthetic case workspace" });
  const cases = workspace.getByRole("link", { name: "Cases", exact: true });
  const changePatient = workspace.getByRole("button", { name: "Change patient" });
  const addSpecimen = workspace.getByRole("button", { name: "Add specimen", exact: true });
  const fieldBounds = await workspace.locator(".composition-fields :is(input:not(.select-proxy), .select-only)").evaluateAll(controls =>
    controls.map(control => {
      const { y, height } = control.getBoundingClientRect();
      return { y, height };
    }));
  expect(fieldBounds).toHaveLength(4);
  expect(fieldBounds.every(bounds => bounds.height === 32 && Math.abs(bounds.y - fieldBounds[0].y) < 1)).toBe(true);
  await expect(cases).toHaveAttribute("aria-current", "location");
  const heading = workspace.getByRole("heading", { name: "New case", exact: true });
  const information = workspace.getByRole("heading", { name: "Case information", exact: true });
  const specimens = workspace.getByRole("heading", { name: "Specimens", exact: true });
  await expect(heading.locator("svg")).toHaveClass(/lucide-folder/);
  const legend = workspace.getByText("Required fields", { exact: false });
  await expect(legend).toHaveCSS("font-size", "12px");
  const legendBounds = (await legend.boundingBox())!;
  const informationBounds = (await information.boundingBox())!;
  expect(legendBounds.x).toBeGreaterThan(informationBounds.x + informationBounds.width);
  expect(legendBounds.y + legendBounds.height / 2).toBeCloseTo(informationBounds.y + informationBounds.height / 2, 0);
  await expect(information.locator("svg")).toHaveClass(/lucide-clipboard-list/);
  await expect(workspace.locator(".composition-patient svg").first()).toHaveClass(/lucide-user-round/);
  const specimenHeadingGlyph = specimens.locator("svg");
  expect(await specimenHeadingGlyph.locator("rect").getAttribute("width")).toBe(capWidth);
  expect(await specimenHeadingGlyph.locator("path").last().getAttribute("d")).toBe(internalPlus);
  for (const glyph of [heading.locator("svg"), information.locator("svg"), specimenHeadingGlyph]) {
    await expect(glyph).toHaveAttribute("aria-hidden", "true");
    await expect(glyph).toHaveCSS("width", "18px");
    await expect(glyph).toHaveCSS("stroke-width", "1.75px");
  }
  await expect(cases).toHaveCSS("box-shadow", "none");
  for (const action of [changePatient, addSpecimen]) {
    await expect(action).toHaveAttribute("data-variant", "contextual");
    await expect(action).toHaveCSS("border-top-color", "rgba(0, 0, 0, 0)");
    await expect(action).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
    expect((await action.boundingBox())!.height).toBe(30);
  }
  for (const [label, value] of [
    ["Hematoxylin Light", "hematoxylin-light"], ["Hematoxylin Dark", "hematoxylin-dark"],
    ["Eosin Light", "eosin-light"], ["Eosin Dark", "eosin-dark"],
  ] as const) {
    await page.getByLabel("Appearance").selectOption({ label });
    await expect(page.locator("html")).toHaveAttribute("data-appearance", value);
    const palette = await page.locator("html").evaluate(el => {
      const style = getComputedStyle(el);
      function luminance(token: string) {
        const hex = style.getPropertyValue(token).trim().slice(1);
        const rgb = [0, 2, 4].map(position => parseInt(hex.slice(position, position + 2), 16) / 255)
          .map(channel => channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4);
        return rgb[0] * .2126 + rgb[1] * .7152 + rgb[2] * .0722;
      }
      function ratio(foreground: string, background: string) {
        const a = luminance(foreground), b = luminance(background);
        return (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
      }
      return {
        header: style.getPropertyValue("--surface-header").trim(),
        contextual: style.getPropertyValue("--contextual-action-foreground").trim(),
        selected: style.getPropertyValue("--navigation-selected").trim(),
        text: [
          ratio("--text-primary", "--surface-workspace"), ratio("--text-secondary", "--surface-secondary"),
          ratio("--text-placeholder", "--surface-editable"), ratio("--action-foreground", "--action-fill"),
          ratio("--navigation-selected-text", "--navigation-selected"), ratio("--feedback-error", "--feedback-error-surface"),
          ratio("--contextual-action-foreground", "--surface-workspace"),
          ratio("--contextual-action-foreground", "--surface-readonly"),
          ratio("--contextual-action-foreground", "--hover-neutral"),
          ratio("--contextual-action-foreground", "--pressed-neutral"),
        ],
        controls: [
          ratio("--border-control", "--surface-editable"), ratio("--focus-ring", "--surface-workspace"),
          ratio("--focus-ring", "--navigation-selected"), ratio("--icon-foreground", "--surface-navigation"),
        ],
      };
    });
    expect(Math.min(...palette.text)).toBeGreaterThanOrEqual(4.5);
    expect(Math.min(...palette.controls)).toBeGreaterThanOrEqual(3);
    const rgb = (hex: string) => `rgb(${hex.slice(1).match(/../g)!.map(channel => parseInt(channel, 16)).join(", ")})`;
    await expect(workspace.locator(".composition-header")).toHaveCSS("background-color", rgb(palette.header));
    await expect(cases).toHaveCSS("background-color", rgb(palette.selected));
    for (const element of [cases, cases.locator("svg"), changePatient, addSpecimen, addSpecimen.locator("svg")]) {
      await expect(element).toHaveCSS("color", rgb(palette.contextual));
    }
    await cases.hover();
    const hover = await cases.evaluate(el => getComputedStyle(el).backgroundColor);
    expect(hover).not.toBe(rgb(palette.selected));
    await page.mouse.down();
    await expect.poll(() => cases.evaluate(el => getComputedStyle(el).backgroundColor)).not.toBe(hover);
    await page.mouse.move(0, 0);
    await page.mouse.up();
    await expect(workspace.getByRole("table", { name: "Synthetic specimens" }).locator("tbody tr")).toHaveCount(2);
    await page.evaluate(() => document.fonts.ready);
    await workspace.screenshot({ path: testInfo.outputPath(`case-${value}-comfortable.png`) });
  }
  await cases.focus();
  await page.keyboard.press("Tab");
  await expect(changePatient).toBeFocused();
  await expect(changePatient).toHaveCSS("outline-style", "solid");
  await page.keyboard.press("Shift+Tab");
  await expect(cases).toBeFocused();
  await expect(cases).toHaveCSS("outline-style", "solid");
  await changePatient.hover();
  const hovered = (await changePatient.boundingBox())!;
  await expect(changePatient).not.toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  expect(hovered.height).toBe(30);
  await changePatient.click();
  await expect(workspace.getByText("Elena Example")).toBeVisible();
  await page.getByLabel("Appearance").selectOption("hematoxylin-light");
  for (const value of ["compact", "large", "extra-large"]) {
    await page.getByLabel("Reading size").selectOption(value);
    await workspace.screenshot({ path: testInfo.outputPath(`case-${value}.png`) });
  }
  const narrowToggle = page.getByRole("button", { name: "Narrow preview" });
  for (const preset of ["comfortable", "compact", "large", "extra-large"]) {
    await page.getByLabel("Reading size").selectOption(preset);
    const desktop = await cases.locator("svg").evaluate(icon => {
      const { width, color } = getComputedStyle(icon);
      return { width, color };
    });
    if (preset === "comfortable") expect(desktop.width).toBe("18px");
    await narrowToggle.click();
    const condensed = workspace.getByRole("navigation", { name: "Case workspace preview navigation" })
      .getByRole("button", { name: "Cases" });
    await expect(condensed.locator("svg")).toHaveCSS("width", desktop.width);
    await expect(condensed.locator("svg")).toHaveCSS("color", desktop.color);
    await expect(condensed.locator("svg")).toHaveCSS("stroke-width", "1.75px");
    await expect(condensed).toHaveAttribute("aria-current", "location");
    expect((await condensed.boundingBox())!.width).toBeGreaterThan(parseFloat(desktop.width));
    if (preset === "comfortable") {
      for (const appearance of ["hematoxylin-light", "hematoxylin-dark", "eosin-light", "eosin-dark"]) {
        await page.getByLabel("Appearance").selectOption(appearance);
        await workspace.screenshot({ path: testInfo.outputPath(`narrow-${appearance}.png`) });
      }
      await page.getByLabel("Appearance").selectOption("hematoxylin-light");
    }
    await narrowToggle.click();
  }
  await narrowToggle.click();
  await page.setViewportSize({ width: 320, height: 760 });
  await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
  const width = await page.evaluate(() => ({
    actual: document.documentElement.scrollWidth,
    overflow: [...document.querySelectorAll("body *")].filter(el => !el.closest(".composition-table") &&
      el.getBoundingClientRect().right > innerWidth + 1).map(el => el.className).slice(0, 5),
  }));
  expect(width.actual, JSON.stringify(width.overflow)).toBe(320);
  const narrowNavigation = workspace.getByRole("navigation", { name: "Case workspace preview navigation" });
  const narrowCases = narrowNavigation.getByRole("button", { name: "Cases" });
  await expect(narrowCases).toHaveAttribute("aria-current", "location");
  await expect(narrowCases).toHaveText("");
  await narrowCases.hover();
  await expect(workspace.getByRole("tooltip")).toHaveText("Cases");
  await page.mouse.move(0, 0);
  await page.screenshot({ path: testInfo.outputPath("narrow-navigation.png") });
  await workspace.screenshot({ path: testInfo.outputPath("case-narrow.png") });
  await workspace.getByRole("button", { name: "Add specimen" }).click();
  const dialog = page.getByRole("dialog", { name: "Add specimen" });
  await dialog.getByLabel("Anatomical site").fill("Transverse colon");
  await dialog.getByRole("button", { name: "Apply" }).click();
  await expect(workspace.getByRole("cell", { name: "Transverse colon" })).toBeVisible();
  expect(apiRequests).toEqual([]);
});

test("playground shortcut is contextual, keeps focus during pending, and handles a held key once", async ({ page }) => {
  await page.goto("/component-playground");
  const save = page.getByRole("button", { name: "Save example", exact: true });
  const preview = page.getByRole("button", { name: "Preview example" });
  await preview.focus();
  await preview.press("Shift+Tab");
  await expect(save).toBeFocused();
  await expect(save).toHaveAccessibleDescription(/(Ctrl|Cmd)\+S/);
  const before = await save.boundingBox();
  await page.keyboard.down("Control");
  await page.keyboard.down("s");
  await page.keyboard.down("s");
  await expect(save).toHaveAttribute("aria-busy", "true");
  await expect(save).toBeFocused();
  await save.dispatchEvent("click");
  expect(await save.boundingBox()).toEqual(before);
  await expect(page.getByRole("status")).toHaveText("Example saved in this preview.");
  await page.keyboard.down("s");
  await page.keyboard.up("s");
  await page.keyboard.up("Control");
  await expect(save).not.toHaveAttribute("aria-busy", "true");
  await expect(save).toBeFocused();
  await page.getByRole("button", { name: "Open example dialog" }).click();
  await page.keyboard.press("ControlOrMeta+s");
  await expect(page.getByRole("status", { includeHidden: true })).toHaveText("Example saved in this preview.");
});

test("report shortcut persists through the existing save path and is blocked by a conflicting dialog", async ({ page }) => {
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  const field = page.getByLabel("Gross description", { exact: true });
  const requests: string[] = [];
  page.on("request", request => {
    if (request.method() === "PUT" && request.url().includes("/api/reports/drafts/")) requests.push(request.url());
  });
  await field.fill("Synthetic shortcut edit.");
  await field.press("ControlOrMeta+a");
  expect(await field.evaluate((element: HTMLTextAreaElement) => element.selectionEnd - element.selectionStart))
    .toBe("Synthetic shortcut edit.".length);
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.keyboard.press("ControlOrMeta+s");
  expect(requests).toEqual([]);
  await page.getByRole("button", { name: "Done" }).click();
  await field.press("ControlOrMeta+s");
  await expect(page.getByText("Saved for this session.", { exact: true })).toBeVisible();
  expect(requests).toHaveLength(1);
  await page.reload();
  await expect(field).toHaveValue("Synthetic shortcut edit.");
  await field.press("ControlOrMeta+s");
  expect(requests).toHaveLength(1);
});
