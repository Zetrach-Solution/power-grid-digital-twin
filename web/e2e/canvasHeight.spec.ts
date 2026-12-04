import { expect, test } from "./base";
import { openKey, openNational, openNotes } from "./helpers";

// The laptop frame at 1440 x 900 (docs/design/spec-one-fact-one-place.md section 3): the time card floats over the map's foot, so the map takes the whole height of the frame's main
// area, and the card says nothing but the time and its controls (no year strip, no opening line).
test("at 1440x900 the map takes the whole main area and the time card floats inside it", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the width is set here");
  await page.setViewportSize({ width: 1440, height: 900 });
  await openNational(page, "/map?lang=en");
  const canvas = (await page.getByTestId("map-canvas-area").boundingBox())!;
  const main = (await page.getByTestId("frame-main").boundingBox())!;
  expect(canvas.height).toBeGreaterThanOrEqual(main.height - 1);
  if ((await page.getByTestId("frame-scope-bar").boundingBox())!.height <= 50)
    expect(canvas.height).toBeGreaterThanOrEqual(600);
  const card = page.getByTestId("frame-time");
  await expect(card).toHaveAttribute("data-floating", "");
  const box = (await card.boundingBox())!;
  expect(box.height).toBeLessThanOrEqual(110);
  // The card stands inside the map's box, 12 px from its foot.
  expect(box.y).toBeGreaterThanOrEqual(canvas.y);
  expect(box.y + box.height).toBeLessThanOrEqual(canvas.y + canvas.height - 11);
  // Nothing in the card scrolls, and it holds no year strip or opening line.
  expect(await page.getByTestId("time-region").evaluate((e) => e.scrollHeight <= e.clientHeight + 1)).toBe(true);
  await expect(page.getByTestId("opening-line")).toHaveCount(0);
  await expect(page.getByTestId("year-chart")).toHaveCount(0);
  // The legend and the credit stand above the card.
  const legend = (await page.getByTestId("map-legend").or(page.getByTestId("map-legend-chip")).first().boundingBox())!;
  expect(legend.y + legend.height).toBeLessThanOrEqual(box.y + 0.5);
  const credit = (await page.locator(".maplibregl-ctrl-bottom-right").boundingBox())!;
  expect(credit.y + credit.height).toBeLessThanOrEqual(box.y + 0.5);
  // The notes about stations the map does not draw are rows in the legend's body, which opens on a click.
  await openKey(page);
  await expect(page.getByTestId("legend-notes")).toBeVisible();
  await expect(page.getByTestId("map-notes-summary")).toBeVisible();
  await openNotes(page);
  await expect(page.getByTestId("legend-body").getByTestId("map-note-no-area")).toBeVisible();
});
