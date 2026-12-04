import { expect, test, type Page } from "./base";
import { open, setSlider, show } from "./helpers";

// The product designer's integrity walk of 2026-10-29: what overlapped, what was too short, what was covered. Each case measures the boxes the eye would compare.
// The viewport is set here, so these run in the desktop project only.
const box = async (page: Page, id: string) => {
  const b = await page.getByTestId(id).boundingBox();
  expect(b, id).not.toBeNull();
  return b!;
};
const overlap = (a: { x: number; y: number; width: number; height: number }, b: typeof a) =>
  a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

// eslint-disable-next-line no-empty-pattern
test.beforeEach(({}, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
});

for (const route of ["/map", "/map?layer=headroom"])
  for (const width of [1100, 1280, 1440])
    test(`the search never hides the legend: ${route} at ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await open(page, `${route}${route.includes("?") ? "&" : "?"}lang=ja`);
      await page.waitForTimeout(400);
      const toggle = page.getByTestId("legend-toggle");
      // Closed (the pill) or open (the box above it), the legend and the search do not overlap.
      const apart = async (when: string) => {
        const search = await box(page, "map-search");
        // The pill is always there; the open body too where the key is open.
        for (const id of ["legend-toggle", "legend-body"]) {
          if (!(await page.getByTestId(id).isVisible())) continue;
          const legend = await box(page, id);
          expect(
            overlap(legend, search),
            `${route} ${width} ${when} ${id}: legend ${JSON.stringify(legend)} search ${JSON.stringify(search)}`,
          ).toBe(false);
        }
      };
      await apart("as it opens");
      await toggle.click();
      await apart("after the key is toggled");
    });

test("the headroom card: the lowest hour has its label and date on the left and the value alone on the right; a build date reads in the language's form", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1100, height: 800 });
  await open(page, "/map?layer=headroom&lang=ja");
  await show(page, "display");
  const when = await box(page, "lowest-when");
  const value = await box(page, "lowest");
  expect(overlap(when, value)).toBe(false);
  expect(value.x).toBeGreaterThan(when.x);
  await expect(page.getByTestId("lowest")).toHaveText(/^-?[\d.,]+\s*MW$/);
  await expect(page.getByTestId("as-of")).toHaveText("推計の作成日:2024年4月1日"); // cjk-ok: ja-ui
  // The strip's link reads as its label only; the slug is not on screen.
  const link = page.getByTestId("strip-caveat-link-button");
  await expect(link).not.toContainText("headroom-indicative");
});

test("the time region at 1024x768 takes at most 40% of the content height and the map keeps 250 px", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto("/map");
  await expect(page.getByTestId("time-region")).toBeVisible();
  const time = await page.getByTestId("frame-time").boundingBox();
  const map = await page.getByTestId("map-canvas-area").boundingBox();
  const module = await page.getByTestId("frame-main").boundingBox();
  expect(time!.height).toBeLessThanOrEqual(module!.height * 0.4);
  expect(map!.height).toBeGreaterThanOrEqual(250);
});

test("the tablet split follows the height: the time region fits its content and a tall tablet gives the display the rest", async ({
  page,
}) => {
  await page.setViewportSize({ width: 768, height: 1024 });
  await open(page, "/map");
  await expect(page.getByTestId("time-region")).toBeVisible();
  const time = await page.getByTestId("time-region").boundingBox();
  const display = await page.getByTestId("display-region").boundingBox();
  const map = await page.getByTestId("map-canvas-area").boundingBox();
  expect(time!.height).toBeLessThan(260);
  // The budget was 250 before both not-drawn notes stood under the map on every width; it is 240 now.
  expect(map!.height).toBeGreaterThanOrEqual(240);
  // The display keeps room to read and scrolls past it (the map has 55% of the height between the tabs and the footer).
  expect(display!.height).toBeGreaterThanOrEqual(200);
});

test("a change in the viewport height on a tablet keeps the map: the same canvas, not a new one", async ({ page }) => {
  await page.setViewportSize({ width: 768, height: 1024 });
  await open(page, "/map");
  await expect(page.getByTestId("time-region")).toBeVisible();
  const canvas = page.getByTestId("map-canvas-area").locator("canvas").first();
  await canvas.evaluate((c) => c.setAttribute("data-kept", "yes"));
  // The on-screen keyboard, a rotation within the tablet range or a collapsing toolbar all change the height.
  await page.setViewportSize({ width: 768, height: 720 });
  // A resize alone does not re-render the workbench; a step of the time cursor does, which is what re-measured and re-keyed the split before.
  await setSlider(page, 3000);
  await page.waitForTimeout(500);
  await expect(canvas).toHaveAttribute("data-kept", "yes");
  await page.setViewportSize({ width: 768, height: 1024 });
  await setSlider(page, 4000);
  await page.waitForTimeout(500);
  await expect(canvas).toHaveAttribute("data-kept", "yes");
});
