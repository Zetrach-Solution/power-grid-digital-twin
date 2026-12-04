import { expect, test } from "./base";
import { mkdirSync } from "node:fs";
import { open, show } from "./helpers";

// The screenshot set for the eye review: 1440, 1024x768 and 375x812 (the projects), both languages, synthetic fixtures only.
// Pictures go to a folder outside the repository (set SHOTS_DIR); they are for looking at, not for committing.
const dir = process.env.SHOTS_DIR ?? "test-results/screens";

for (const lang of ["ja", "en"] as const) {
  test(`first screen, ${lang}`, async ({ page }, info) => {
    mkdirSync(dir, { recursive: true });
    await page.goto(`/?lang=${lang}`);
    await expect(page.getByTestId("overview")).toBeVisible();
    await page.screenshot({ path: `${dir}/overview-${info.project.name}-${lang}.png` });
    await open(page, `/map?lang=${lang}`);
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${dir}/map-${info.project.name}-${lang}.png` });
    for (const r of ["time", "function", "display"] as const) {
      await show(page, r);
      await page.waitForTimeout(400);
      await page.screenshot({ path: `${dir}/map-${r}-${info.project.name}-${lang}.png` });
    }
    await show(page, "map");
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${dir}/map-open-${info.project.name}-${lang}.png` });
    // Two compared stations, each in its own colour.
    const px = await page.evaluate(() => window.__pgdtMap!.project([136.7, 34.3]));
    await page.keyboard.down("Shift");
    await page.mouse.click(px[0], px[1]);
    await page.keyboard.up("Shift");
    await show(page, "display");
    await page.waitForTimeout(600);
    await page.screenshot({ path: `${dir}/compare-${info.project.name}-${lang}.png` });
  });
}

for (const lang of ["ja", "en"] as const) {
  test(`headroom, ${lang}`, async ({ page }, info) => {
    mkdirSync(dir, { recursive: true });
    await page.goto(`/map?layer=headroom&lang=${lang}`);
    await expect(page.getByTestId("map-region")).toBeVisible(); // the headroom map opens with nothing selected
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${dir}/headroom-map-${info.project.name}-${lang}.png` });
    await show(page, "display");
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${dir}/headroom-display-${info.project.name}-${lang}.png` });
  });
}
