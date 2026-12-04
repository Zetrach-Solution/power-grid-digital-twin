import { expect, test, type Page } from "./base";
import { mapArrives } from "./helpers";

// The map route in the Control frame: the map and the inspector side by side, the time card over the map's foot, and the toolbar's guards.

const box = async (page: Page, id: string) => (await page.getByTestId(id).boundingBox())!;
const overlap = (a: { x: number; y: number; width: number; height: number }, b: typeof a) =>
  a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

test("the net-flow page in the Control frame: the map and the inspector sit side by side, the inspector spans the whole height between the bars, and the time card floats over the map's foot", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the layout is set for a wide screen");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/map?layer=net&lang=en");
  await expect(page.getByTestId("control-canvas")).toBeVisible();
  await expect(page.getByTestId("map-region")).toBeVisible();
  const map = await box(page, "map-region");
  const time = await box(page, "frame-time");
  // The time card floats over the map's foot: inside the map's box, left of the inspector, and the inspector spans the whole height between the bars.
  expect(time.x).toBeGreaterThanOrEqual(map.x - 1);
  expect(time.x + time.width).toBeLessThanOrEqual(map.x + map.width + 1);
  expect(time.y).toBeGreaterThanOrEqual(map.y);
  expect(time.y + time.height).toBeLessThanOrEqual(map.y + map.height + 1);
  const dock = await box(page, "dock-inspector");
  expect(time.x + time.width).toBeLessThanOrEqual(dock.x + 1);
  expect(dock.y).toBeLessThanOrEqual(map.y + 1);
  // The map's own tools are under Display in the toolbar (#349, slice 3).
  await page.getByTestId("display-button").click();
  await expect(page.getByTestId("function-region")).toBeVisible();
  await expect(page.getByTestId("time-region")).toBeVisible();
});

test("the headroom layer has no time panel, and the older routes forward into the one map route with the query and the language kept", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the layout is set for a wide screen");
  await page.goto("/map?layer=headroom&lang=en");
  await mapArrives(page);
  await expect(page.getByTestId("frame-time")).toHaveCount(0);
  for (const [from, layer] of [
    ["/headroom?lang=en&dir=load", "headroom"],
    ["/canvas/headroom?lang=en&dir=load", "headroom"],
    ["/canvas/map?lang=en", "net"],
  ] as const) {
    await page.goto(from);
    // An older route forwards on the page, so the load lands on /canvas/... and the map arrives after the forward.
    await mapArrives(page);
    const u = new URL(page.url());
    expect(u.pathname).toBe("/map");
    expect(u.searchParams.get("layer")).toBe(layer);
    expect(u.searchParams.get("lang")).toBe("en");
  }
});

// A fragment of the search box's placeholder ("ty") showed past the toolbar's right end at 1100 px with a mark set: the toolbar lay over the search. The search sits under the toolbar where the toolbar's measured
// width plus its own would not fit in the map, so a long value, which widens the button, moves it too (1000000 at 1440 px put the toolbar over the search).
// A phone (under 640) has no toolbar.
for (const width of [1440, 1100, 768])
  for (const theme of ["dark", "light"] as const)
    for (const long of [false, true]) {
      test(`the toolbar, its strip and the search do not overlap, and the strip stays inside the map and unclipped, with a mark set: /map?layer=headroom at ${width}, ${theme}, ${long ? "a long value" : "a short value"}`, async ({
        page,
      }, info) => {
        test.skip(info.project.name !== "desktop", "the width is set here");
        await page.setViewportSize({ width, height: 800 });
        await page.addInitScript((t) => localStorage.setItem("pgdt.theme", t), theme);
        await page.goto("/map?layer=headroom&lang=en");
        await expect(page.getByTestId("map-toolbar")).toBeVisible();
        await page.getByTestId("size-mark-button").click();
        await page.getByTestId("size-mark-input").fill(long ? "1000000" : "0.5");
        await page.getByTestId("size-mark-button").click();
        const bar = await box(page, "map-toolbar");
        const search = await box(page, "map-search");
        const strip = await box(page, "size-mark-strip");
        const map = await box(page, "map-region");
        expect(overlap(bar, search), `toolbar ${JSON.stringify(bar)} search ${JSON.stringify(search)}`).toBe(false);
        // The strip (the count line and the caveat) is seen whole: clear of the search, inside the map, and with no text cut.
        expect(overlap(strip, search), `strip ${JSON.stringify(strip)} search ${JSON.stringify(search)}`).toBe(false);
        expect(strip.x, "strip inside the map, left").toBeGreaterThanOrEqual(map.x);
        expect(strip.x + strip.width, "strip inside the map, right").toBeLessThanOrEqual(map.x + map.width + 1);
        const clipped = await page
          .getByTestId("size-mark-strip")
          .evaluate((el) => el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1);
        expect(clipped, "strip text clipped").toBe(false);
      });
    }

// Walk of 2026-11-16 on the served build: at 390 px the opened sheet lay under the map (the search, legend and toolbar painted over it), and the station's card sat below the page's controls, out of sight
// in a 338 px sheet. With a station selected the sheet is over the map and its first content is the station's card.
for (const theme of ["light", "dark"] as const)
  test(`at 390 the station sheet lies over the map and opens on the station's card: ${theme}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the width is set here");
    await page.setViewportSize({ width: 390, height: 844 });
    await page.addInitScript((t) => localStorage.setItem("pgdt.theme", t), theme);
    await page.goto("/map?layer=headroom&lang=en");
    const input = page.getByTestId("map-search-input");
    await input.click();
    await input.fill("Substation A-02");
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    const sheet = page.getByTestId("dock-inspector");
    await expect(sheet).toBeVisible();
    await page.getByTestId("dock-sheet-handle").click();
    const head = page.getByTestId("lowest-and-capacity");
    await expect(head).toBeVisible();
    // The card's first row is in view inside the sheet, not scrolled away below the controls.
    const s = (await sheet.boundingBox())!;
    const h = (await head.boundingBox())!;
    expect(h.y, "headline inside the sheet, top").toBeGreaterThanOrEqual(s.y);
    expect(h.y + h.height, "headline inside the sheet, bottom").toBeLessThanOrEqual(s.y + s.height);
    // And what paints at its centre is the sheet's own content: the topmost element there is inside the sheet.
    const topmostInSheet = await page.evaluate(
      ({ x, y }) => {
        const el = document.elementFromPoint(x, y);
        return !!el?.closest("[data-testid=dock-inspector]");
      },
      { x: h.x + h.width / 2, y: h.y + h.height / 2 },
    );
    expect(topmostInSheet, "the sheet is over the map").toBe(true);
    // The search, over the map, is not over the sheet.
    const s2 = await page.evaluate(
      ({ x, y }) => !!document.elementFromPoint(x, y)?.closest("[data-testid=dock-inspector]"),
      { x: 195, y: s.y + 60 },
    );
    expect(s2, "the sheet's body is topmost").toBe(true);
  });
