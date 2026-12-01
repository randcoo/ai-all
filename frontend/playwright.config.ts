import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  outputDir: "/tmp/nexa-playwright-results",
  fullyParallel: false,
  use: {
    baseURL: "http://127.0.0.1:5173",
    browserName: "chromium",
    headless: true,
    trace: "retain-on-failure",
    launchOptions: { executablePath: process.env.CHROMIUM_PATH },
  },
  webServer: {
    command: "npm run dev -- --port 5173",
    url: "http://127.0.0.1:5173",
    reuseExistingServer: true,
    timeout: 30_000,
    env: {
      VITE_WORKSPACE_ID: "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d40",
      VITE_API_BASE_URL: process.env.VITE_API_BASE_URL ?? "",
    },
  },
});
