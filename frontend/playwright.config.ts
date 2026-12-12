import { defineConfig } from "@playwright/test";

const python = process.env.PATHODESK_PYTHON ?? "python";
const webPort = Number(process.env.PATHODESK_PLAYWRIGHT_WEB_PORT ?? 15173);
const liveApi = process.env.PATHODESK_PLAYWRIGHT_DISPOSABLE_API;
const apiPort = liveApi ? Number(new URL(liveApi).port) : Number(process.env.PATHODESK_PLAYWRIGHT_API_PORT ?? 18000);
const baseURL = `http://127.0.0.1:${webPort}`;

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  use: {
    baseURL,
    browserName: "chromium",
    channel: process.env.PATHODESK_BROWSER ?? "msedge",
    viewport: { width: 1440, height: 900 },
  },
  webServer: process.env.PATHODESK_PLAYWRIGHT_EXTERNAL_SERVERS === "1" ? undefined : [
    ...liveApi ? [] : [{ command: `"${python}" -m uvicorn auth_fixture:browser_app --factory --app-dir tests --host 127.0.0.1 --port ${apiPort}`, cwd: "..",
      url: `http://127.0.0.1:${apiPort}/api/templates`,
      env: { PATHODESK_ISSUING_AUTHORITIES: JSON.stringify([
        { system: "urn:synthetic:workflow", name: "Synthetic Workflow Hospital" },
      ]) } }],
    { command: "npm run dev -- --bypass-lock", url: baseURL,
      env: { PATHODESK_WEB_PORT: String(webPort), PATHODESK_API_PORT: String(apiPort) } },
  ],
});
