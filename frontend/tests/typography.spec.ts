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
  await expect(wordmark.locator(".pathodesk-logo")).toHaveCSS("height", "26px");
  await expect(wordmark.locator("img")).toHaveAttribute("src", "/brand/pathodesk-horizontal.svg");
  await expect(wordmark.locator("img")).toHaveAttribute("alt", "");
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

test("serves the approved monogram, outlined lockup, favicon and app icons", async ({ page, request }) => {
  await page.goto("/?storage=temporary");
  await expect(page.locator('link[rel="icon"][type="image/svg+xml"]')).toHaveAttribute("href", "/brand/favicon-v2.svg");
  await expect(page.locator('link[rel="icon"][sizes="any"]')).toHaveAttribute("href", "/brand/favicon-v2.ico");
  await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveAttribute("href", "/brand/apple-touch-icon-v2.png");
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute("href", "/brand/manifest.webmanifest");

  const monogram = await request.get("/brand/pathodesk-monogram.svg");
  expect(monogram.ok()).toBe(true);
  expect(createHash("sha256").update(await monogram.body()).digest("hex"))
    .toBe("0c374ba0749cd837aead8ec2506539bc3a8b99bd18d89b9e0b05b719b82c33dc");
  const manifestResponse = await request.get("/brand/manifest.webmanifest");
  const manifest = await manifestResponse.json();
  expect(manifest).toMatchObject({
    name: "PathoDesk",
    icons: [192, 512].map(size => ({ src: `app-icon-v2-${size}.png`, sizes: `${size}x${size}`, purpose: "any" })),
  });
  const response = await request.get("/brand/pathodesk-horizontal.svg");
  expect(response.ok()).toBe(true);
  const svg = await response.text();
  expect(svg).toContain("Atkinson Hyperlegible Next 2.001, weight 700");
  expect(svg).toContain('<g fill="#1B2D52">');
  expect(svg).toContain('<g fill="#4C5BA8">');
  expect(svg).not.toMatch(/<(?:text|tspan|script|foreignObject)\b/);
  const sizes = await page.evaluate(async () => {
    const assets: [string, number, number][] = [
      ["pathodesk-horizontal.svg", 680, 180], ["pathodesk-monogram.svg", 818, 732],
      ["favicon-v2.svg", 0, 0], ["favicon-v2.ico", 0, 0],
      ["apple-touch-icon-v2.png", 180, 180], ["app-icon-v2-192.png", 192, 192], ["app-icon-v2-512.png", 512, 512],
    ];
    return Promise.all(assets.map(async ([name, expectedWidth, expectedHeight]) => {
      const image = new Image();
      image.src = `/brand/${name}`;
      await image.decode();
      return { name, expectedWidth, expectedHeight, width: image.naturalWidth, height: image.naturalHeight };
    }));
  });
  for (const { name, expectedWidth, expectedHeight, width, height } of sizes) {
    expect(width, name).toBeGreaterThan(0);
    expect(height, name).toBeGreaterThan(0);
    if (expectedWidth) expect(width / height, name).toBeCloseTo(expectedWidth / expectedHeight, 2);
    if (name.endsWith(".png")) expect([width, height], name).toEqual([expectedWidth, expectedHeight]);
  }
});

async function openEditorSettings(page: Page) {
  const showSidebar = page.getByRole("button", { name: "Show sidebar" });
  if (await showSidebar.isVisible()) await showSidebar.click();
  await page.getByRole("button", { name: "Settings" }).click();
}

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
    await openEditorSettings(page);
    await page.getByLabel("Report reading size").selectOption(size);
    await expect(page.locator(".reading-size-sample")).toHaveCSS("font-size", `${pixels}px`);
    await page.getByRole("button", { name: "Done" }).click();
    await expect(gross).toHaveCSS("font-size", `${pixels}px`);
    await expect(diagnosis).toHaveCSS("font-size", `${pixels}px`);
  }
  await page.reload();
  await expect(gross).toHaveCSS("font-size", "22px");
  await page.getByRole("button", { name: "Show sidebar" }).click();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Patients" }).click();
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
    await openEditorSettings(page);
    await page.getByLabel("Report reading size").selectOption("compact");
    await page.getByRole("button", { name: "Done" }).click();
    await expect(page.getByLabel("Gross description", { exact: true })).toHaveCSS("font-size", "14px");
    await page.getByRole("button", { name: "Show specimen details" }).click();
    const input = page.getByRole("combobox", { name: "Specimen name" });
    await expect(input).toHaveCSS("font-size", "13px");
    await input.fill("gastric antrum biopsy");
    await input.press("ArrowDown");
    await expect(input).toHaveAttribute("aria-activedescendant", /.+/);
    await input.press("Enter");
    await expect(input).toHaveValue("Gastric antrum biopsy");
    if (width === 768) await page.screenshot({ path: testInfo.outputPath("tablet.png") });
    if (width === 320) {
      await openEditorSettings(page);
      await page.getByLabel("Report reading size").selectOption("extra-large");
      await page.getByRole("button", { name: "Done" }).click();
      await expect(page.getByLabel("Gross description", { exact: true })).toHaveCSS("font-size", "22px");
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    }
    const trigger = page.getByRole("button", { name: "Open templates for Gross description" });
    expect((await trigger.boundingBox())?.height).toBeGreaterThanOrEqual(34);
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
    await expect.poll(() => page.locator(".shell-workspace").evaluate(el => el.scrollWidth - el.clientWidth))
      .toBeLessThanOrEqual(1);
  }
});

