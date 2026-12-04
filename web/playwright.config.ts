import { defineConfig } from "@playwright/test";
import { PLAIN, PORTS, RASTER, VECTOR } from "./e2e/ports";
import { shardSpecs } from "./e2e/shard";

// Playwright's bundled headless shell (`npx playwright install chromium`, once). Not the installed Chrome: a fresh profile of desktop Chrome on Windows probes the OS password with a logon
// on start-up, and a burst of workers did that dozens of times and locked the host account (2026-11-11). The dev server serves the fixtures; nothing leaves the machine.
export default defineConfig({
  testDir: "e2e",
  // CI's end-to-end shards (.github/workflows/e2e.yml): PGDT_E2E_SHARD=I/N runs the spec files of shard I of N, each file in all three projects (e2e/shard.ts).
  ...shardSpecs(process.env.PGDT_E2E_SHARD),
  // The list reporter keeps the terminal output; the guard fails the run if a test is skipped in every project. In CI an HTML report is written too
  // (playwright-report/, kept by the e2e workflow when a shard fails).
  reporter: [
    ["list"],
    ["./e2e/skip-guard-reporter.ts"],
    ...(process.env.CI ? [["html", { open: "never" }] as const] : []),
  ],
  // The CI pool on ESI has no GPU, so Chromium draws the maps in software. Playwright's default there (half of 64 CPUs, 32 workers) starved every map page
  // past the 30 s timeout (669 failures, 2026-12-03); a map page took 6-8 s on the Windows runner with 12 workers. At 8 workers a map page takes 7-10 s, and
  // the 10 tests that still failed load several map pages in a row or wait 5 s for one: CI gives a test 60 s and an expectation 10 s. Locally the defaults stay.
  // Since the specs run in 8 shards at once (2026-12-04), a fixed 8 workers each put 64 software-drawing browsers on the host, and map pages timed out in
  // five shards. Each shard now takes its container's CPU quota (PGDT_CPUS, set by the runner pool) less two, for the dev server and the test runner.
  timeout: process.env.CI ? 60_000 : 30_000,
  workers: process.env.CI ? Math.max(1, Number(process.env.PGDT_CPUS ?? "6") - 2) : undefined,
  expect: { ...(process.env.CI ? { timeout: 10_000 } : {}), toHaveScreenshot: { maxDiffPixelRatio: 0.01 } },
  use: {
    baseURL: PLAIN,
    // GPU flags: without them headless Chromium draws in software (about 2 frames a second) and motion cannot be judged. See PGDT_state/product_engineer/instruments.md.
    launchOptions: {
      // d3d11 is Windows's ANGLE backend and exists nowhere else; on Linux Chromium picks its own.
      args: [
        "--enable-gpu",
        ...(process.platform === "win32" ? ["--use-angle=d3d11"] : []),
        "--ignore-gpu-blocklist",
        "--enable-gpu-rasterization",
      ],
    },
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: `npx vite --host 127.0.0.1 --port ${PORTS.plain} --strictPort`,
      env: { VITE_BASEMAP_URL: "" },
      url: PLAIN,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    // A second build with the basemap on (its tiles are answered by the test), for what only exists where a basemap is drawn: the map's credit.
    {
      command: `npx vite --host 127.0.0.1 --port ${PORTS.raster} --strictPort`,
      env: { VITE_BASEMAP_URL: `${RASTER}/tiles/{z}/{x}/{y}.png` },
      url: RASTER,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    // A third build with the self-hosted vector basemap named (the file itself is not served here): for what the build adds to the page, the credit.
    {
      command: `npx vite --host 127.0.0.1 --port ${PORTS.vector} --strictPort`,
      env: {
        VITE_BASEMAP_URL: "",
        VITE_BASEMAP_PMTILES_URL: `${VECTOR}/basemap/japan_20261112_z13.pmtiles`,
      },
      url: VECTOR,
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
