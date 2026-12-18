import { defineConfig } from "@playwright/test";
import existing from "./playwright.config";

if (process.env.PATHODESK_PLAYWRIGHT_DISPOSABLE_API || process.env.PATHODESK_PLAYWRIGHT_EXTERNAL_SERVERS === "1") {
  throw new Error("Visual baseline capture requires the isolated Playwright fixture servers.");
}

export default defineConfig({
  ...existing,
  testMatch: ["visualBaseline.ts", "clinicalAccess.spec.ts"],
  grep: /synthetic workspace, report|synthetic patient entry|restricted access and ordinary|collaborating on an assigned report/,
  metadata: { visualBaseline: true },
  outputDir: "../local-data/phase131b-captures",
  use: {
    ...existing.use,
    locale: "en-GB",
    timezoneId: "Europe/Berlin",
    deviceScaleFactor: 1,
    trace: "off",
    video: "off",
  },
});