test("clinical headings align with ghost template buttons and every report field resizes independently", async ({ page }, testInfo) => {
  await openExample(page);
  const editor = page.getByRole("region", { name: "Report editor" });
  await expect(page.getByRole("heading", { name: "Report editor", exact: true })).toHaveCSS("font-size", "22px");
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
  await expect(trigger).toHaveCSS("background-color", "rgb(245, 245, 247)");
  await expect(page.getByRole("tooltip")).toHaveText("Open templates for Gross description");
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
  await page.goto("/?storage=temporary");
  const brand = await page.locator(".shell-brand .pathodesk-logo").getAttribute("src");
  await page.getByRole("button", { name: "Open synthetic example" }).click();
  await page.getByRole("button", { name: "Show sidebar" }).click();
  await page.getByRole("button", { name: "Show specimen details" }).click();
  await expect(page.locator(".shell-sidebar nav [aria-current]")).toHaveCSS("background-color", "rgb(226, 232, 247)");
  const ratios = await page.evaluate(async brand => {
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
    const white = styles("html").backgroundColor;
    const field = styles(".specimen-details input");
    const sample = document.createElement("button");
    sample.className = "button primary";
    document.body.append(sample);
    const primary = getComputedStyle(sample);
    const primaryContrast = contrast(primary.color, primary.backgroundColor);
    sample.remove();
    const tab = styles(".shell-sidebar nav [aria-current]");
    const trigger = styles(".template-trigger");
    const diagnosisSurface = styles("html").backgroundColor;
    const iconSurface = styles(".specimen-identity button");
    const notice = styles(".session-notice");
    const logoSvg = new DOMParser().parseFromString(await (await fetch(brand!)).text(), "image/svg+xml");
    const logoColors = Array.from(logoSvg.querySelectorAll("svg > g[fill]"), group => {
      const hex = group.getAttribute("fill")!.slice(1);
      return "rgb(" + [0, 2, 4].map(index => parseInt(hex.slice(index, index + 2), 16)).join(", ") + ")";
    });
    return {
      wordmark: logoColors.map(color => contrast(color, styles(".shell-header").backgroundColor)),
      normal: {
        heading: contrast(styles("h1").color, styles("html").backgroundColor),
        subtitle: contrast(styles(".specimen-tab-name").color, styles("html").backgroundColor),
        primary: primaryContrast,
        selectedNavigation: contrast(tab.color, tab.backgroundColor),
        field: contrast(field.color, field.backgroundColor),
        placeholder: contrast(styles(".report-field textarea", "::placeholder").color, white),
        notice: contrast(notice.color, notice.backgroundColor),
      },
      largeAndControls: [
        contrast(field.borderBottomColor, white),
        contrast(field.borderBottomColor, diagnosisSurface),
        contrast(trigger.color, diagnosisSurface),
        contrast(trigger.color, white),
        contrast(iconSurface.color, white),
      ],
    };
  }, brand);
  for (const [element, ratio] of Object.entries(ratios.normal)) expect(ratio, element).toBeGreaterThanOrEqual(4.5);
  expect(Math.min(...ratios.largeAndControls)).toBeGreaterThanOrEqual(3);
  expect(ratios.wordmark).toHaveLength(2);
  expect(Math.min(...ratios.wordmark)).toBeGreaterThanOrEqual(4.5);
});
