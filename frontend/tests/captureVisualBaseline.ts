import { test, type Page } from "@playwright/test";

export async function captureVisualBaseline(page: Page, name: string) {
  if (test.info().config.metadata.visualBaseline !== true) return;
  await page.evaluate(async () => { await document.fonts.ready; });
  await page.screenshot({ path: test.info().outputPath(name + ".png"), animations: "disabled" });
}
