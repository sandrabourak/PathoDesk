import { expect, test } from "@playwright/test";

test("branding follows the existing workspace, compact navigation and sign-in layouts", async ({ page }, testInfo) => {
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
  for (const [label, value] of [
    ["Hematoxylin Light", "hematoxylin-light"], ["Hematoxylin Dark", "hematoxylin-dark"],
    ["Eosin Light", "eosin-light"], ["Eosin Dark", "eosin-dark"],
  ]) {
    const settings = page.getByRole("dialog", { name: "Settings" });
    await settings.getByRole("radio", { name: label }).check();
    await expect(page.locator("html")).toHaveAttribute("data-appearance", value);
    await settings.getByRole("button", { name: "Done" }).click();
    const home = page.getByRole("link", { name: "PathoDesk", exact: true });
    await expect(home).toBeVisible();
    const mark = home.locator("img");
    await expect(mark).toHaveAttribute("src", "/brand/pathodesk-horizontal.svg");
    const aspectRatio = await mark.evaluate(async (image: HTMLImageElement) => {
      await image.decode();
      const { width, height } = image.getBoundingClientRect();
      return width / height;
    });
    expect(aspectRatio).toBeCloseTo(680 / 180, 2);
    await capture(value);
    if (value !== "eosin-dark") await page.getByRole("button", { name: "Settings", exact: true }).click();
  }
  await page.goto("/component-playground");
  await page.getByRole("button", { name: "Case workspace" }).click();
  const workspace = page.getByRole("region", { name: "Synthetic case workspace" });
  const workspaceLogo = workspace.getByRole("img", { name: "PathoDesk" });
  await expect(workspaceLogo).toHaveAttribute("src", "/brand/pathodesk-horizontal.svg");
  await capture("expanded-navigation");
  await workspace.getByRole("button", { name: "Toggle sidebar" }).click();
  await expect(workspace.getByRole("list", { name: "Navigation example" })).toBeHidden();
  await expect(workspaceLogo).toHaveAttribute("src", "/brand/pathodesk-monogram.svg");
  await capture("collapsed-navigation");
  await page.route("**/api/auth/session", route => route.fulfill({ status: 401, json: {} }));
  await page.goto("/reports?storage=temporary");
  await expect(page.getByRole("link", { name: "Sign in", exact: true })).toBeVisible();
  await expect(page.getByRole("img", { name: "PathoDesk", exact: true })).toHaveCount(1);
  await expect(page.getByRole("img", { name: "PathoDesk", exact: true })).toHaveAttribute("src", "/brand/pathodesk-horizontal.svg");
  await capture("sign-in");
  await page.setViewportSize({ width: 320, height: 640 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await capture("sign-in-narrow");
  expect(assetErrors).toEqual([]);
});
