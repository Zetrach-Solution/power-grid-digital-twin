import { defineConfig } from "@playwright/test";

// Playwright's bundled headless shell (`npx playwright install chromium`, once). Not the installed Chrome: a fresh profile of desktop Chrome on Windows probes the OS password with a logon
// on start-up, and a burst of workers did that dozens of times and locked the host account (2026-11-11). The dev server serves the fixtures; nothing leaves the machine.
export default defineConfig({
  testDir: "e2e",
  // The list reporter keeps the terminal output; the guard fails the run if a test is skipped in every project.
  reporter: [["list"], ["./e2e/skip-guard-reporter.ts"]],
  timeout: 30_000,
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.01 } },
  use: {
    baseURL: "http://127.0.0.1:18950",
    // GPU flags: without them headless Chromium draws in software (about 2 frames a second) and motion cannot be judged. See PGDT_state/product_engineer/instruments.md.
    launchOptions: {
      args: ["--enable-gpu", "--use-angle=d3d11", "--ignore-gpu-blocklist", "--enable-gpu-rasterization"],
    },
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: "npm run dev",
      env: { VITE_BASEMAP_URL: "" },
      url: "http://127.0.0.1:18950",
      reuseExistingServer: false,
      timeout: 60_000,
    },
    // A second build with the basemap on (its tiles are answered by the test), for what only exists where a basemap is drawn: the map's credit.
    {
      command: "npx vite --host 127.0.0.1 --port 18951 --strictPort",
      env: { VITE_BASEMAP_URL: "http://127.0.0.1:18951/tiles/{z}/{x}/{y}.png" },
      url: "http://127.0.0.1:18951",
      reuseExistingServer: false,
      timeout: 60_000,
    },
    // A third build with the self-hosted vector basemap named (the file itself is not served here): for what the build adds to the page, the credit.
    {
      command: "npx vite --host 127.0.0.1 --port 18953 --strictPort",
      env: {
        VITE_BASEMAP_URL: "",
        VITE_BASEMAP_PMTILES_URL: "http://127.0.0.1:18953/basemap/japan_20261112_z13.pmtiles",
      },
      url: "http://127.0.0.1:18953",
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
  projects: [
    { name: "desktop", use: { viewport: { width: 1440, height: 900 } } },
    { name: "tablet", use: { viewport: { width: 1024, height: 768 } } },
    { name: "phone", use: { viewport: { width: 375, height: 812 } } },
  ],
});
