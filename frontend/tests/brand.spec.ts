import { expect, test } from "@playwright/test";

const light = "/brand/pathodesk-horizontal.svg";
const dark = "/brand/pathodesk-horizontal-dark.svg";
const monogram = "/brand/pathodesk-monogram.svg";
const appearances = [
  ["Hematoxylin Light", "hematoxylin-light", light], ["Hematoxylin Dark", "hematoxylin-dark", dark],
  ["Eosin Light", "eosin-light", light], ["Eosin Dark", "eosin-dark", dark],
] as const;

test("dark logo changes only the two approved lettering fills", async ({ request }) => {
  const [lightResponse, darkResponse] = await Promise.all([request.get(light), request.get(dark)]);
  expect(lightResponse.ok()).toBe(true);
  expect(darkResponse.ok()).toBe(true);
  const original = await lightResponse.text();
  for (const fill of ["#1B2D52", "#4C5BA8"]) expect(original.split(`<g fill="${fill}">`)).toHaveLength(2);
  expect(await darkResponse.text()).toBe(original
    .replace('<g fill="#1B2D52">', '<g fill="#F1F2F6">')
    .replace('<g fill="#4C5BA8">', '<g fill="#8495D8">'));
});

test("branding follows the existing workspace, compact navigation and sign-in layouts", async ({ page }, testInfo) => {
  let saved = { appearance: "hematoxylin-light", reading_size: "comfortable" };
  await page.route("**/api/auth/session", route => route.fulfill({ json: {
    id: "synthetic-brand", name: "Synthetic fixture", csrf: "fixture", roles: ["Pathologist"], workspace_preferences: true,
  } }));
  await page.route("**/api/workspace/preferences", route => {
    if (route.request().method() === "PUT") saved = { ...saved, ...route.request().postDataJSON() };
    return route.fulfill({ json: saved });
  });
  await page.emulateMedia({ colorScheme: "dark" });
  const assetErrors: string[] = [];
  page.on("response", response => {
    if (response.url().includes("/brand/") && !response.ok() && response.status() !== 304) assetErrors.push(response.url());
  });
  page.on("console", message => {
    if (message.type() === "error" && /content security policy|\/brand\//i.test(message.text())) assetErrors.push(message.text());
  });
  const capture = (name: string) => page.screenshot({ animations: "disabled", path: testInfo.outputPath(name + ".png") });
  await page.goto("/?storage=temporary");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  for (const [label, value, asset] of appearances) {
    const settings = page.getByRole("dialog", { name: "Settings" });
    await settings.getByRole("radio", { name: label }).check();
    await expect(page.locator("html")).toHaveAttribute("data-appearance", value);
    await settings.getByRole("button", { name: "Done" }).click();
    const home = page.getByRole("link", { name: "PathoDesk", exact: true });
    await expect(home).toBeVisible();
    const mark = home.locator("img");
    await expect(mark).toHaveAttribute("src", asset);
    await expect(mark).toHaveAttribute("alt", "");
    await expect(mark).toHaveAttribute("aria-hidden", "true");
    await expect(mark).toHaveCSS("height", "26px");
    const aspectRatio = await mark.evaluate(async (image: HTMLImageElement) => {
      await image.decode();
      const { width, height } = image.getBoundingClientRect();
      return width / height;
    });
    expect(aspectRatio).toBeCloseTo(680 / 180, 2);
    if (asset === dark) {
      const { background, ratios } = await mark.evaluate(async (image: HTMLImageElement) => {
        const svg = new DOMParser().parseFromString(await (await fetch(image.src)).text(), "image/svg+xml");
        const background = getComputedStyle(image.closest(".shell-header")!).backgroundColor;
        const luminance = (channels: number[]) => channels.map(channel => channel / 255)
          .map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
          .reduce((sum, channel, index) => sum + channel * [0.2126, 0.7152, 0.0722][index], 0);
        const surface = luminance(background.match(/\d+/g)!.map(Number));
        const ratios = Array.from(svg.querySelectorAll("svg > g[fill]"), group => {
          const foreground = luminance(group.getAttribute("fill")!.slice(1).match(/../g)!.map(pair => parseInt(pair, 16)));
          return (Math.max(foreground, surface) + 0.05) / (Math.min(foreground, surface) + 0.05);
        });
        return { background, ratios };
      });
      expect(ratios).toHaveLength(2);
      for (const ratio of ratios) expect(ratio, `${value} on ${background}`).toBeGreaterThanOrEqual(4.5);
      await testInfo.attach(`${value}-contrast`, { body: JSON.stringify({ background, ratios }), contentType: "application/json" });
    }
    await capture(value);
    if (value !== "eosin-dark") await page.getByRole("button", { name: "Settings", exact: true }).click();
  }
  await expect.poll(() => saved.appearance).toBe("eosin-dark");
  await page.reload();
  await expect(page.getByRole("link", { name: "PathoDesk", exact: true }).locator("img")).toHaveAttribute("src", dark);
  await page.goto("/component-playground");
  await page.getByRole("button", { name: "Case workspace" }).click();
  const workspace = page.getByRole("region", { name: "Synthetic case workspace" });
  const workspaceLogo = workspace.getByRole("img", { name: "PathoDesk" });
  for (const [, value, asset] of appearances) {
    await page.getByLabel("Appearance").selectOption(value);
    await expect(workspaceLogo).toHaveAttribute("src", asset);
    await workspaceLogo.evaluate((image: HTMLImageElement) => image.decode());
    await capture(`${value}-expanded-navigation`);
    const toggle = workspace.getByRole("button", { name: "Toggle sidebar" });
    await toggle.click();
    await expect(workspace.getByRole("list", { name: "Navigation example" })).toBeHidden();
    await expect(workspaceLogo).toHaveAttribute("src", monogram);
    await workspaceLogo.evaluate((image: HTMLImageElement) => image.decode());
    await capture(`${value}-collapsed-navigation`);
    await toggle.click();
  }
  await page.route("**/api/auth/session", route => route.fulfill({ status: 401, json: {} }));
  await page.goto("/reports?storage=temporary");
  await expect(page.getByRole("link", { name: "Sign in", exact: true })).toBeVisible();
  await expect(page.getByRole("img", { name: "PathoDesk", exact: true })).toHaveCount(1);
  await expect(page.getByRole("img", { name: "PathoDesk", exact: true })).toHaveAttribute("src", light);
  await capture("sign-in");
  await page.setViewportSize({ width: 320, height: 640 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await capture("sign-in-narrow");
  expect(assetErrors).toEqual([]);
});
