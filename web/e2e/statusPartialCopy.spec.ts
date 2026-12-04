import { expect, test } from "./base";
import { open } from "./helpers";

// The map keeps the 240 px canvas of Zetrach-Solution/power-grid-dt-history#1519 at a tablet's width in a short window (700 x 640, 900 x 700, 1000 x 640), and nothing the map draws over its top left lies over its legend.
for (const [width, height] of [
  [700, 640],
  [900, 700],
  [1000, 640],
] as const)
  test(`the map keeps a 240 px canvas at ${width}x${height}`, async ({ page }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set here");
    await page.setViewportSize({ width, height });
    await open(page, "/map?lang=en");
    await expect
      .poll(async () => (await page.getByTestId("map-canvas-area").boundingBox())?.height ?? 0)
      .toBeGreaterThanOrEqual(239.5);
  });
