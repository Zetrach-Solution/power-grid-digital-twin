import { createFixtureData, NOT_DRAWN } from "../src/data/fixture";
import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";
import { open, openNational, setSlider, show } from "./helpers";

// The time dock with the selection's year (#349, slice 1; the Designer's proposal of 2026-11-24): one click on a station shows its whole year under the map, above the year track with the
// window and the cursor; a shift-click adds a line in the station's own colour, the colour of its ring on the map; a click in the chart moves the cursor and the map follows; a brush on the track
// changes the chart's span and Escape returns the whole year. The inspector's series controls and charts are gone, so the series are drawn once.

const words = (lang: "en" | "ja", key: string) => SERVED_COPY["workbench-controls"]![lang]![key]!;

for (const lang of ["en", "ja"] as const)
  test(`closed, the dock is the time bar and one line, and the empty panel says what to click: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the dock's chart is a wide screen's");
    await openNational(page, `/map?lang=${lang}`);
    await expect(page.getByTestId("time-region")).toHaveAttribute("data-dock", "closed");
    await expect(page.getByTestId("dock-header")).toHaveCount(0);
    await expect(page.getByTestId("dock-chart")).toHaveCount(0);
    await expect(page.getByTestId("cursor-slider")).toBeVisible();
    await expect(page.getByTestId("window-track-note")).toHaveText(words(lang, "Time dock, empty"));
    await expect(page.getByTestId("inspector-empty-click")).toHaveText(words(lang, "Inspector, empty, click"));
    // What left the panel in the same change.
    for (const id of [
      "drawn-controls",
      "analysis-typical-day",
      "typical-chart",
      "window-day",
      "window-week",
      "detail-chart",
    ])
      await expect(page.getByTestId(id), id).toHaveCount(0);
  });

test("one click on a station shows its whole year in the dock, and the strip's values are those at the cursor", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the dock's chart is a wide screen's");
  await open(page, "/map?lang=en&t=2005");
  const dock = page.getByTestId("dock-chart-frame");
  await expect(page.getByTestId("time-region")).toHaveAttribute("data-dock", "open");
  await expect(dock).toHaveAttribute("data-window", "0,8759");
  await expect(dock).toHaveAttribute("data-mode", "band");
  await expect(page.getByTestId("dock-chart-caption")).toContainText(words("en", "Chart, band"));
  await expect(page.getByTestId("dock-count")).toHaveText("1 substation");
  await expect(page.getByTestId("dock-chart")).toHaveAttribute("data-drawn", "true");
  // The highlighted station's year runs along the track, so the window is not set blind; the cursor is marked on it.
  const spark = page.getByTestId("window-track-spark");
  await expect(spark).toHaveCount(1);
  await expect(page.getByTestId("window-cursor")).toHaveCount(1);
  // The line is drawn by the chart library (#321), as wide and as high as the track, so each day stands over its own stretch of the track; it is hidden from assistive technology,
  // where the handles carry the window.
  await expect(spark).toHaveAttribute("data-drawn", "true");
  await expect(spark.locator("path").first()).toBeAttached();
  const sparkBox = (await spark.boundingBox())!;
  const bedBox = (await page.getByTestId("window-track-bed").boundingBox())!;
  expect(Math.abs(sparkBox.x - bedBox.x)).toBeLessThan(1);
  expect(Math.abs(sparkBox.width - bedBox.width)).toBeLessThan(1);
  expect(Math.abs(sparkBox.y - bedBox.y)).toBeLessThan(1);
  expect(Math.abs(sparkBox.height - bedBox.height)).toBeLessThan(1);
  expect(await spark.evaluate((el) => el.closest("[aria-hidden='true']") !== null)).toBe(true);
  // The strip shows the station's values at the cursor, and the cursor moves them.
  const before = await page.getByTestId("scope-figure-net").innerText();
  expect(before).not.toBe("—");
  await setSlider(page, 3000);
  await expect(page.getByTestId("scope-figure-net")).not.toHaveText(before);
});

test("a shift-click adds a second line in its own colour, the colour of its ring on the map and its swatch", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the dock's chart is a wide screen's");
  await open(page);
  const map = page.getByTestId("map-region");
  const first = await map.getAttribute("data-selected");
  const px = await page.evaluate(() => window.__pgdtMap!.project([136.7, 34.3]));
  await page.keyboard.down("Shift");
  await page.mouse.click(px[0], px[1]);
  await page.keyboard.up("Shift");
  await expect(map).toHaveAttribute("data-stations", `${first},AREA_B/S06`);
  await expect(page.getByTestId("dock-count")).toHaveText("2 substations");
  const frame = page.getByTestId("dock-chart-frame");
  await expect(frame).toHaveAttribute("data-stations", `${first},AREA_B/S06`);
  await expect(frame).toHaveAttribute("data-colours", "--series-5,--series-4");
  await expect(map).toHaveAttribute("data-ring-colours", "--series-5,--series-4");
  expect(
    await page
      .getByTestId("compared")
      .getByTestId("station-swatch")
      .evaluateAll((els) => els.map((e) => e.getAttribute("data-colour"))),
  ).toEqual(["--series-5", "--series-4"]);
  // The two lines are drawn in the two colours.
  const strokes = await page
    .getByTestId("dock-chart")
    .locator("path[stroke-width='1.6'], path[stroke-width='1.2']")
    .evaluateAll((els) => els.map((e) => e.getAttribute("stroke")));
  expect(new Set(strokes).size).toBe(2);
});

test("a brush on the track changes the chart's span in the same step, and Escape returns the whole year", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the dock's chart is a wide screen's");
  await open(page);
  const frame = page.getByTestId("dock-chart-frame");
  const bed = (await page.getByTestId("window-track-bed").boundingBox())!;
  const y = bed.y + bed.height / 2;
  await page.mouse.move(bed.x + bed.width * 0.2, y);
  await page.mouse.down();
  await page.mouse.move(bed.x + bed.width * 0.3, y, { steps: 4 });
  await page.mouse.move(bed.x + bed.width * 0.4, y, { steps: 4 });
  await page.mouse.up();
  const window = await page.getByTestId("time-region").getAttribute("data-window");
  expect(window).toMatch(/^\d+,\d+$/);
  // The chart is x-locked to the window: the same span, read at the same moment.
  await expect(frame).toHaveAttribute("data-window", window!);
  await page.keyboard.press("Escape");
  await expect(frame).toHaveAttribute("data-window", "0,8759");
  await expect(page.getByTestId("time-region")).toHaveAttribute("data-window", "");
});

test("a click in the chart moves the cursor and the map follows; a drag across it sets the window", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the dock's chart is a wide screen's");
  await open(page, "/map?lang=en&t=100");
  const map = page.getByTestId("map-region");
  await expect(map).toHaveAttribute("data-hour", "100");
  const mean = await map.getAttribute("data-frame-mean");
  const plot = (await page.getByTestId("dock-chart-plot").boundingBox())!;
  await page.mouse.click(plot.x + plot.width * 0.5, plot.y + plot.height / 2);
  // The middle of the whole year, give or take a pixel's hours.
  await expect.poll(async () => Number(await map.getAttribute("data-hour"))).toBeGreaterThan(4300);
  expect(Number(await map.getAttribute("data-hour"))).toBeLessThan(4460);
  await expect(map).not.toHaveAttribute("data-frame-mean", mean!);
  await expect(page.getByTestId("dock-chart-cursor")).toHaveCount(1);
  // A drag across the chart is a brush: the window is set, and a window of 8 days or less draws hours.
  await page.mouse.move(plot.x + plot.width * 0.5, plot.y + 10);
  await page.mouse.down();
  await page.mouse.move(plot.x + plot.width * 0.505, plot.y + 10, { steps: 3 });
  await page.mouse.move(plot.x + plot.width * 0.51, plot.y + 10, { steps: 3 });
  await page.mouse.up();
  await expect(page.getByTestId("time-region")).not.toHaveAttribute("data-window", "");
  await expect(page.getByTestId("dock-chart-frame")).toHaveAttribute("data-mode", "hour");
  await expect(page.getByTestId("dock-chart-caption")).toContainText(words("en", "Chart, hourly"));
});

test("below 1100 px the dock is the time bar, and the selection's year heads the Profile instead", async ({
  page,
}, info) => {
  test.skip(info.project.name === "desktop", "the narrow frames");
  await open(page);
  await expect(page.getByTestId("dock-header")).toHaveCount(0);
  await show(page, "display");
  await expect(page.getByTestId("dock-inspector").getByTestId("dock-chart")).toBeVisible();
  await expect(page.getByTestId("dock-chart-frame")).toHaveAttribute("data-window", "0,8759");
  // On a phone there is no Shift key, so the empty panel gives the click alone.
  await page.getByTestId("inspector-close").click();
  if (info.project.name === "phone") await expect(page.getByTestId("inspector-empty-shift")).toHaveCount(0);
});

// The note "not drawn on the map" is a claim about the map: it shows for a station with no point to draw (neither outline nor register position) and for no other, so a station the
// panel calls undrawn never has a dot or a ring on the map (the walk of Zetrach-Solution/power-grid-dt-history#1813 found the fixture's undrawn unit drawn as a dot, with its ring).
test("the panel says a station is not drawn only for a station with no point on the map", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "one width is enough for a claim about the data");
  // A click on every unit's chip, each redrawing the map: past 90 s on the CI pool when the shards load the host. Three times the configured budget, which is larger in CI.
  test.slow();
  const bundle = await createFixtureData("member").getBundle();
  const keys = bundle.units.map((u) => u.key);
  const pointless = bundle.units.filter((u) => u.centre === null).map((u) => u.key);
  expect(pointless).toEqual([NOT_DRAWN]);
  await open(page, `/map?lang=en&st=${keys.map(encodeURIComponent).join(",")}`);
  const chips = page.getByTestId("station-name");
  await expect(chips).toHaveCount(keys.length);
  for (let i = 0; i < keys.length; i++) {
    await chips.nth(i).click();
    await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", keys[i]!);
    await expect(page.getByTestId("not-drawn"), keys[i]).toHaveCount(pointless.includes(keys[i]!) ? 1 : 0);
  }
});
