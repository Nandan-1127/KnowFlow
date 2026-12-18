import { defineConfig } from "@playwright/test";

// The app is NOT started by Playwright: it needs Postgres, the API and the Vite dev server (see README.md,
// "End-to-end smoke test"). E2E_BASE_URL overrides the address of the dev server.
export default defineConfig({
  testDir: ".",
  testMatch: "*.spec.ts",
  timeout: 180_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:5173",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
});
