import { expect, test } from "@playwright/test";

test("confirmed notifications are bounded, deduplicated and pause for pointer and keyboard", async ({ page }) => {
  await page.clock.install();
  await page.goto("/component-playground");
  await page.getByRole("button", { name: "Feedback examples" }).click();
  const register = page.getByRole("button", { name: "Confirm sample registration" });
  await register.click();
  const notifications = page.getByRole("list", { name: "Notifications" });
  await expect(register).toBeFocused();
  await register.click();
  await expect(notifications.getByRole("listitem")).toHaveCount(1);
  const complete = page.getByRole("button", { name: "Complete sample task" });
  for (let count = 0; count < 4; count++) await complete.click();
  await expect(notifications.getByRole("listitem")).toHaveCount(3);
  const dismiss = notifications.getByRole("button", { name: "Dismiss notification" });
  await dismiss.first().focus();
  await dismiss.last().hover();
  await page.clock.fastForward(5300);
  await page.clock.runFor(200);
  await expect(notifications.getByRole("listitem")).toHaveCount(2);
  await dismiss.first().press("Enter");
  await page.mouse.move(0, 0);
  await page.clock.runFor(5600);
  await expect(notifications).toBeHidden();
});

test("feedback states preserve input and reflect confirmed recovery across appearances", async ({ page }, testInfo) => {
  const start = new Date();
  await page.clock.install({ time: start });
  await page.clock.pauseAt(new Date(start.getTime() + 1000));
  for (const [appearance, size] of [
    ["hematoxylin-light", "comfortable"], ["hematoxylin-dark", "compact"],
    ["eosin-light", "large"], ["eosin-dark", "extra-large"],
  ]) {
    await page.goto("/component-playground");
    await page.getByLabel("Appearance").selectOption(appearance);
    await page.getByLabel("Reading size").selectOption(size);
    await page.getByRole("button", { name: "Feedback examples" }).click();
    const examples = page.getByRole("region", { name: "Synthetic feedback examples" });
    const text = examples.getByLabel("Example working text");
    await text.fill("Retained synthetic note.");
    await expect(examples.getByText("Unsaved changes")).toBeVisible();
    await page.screenshot({ animations: "disabled", path: testInfo.outputPath(`${appearance}-unsaved-warning-information-empty.png`)});
    const save = examples.getByRole("button", { name: "Save example" });
    const textStyle = () => text.evaluate(el => {
      const style = getComputedStyle(el);
      return { background: style.backgroundColor, color: style.color, opacity: style.opacity, width: style.width,
        height: style.height, padding: style.padding, font: style.font, resize: style.resize };
    });
    const original = await textStyle();
    await save.click();
    await expect(text).toBeEditable();
    expect(await textStyle()).toEqual(original);
    await expect(examples.getByText("Saving…")).toBeVisible();
    await expect(examples.locator('[data-meaning="success"]')).toHaveCount(0);
    await page.screenshot({ animations: "disabled", path: testInfo.outputPath(`${appearance}-pending.png`)});
    await text.fill("Edited while the save was pending.");
    await page.clock.runFor(850);
    await expect(examples.getByText("Unsaved changes")).toBeVisible();
    await expect(text).toHaveValue("Edited while the save was pending.");
    await expect(examples.locator('[data-meaning="success"]')).toHaveCount(0);
    await page.screenshot({ animations: "disabled", path: testInfo.outputPath(`${appearance}-newer-unsaved.png`) });
    await examples.getByLabel("Simulate save failure").check();
    await save.click();
    await page.clock.runFor(850);
    const failure = examples.getByRole("alert");
    await expect(failure).toContainText("Changes could not be saved");
    await expect(text).toHaveValue("Edited while the save was pending.");
    await page.screenshot({ animations: "disabled", fullPage: true, path: testInfo.outputPath(`${appearance}-failure.png`)});
    await save.click();
    await page.clock.runFor(850);
    await expect(failure).toBeVisible();
    await expect(examples.getByText("Save failed", { exact: true })).toBeVisible();
    await expect(examples.getByRole("alert")).toHaveCount(1);
    await examples.getByLabel("Simulate save failure").uncheck();
    await save.click();
    await page.clock.runFor(850);
    const saved = examples.getByText("All changes saved");
    await expect(saved).toBeVisible();
    const emerald = appearance.endsWith("dark") ? "rgb(74, 222, 128)" : "rgb(22, 131, 74)";
    await expect(saved.locator("svg")).toHaveCSS("color", emerald);
    const secondary = await saved.evaluate(el => {
      const sample = document.createElement("span");
      sample.style.color = "var(--text-secondary)";
      el.append(sample);
      const color = getComputedStyle(sample).color;
      sample.remove();
      return color;
    });
    await expect(saved).toHaveCSS("color", secondary);
    await expect(failure).toHaveCount(0);
    await page.screenshot({ animations: "disabled", path: testInfo.outputPath(`${appearance}-recovery.png`)});
    await examples.getByRole("button", { name: "Show loading" }).click();
    await expect(examples.getByText("Searching examples…")).toBeVisible();
    await page.screenshot({ animations: "disabled", path: testInfo.outputPath(`${appearance}-loading.png`)});
    await examples.getByRole("button", { name: "Confirm sample registration" }).click();
    await expect(page.getByRole("list", { name: "Notifications" }).getByRole("listitem")).toHaveCount(1);
    await expect(page.getByRole("list", { name: "Notifications" }).locator(".lucide-circle-check")).toHaveCSS("color", emerald);
    await page.screenshot({ animations: "disabled", path: testInfo.outputPath(`${appearance}-notification.png`)});
    await examples.getByRole("button", { name: "Complete sample task" }).click();
    await page.screenshot({ animations: "disabled", path: testInfo.outputPath(`${appearance}-notifications.png`)});
    await examples.getByRole("button", { name: "Show unavailable results" }).click();
    await expect(examples.getByText("Example results unavailable")).toBeVisible();
    await expect(examples.getByText("No examples match the search.")).toHaveCount(0);
    const contrast = await page.locator(".inline-feedback, .feedback-notification").evaluateAll(rows => rows.map(row => {
      function luminance(rgb: string) {
        return rgb.match(/\d+/g)!.slice(0, 3).map(Number).map(value => value / 255)
          .map(c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4)
          .reduce((sum, channel, index) => sum + channel * [.2126, .7152, .0722][index], 0);
      }
      const style = getComputedStyle(row);
      const glyph = row.querySelector("svg")!;
      const surface = luminance(style.backgroundColor);
      const ratio = (value: string) => {
        const color = luminance(value);
        return (Math.max(color, surface) + .05) / (Math.min(color, surface) + .05);
      };
      return { text: ratio(style.color), icon: ratio(getComputedStyle(glyph).color) };
    }));
    expect(contrast.every(({ text, icon }) => text >= 4.5 && icon >= 3)).toBe(true);
  }
  const visibleNotices = page.getByRole("list", { name: "Notifications" });
  await visibleNotices.getByRole("button", { name: "Dismiss notification" }).last().click();
  await page.clock.runFor(140);
  await expect(visibleNotices.getByRole("listitem")).toHaveCount(1);
  await page.emulateMedia({ reducedMotion: "reduce", forcedColors: "active" });
  await page.setViewportSize({ width: 320, height: 760 });
  await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
  const list = page.getByRole("list", { name: "Notifications" });
  await expect(list).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await expect.poll(async () => {
    const bounds = (await list.boundingBox())!;
    return bounds.x + bounds.width <= 308 && bounds.y >= 0;
  }).toBe(true);
  await page.screenshot({ animations: "disabled", path: testInfo.outputPath("feedback-narrow-forced-colors.png")});
});

