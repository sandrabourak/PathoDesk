import { editorMetadataValue } from "./patientWorkflow";
import { createHash } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

async function openExample(page: Page) {
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  await expect(page.getByRole("heading", { name: "Report editor" })).toBeVisible();
}

test("loads the shipped wordmark and fonts for identifiers, measurements and Greek", async ({ page }) => {
  const externalFonts: string[] = [];
  page.on("request", request => {
    if (request.resourceType() === "font" && !request.url().startsWith("http://127.0.0.1:")) {
      externalFonts.push(request.url());
    }
  });
  await page.goto("/?storage=temporary");
  const wordmark = page.getByRole("link", { name: "PathoDesk" });
  await expect(wordmark).toHaveText("PathoDesk");
  await expect(wordmark.locator(".pathodesk-logo")).toHaveCSS("font-size", "30px");
  await expect(wordmark.locator("img")).toHaveAttribute("src", "/brand/logo-cell.svg");
  await expect(wordmark.locator("img")).toHaveJSProperty("complete", true);
  expect(await wordmark.locator("img").evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  await page.evaluate(async () => {
    const sample = document.createElement("p");
    sample.id = "glyph-sample";
    sample.textContent = "Il1O0 äöüß é ± × ≤ ≥ 1.25 mm³ αβγ ἀ";
    document.body.append(sample);
    await document.fonts.ready;
  });
  const session = await page.context().newCDPSession(page);
  await session.send("DOM.enable");
  await session.send("CSS.enable");
  const { root } = await session.send("DOM.getDocument");
  const { nodeId } = await session.send("DOM.querySelector", { nodeId: root.nodeId, selector: "#glyph-sample" });
  const { fonts } = await session.send("CSS.getPlatformFontsForNode", { nodeId });
  expect(fonts).toEqual(expect.arrayContaining([
    expect.objectContaining({ familyName: expect.stringContaining("Atkinson Hyperlegible Next"), isCustomFont: true }),
    expect.objectContaining({ familyName: expect.stringContaining("Noto Sans"), isCustomFont: true }),
  ]));
  expect(fonts.every(font => font.isCustomFont)).toBe(true);
  expect(externalFonts).toEqual([]);
});

test("serves the approved cell, outlined lockups, favicon and app icons", async ({ page, request }, testInfo) => {
  await page.goto("/?storage=temporary");
  await expect(page.locator('link[rel="icon"][type="image/svg+xml"]')).toHaveAttribute("href", "/brand/favicon.svg");
  await expect(page.locator('link[rel="icon"][sizes="any"]')).toHaveAttribute("href", "/brand/favicon.ico");
  await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveAttribute("href", "/brand/app-icon-192.png");
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute("href", "/brand/manifest.webmanifest");

  const cell = await request.get("/brand/logo-cell.svg");
  expect(cell.ok()).toBe(true);
  expect(createHash("sha256").update(await cell.body()).digest("hex"))
    .toBe("1813146e21bd52cc52b4d0319f5a5ca33d2fd7848a9c2ec45c5908b5f5f08d5b");
  const manifestResponse = await request.get("/brand/manifest.webmanifest");
  const manifest = await manifestResponse.json();
  expect(manifest).toMatchObject({
    name: "PathoDesk",
    icons: [192, 512].map(size => ({ src: `app-icon-${size}.png`, sizes: `${size}x${size}`, purpose: "any" })),
  });
  const vectors = ["horizontal", "horizontal-dark", "stacked", "monochrome", "wordmark"];
  for (const variant of vectors) {
    const response = await request.get(`/brand/logo-${variant}.svg`);
    expect(response.ok()).toBe(true);
    const svg = await response.text();
    expect(svg).toContain("Atkinson Hyperlegible Next 2.001, weight 700");
    expect(svg).not.toMatch(/<(?:text|tspan)\b/);
  }
  const sizes = await page.evaluate(async variants => {
    const assets: [string, number][] = [
      ...variants.map((variant): [string, number] => [`logo-${variant}.svg`, 0]),
      ["favicon.svg", 0], ["favicon.ico", 0],
      ...[192, 512, 1024].map((size): [string, number] => [`logo-cell-${size}.png`, size]),
      ...[192, 512].map((size): [string, number] => [`app-icon-${size}.png`, size]),
    ];
    const gallery = document.createElement("section");
    gallery.setAttribute("aria-label", "Standalone brand assets");
    for (const variant of variants) {
      const tile = document.createElement("div");
      tile.style.backgroundColor = variant === "horizontal-dark" ? "#1b2d52" : "#fff";
      const image = new Image();
      image.src = `/brand/logo-${variant}.svg`;
      image.alt = variant;
      image.style.cssText = "width: 350px; max-width: 100%; height: auto; display: block";
      tile.append(image);
      gallery.append(tile);
    }
    document.body.append(gallery);
    return Promise.all(assets.map(async ([name, expected]) => {
      const image = new Image();
      image.src = `/brand/${name}`;
      await image.decode();
      return { name, expected, width: image.naturalWidth, height: image.naturalHeight };
    }));
  }, vectors);
  for (const { name, expected, width, height } of sizes) {
    expect(width, name).toBeGreaterThan(0);
    expect(height, name).toBeGreaterThan(0);
    if (expected) expect([width, height], name).toEqual([expected, expected]);
  }
  await page.getByRole("region", { name: "Standalone brand assets" })
    .screenshot({ path: testInfo.outputPath("brand-lockups.png") });
});

test("reading size updates and persists without changing report text or print typography", async ({ page }) => {
  await openExample(page);
  const gross = page.getByLabel("Gross description", { exact: true });
  const diagnosis = page.getByLabel("Diagnosis", { exact: true });
  const previewButton = page.getByRole("button", { name: "Preview report" });
  const preview = page.getByRole("dialog", { name: "Report preview" }).locator(".report-preview");
  const patientIdentifier = await editorMetadataValue(page, "Patient identifier").innerText();
  await expect(diagnosis).toHaveCSS("font-size", "16px");
  await expect(diagnosis).toHaveCSS("font-weight", "400");
  await expect(gross).toHaveCSS("font-size", "16px");
  await previewButton.click();
  await expect(preview).toBeVisible();
  const original = await preview.textContent();
  await page.keyboard.press("Escape");

  for (const [size, pixels] of [["compact", 14], ["large", 19], ["extra-large", 22], ["comfortable", 16], ["extra-large", 22]] as const) {
    await page.getByRole("button", { name: "Settings" }).click();
    await page.getByLabel("Report reading size").selectOption(size);
    await expect(page.locator(".reading-size-sample")).toHaveCSS("font-size", `${pixels}px`);
    await page.getByRole("button", { name: "Done" }).click();
    await expect(gross).toHaveCSS("font-size", `${pixels}px`);
    await expect(diagnosis).toHaveCSS("font-size", `${pixels}px`);
  }
  await page.reload();
  await expect(gross).toHaveCSS("font-size", "22px");
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("button", { name: "Patients" }).click();
  const search = page.getByLabel("Search patients");
  await search.fill(patientIdentifier);
  await search.press("Enter");
  await page.getByRole("listitem").filter({ hasText: patientIdentifier })
    .getByRole("button", { name: "Synthetic Patient One", exact: true }).click();
  await page.getByRole("button", { name: "Open report SYN-2026-001" }).click();
  await expect(gross).toHaveCSS("font-size", "22px");
  await previewButton.click();
  await expect(preview).toHaveCSS("font-size", "14.6667px");
  expect(await preview.textContent()).toBe(original);
  await page.emulateMedia({ media: "print" });
  const print = page.locator(".report-print .report-preview");
  await expect(print).toHaveCSS("font-size", "14.6667px");
  await expect(print.locator("h1")).toHaveText("Surgical Pathology Report");
});

test("controls and dialogs reflow at mobile and zoom-equivalent widths", async ({ page }, testInfo) => {
  for (const [width, height] of [[1440, 900], [1280, 800], [768, 900], [720, 450], [320, 640]]) {
    await page.setViewportSize({ width, height });
    await openExample(page);
    await page.getByRole("button", { name: "Settings" }).click();
    await page.getByLabel("Report reading size").selectOption("compact");
    await page.getByRole("button", { name: "Done" }).click();
    await expect(page.getByLabel("Gross description", { exact: true })).toHaveCSS("font-size", "14px");
    const input = page.getByRole("combobox", { name: "Specimen name" });
    await expect(input).toHaveCSS("font-size", "13px");
    await input.fill("gastric antrum biopsy");
    await input.press("ArrowDown");
    await expect(input).toHaveAttribute("aria-activedescendant", /.+/);
    await input.press("Enter");
    await expect(input).toHaveValue("Gastric antrum biopsy");
    if (width === 768) await page.screenshot({ path: testInfo.outputPath("tablet.png") });
    if (width === 320) {
      await page.getByRole("button", { name: "Settings" }).click();
      await page.getByLabel("Report reading size").selectOption("extra-large");
      await page.getByRole("button", { name: "Done" }).click();
      await expect(page.getByLabel("Gross description", { exact: true })).toHaveCSS("font-size", "22px");
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    }
    const trigger = page.getByRole("button", { name: "Open templates for Gross description" });
    expect((await trigger.boundingBox())?.height).toBeGreaterThanOrEqual(44);
    await trigger.click();
    const dialog = page.getByRole("dialog", { name: / template$/ });
    await expect(dialog.getByLabel("Applicable template")).toBeVisible();
    await expect(dialog.getByLabel("Tissue identified at gross examination")).toBeVisible();
    if (width === 320) {
      await expect(dialog.locator(".selected-template-name"))
        .toHaveText("General gastrointestinal mucosal biopsy - gross description");
      await expect(dialog.locator(".selected-template-name")).toBeVisible();
      await page.screenshot({ path: testInfo.outputPath("mobile-template.png") });
      await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
      await dialog.getByLabel("Tissue identified at gross examination").selectOption({ label: "Tissue identified" });
    }
    expect(await dialog.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
    await expect(trigger).toBeFocused();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});

test("clinical headings align with ghost template buttons and every report field resizes independently", async ({ page }, testInfo) => {
  await openExample(page);
  const editor = page.getByRole("region", { name: "Report editor" });
  await expect(editor.getByRole("heading", { name: "Report content" })).toHaveCSS("font-size", "16px");
  await expect(editor.getByRole("heading", { name: "Specimen findings" })).toHaveCSS("font-size", "16px");
  const gross = editor.getByRole("textbox", { name: "Gross description", exact: true });
  const heading = editor.getByRole("heading", { name: "Gross description" });
  const trigger = editor.getByRole("button", { name: "Open templates for Gross description" });
  await expect(heading).toHaveCSS("font-size", "16px");
  await expect(trigger).not.toHaveAttribute("title");
  await expect(trigger).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  const center = async (target: typeof trigger) => {
    const box = (await target.boundingBox())!;
    return box.y + box.height / 2;
  };
  expect(Math.abs(await center(heading) - await center(trigger))).toBeLessThan(1);
  await trigger.hover();
  await expect(trigger).toHaveCSS("background-color", "rgb(247, 247, 248)");
  await expect(page.getByRole("tooltip")).toHaveText("Open gross description template");
  await gross.focus();
  await gross.press("Shift+Tab");
  await expect(trigger).toBeFocused();
  await expect(trigger).toHaveCSS("outline-style", "solid");
  await trigger.press("Enter");
  const template = page.getByRole("dialog", { name: / template$/ });
  await expect(template).toBeVisible();
  if (await template.getByRole("tooltip").isVisible()) await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");
  await expect(template).toBeHidden();

  const micro = editor.getByRole("textbox", { name: "Microscopic description" });
  const paragraph = "Synthetic microscopy shows a tubulovillous architecture, with pseudostratification and intracytoplasmic mucin.";
  await micro.fill(Array.from({ length: 10 }, () => paragraph).join("\n\n"));
  const fields = editor.locator(".report-field textarea");
  await expect(fields).toHaveCount(5);
  for (const field of await fields.all()) {
    const other = (await field.getAttribute("id")) === (await gross.getAttribute("id")) ? micro : gross;
    await expect(field).toHaveCSS("resize", "vertical");
    const otherHeight = (await other.boundingBox())!.height;
    await field.evaluate(el => el.scrollIntoView({ block: "center" }));
    const before = (await field.boundingBox())!;
    const value = await field.inputValue();
    await page.mouse.move(before.x + before.width - 4, before.y + before.height - 4);
    await page.mouse.down();
    await page.mouse.move(before.x + before.width - 4, before.y + before.height + 35, { steps: 6 });
    await page.mouse.up();
    expect((await field.boundingBox())!.height).toBeGreaterThan(before.height + 20);
    expect((await field.boundingBox())!.width).toBe(before.width);
    expect((await other.boundingBox())!.height).toBe(otherHeight);
    await expect(field).toHaveValue(value);
  }
  await page.getByRole("button", { name: /Specimen B/ }).click();
  await expect(micro).not.toHaveValue(new RegExp(paragraph));
  await page.getByRole("button", { name: /Specimen A/ }).click();
  await expect(micro).toHaveValue(new RegExp(paragraph));
  await page.screenshot({ path: testInfo.outputPath("report-hierarchy.png"), fullPage: true });
});

test("interface color pairs meet their text and control contrast thresholds", async ({ page }) => {
  await openExample(page);
  const ratios = await page.evaluate(() => {
    function luminance(color: string) {
      const channels = color.match(/\d+/g)!.slice(0, 3).map(value => {
        const channel = Number(value) / 255;
        return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4;
      });
      return channels[0] * .2126 + channels[1] * .7152 + channels[2] * .0722;
    }
    function contrast(a: string, b: string) {
      const x = luminance(a), y = luminance(b);
      return (Math.max(x, y) + .05) / (Math.min(x, y) + .05);
    }
    function styles(selector: string, pseudo?: string) {
      return getComputedStyle(document.querySelector(selector)!, pseudo);
    }
    const white = styles(".metadata-panel").backgroundColor;
    const field = styles(".specimen-details input");
    const primary = styles(".nav-new");
    const tab = styles(".topbar nav [aria-current]");
    const trigger = styles(".template-trigger");
    const diagnosisSurface = styles('.report-field[data-section="diagnosis"]').backgroundColor;
    const iconSurface = styles(".section-icon");
    const notice = styles(".session-notice");
    return {
      normal: [
        contrast(styles("h1").color, styles("html").backgroundColor),
        contrast(styles(".workspace-subtitle").color, styles("html").backgroundColor),
        contrast(styles(".pathodesk-logo").color, white),
        contrast(primary.color, primary.backgroundColor),
        contrast(tab.color, tab.backgroundColor),
        contrast(field.color, field.backgroundColor),
        contrast(styles(".report-field textarea", "::placeholder").color, white),
        contrast(notice.color, notice.backgroundColor),
      ],
      largeAndControls: [
        contrast(styles(".pathodesk-logo__desk").color, white),
        contrast(field.borderColor, white),
        contrast(field.borderColor, diagnosisSurface),
        contrast(trigger.color, diagnosisSurface),
        contrast(trigger.color, white),
        contrast(iconSurface.color, iconSurface.backgroundColor),
      ],
    };
  });
  expect(Math.min(...ratios.normal)).toBeGreaterThanOrEqual(4.5);
  expect(Math.min(...ratios.largeAndControls)).toBeGreaterThanOrEqual(3);
});
