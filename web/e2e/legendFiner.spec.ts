import { expect, test } from "./base";
import { open, openKey, show } from "./helpers";

// The line "finer near zero" and the quarter ticks belong to a legend that really draws the square-root scale, the net-flow station dots'. The wash of the service areas is linear, and the headroom legend has
// its own ramp: neither shows them.

test("the net-flow dots' legend has true-value ticks and no finer-near-zero line: that sentence is the Method page's", async ({
  page,
}) => {
  await open(page, "/map?lang=en");
  await openKey(page);
  await expect(page.getByTestId("legend-quarter-neg")).toHaveCount(1);
  await expect(page.getByTestId("legend-quarter-pos")).toHaveCount(1);
  await expect(page.getByTestId("legend-finer")).toHaveCount(0);
});

test("with the service-area wash on, the legend is linear: no quarter ticks, no finer-near-zero line", async ({
  page,
}) => {
  await open(page, "/map?lang=en");
  await show(page, "function");
  await page.getByTestId("layer-service-areas").check();
  await show(page, "map");
  await openKey(page);
  await expect(page.getByTestId("legend-ends")).toBeVisible();
  await expect(page.getByTestId("legend-quarter-neg")).toHaveCount(0);
  await expect(page.getByTestId("legend-quarter-pos")).toHaveCount(0);
  await expect(page.getByTestId("legend-finer")).toHaveCount(0);
});

test("the headroom legend never shows the finer-near-zero line or the quarter ticks", async ({ page }) => {
  await open(page, "/map?layer=headroom&lang=en");
  await openKey(page).catch(() => undefined);
  await expect(page.getByTestId("legend-finer")).toHaveCount(0);
  await expect(page.getByTestId("legend-quarter-neg")).toHaveCount(0);
});

test("how to read this map goes to the Method section on the colours, which carries the sentence", async ({ page }) => {
  await open(page, "/map?lang=en");
  await openKey(page);
  await expect(page.getByTestId("legend-method-link")).toHaveAttribute("href", /\/docs\/method\?lang=en#map-colours$/);
  await page.goto("/docs/method?lang=en#map-colours");
  await expect(page.getByTestId("method-colours")).toBeInViewport();
  await expect(page.getByTestId("method-colours")).toContainText("Colour steps are finer near zero");
});

test("at 1440 x 900 the open net-flow legend body is at most 130 px tall", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the 1440 px window is the desktop's");
  await open(page, "/map?lang=en");
  await openKey(page);
  const box = (await page.getByTestId("legend-body").boundingBox())!;
  expect(box.height).toBeLessThanOrEqual(130);
});