test("patient registration notifies only after success and clears on lock", async ({ page }) => {
  let signedIn = true;
  await page.route("**/api/auth/session", route => route.fulfill({ status: signedIn ? 200 : 401, json: {
    id: "synthetic-feedback-user", name: "Synthetic Feedback User", roles: ["Pathologist"], csrf: "fixture",
    permissions: ["patient.read", "patient.register", "case.read", "report.read", "temporary.use"],
  } }));
  let release!: () => void;
  const waiting = new Promise<void>(resolve => { release = resolve; });
  let registered = false;
  await page.route("**/api/patients", async route => {
    if (route.request().method() !== "POST") return route.continue();
    registered = true;
    await waiting;
    return route.continue();
  });
  await page.goto("/?storage=temporary");
  await page.getByRole("link", { name: "Patients", exact: true }).click();
  await page.getByRole("button", { name: "Register new patient" }).click();
  const dialog = page.getByRole("dialog", { name: "Register patient" });
  await dialog.getByLabel("First name", { exact: true }).fill("Synthetic");
  const suffix = crypto.randomUUID().replace(/[^a-f]/g, "").slice(0, 10).padEnd(10, "f");
  await dialog.getByLabel("Last name", { exact: true }).fill(`Feedbackcheck${suffix}`);
  await dialog.getByLabel("Date of birth", { exact: true }).fill("1980-05-12");
  await dialog.getByRole("button", { name: "Register patient", exact: true }).click();
  await expect.poll(() => registered).toBe(true);
  await expect(page.getByRole("list", { name: "Notifications" })).toHaveCount(0);
  release();
  const notifications = page.getByRole("list", { name: "Notifications" });
  await expect(notifications).toContainText("Patient registered successfully.");
  await expect(notifications).not.toContainText("Feedbackcheck");
  expect(await page.evaluate(() => document.scrollingElement!.scrollHeight - document.scrollingElement!.clientHeight)).toBe(0);
  signedIn = false;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(notifications).toHaveCount(0);
});
