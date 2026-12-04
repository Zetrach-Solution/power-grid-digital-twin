import { SERVED_COPY } from "../src/data/strings.served";
import { nf, windowEnds } from "../src/lib/time";
import { expect, test } from "./base";
import { open, show } from "./helpers";

// The time dock's derived views (Zetrach-Solution/power-grid-dt-history#1805, slice 2; the Designer's proposal of 2026-11-24, section 3): the day by hour heat map, the duration curve and the daily profile stand side by side under the
// year track, all over the window. After a brush the three change span together and their captions name the window. The heat map is coloured on the map's own scale and outlines the cursor's
// cell. No control chooses between them, and the duration curve has left the right panel: it is drawn once.

const words = (lang: "en" | "ja", key: string) => SERVED_COPY["workbench-controls"]![lang]![key]!;
const VIEWS = ["heat-map", "duration-curve", "daily-profile"] as const;
const windowText = (lang: "en" | "ja", w: [number, number]) =>
  Object.entries(windowEnds(w, lang)).reduce((s, [k, v]) => s.replace(`{${k}}`, v), words(lang, "Window, label"));

/** Brushes the year track from one fraction of its width to another, as a member drags it. */
const brush = async (page: import("@playwright/test").Page, a: number, b: number) => {
  const bed = (await page.getByTestId("window-track-bed").boundingBox())!;
  const y = bed.y + bed.height / 2;
  await page.mouse.move(bed.x + bed.width * a, y);
  await page.mouse.down();
  await page.mouse.move(bed.x + bed.width * ((a + b) / 2), y, { steps: 4 });
  await page.mouse.move(bed.x + bed.width * b, y, { steps: 4 });
  await page.mouse.up();
  const w = await page.getByTestId("time-region").getAttribute("data-window");
  expect(w).toMatch(/^\d+,\d+$/);
  return w!.split(",").map(Number) as [number, number];
};

for (const lang of ["en", "ja"] as const)
  test(`after a brush the three views change span together, and each caption names the window: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the dock's derived views are a wide screen's");
    await open(page, `/map?lang=${lang}`);
    const dock = page.getByTestId("time-region");
    const views = dock.getByTestId("derived-views");
    await expect(views).toBeVisible();
    // Side by side, in one row.
    const tops = await Promise.all(VIEWS.map(async (v) => (await dock.getByTestId(`analysis-${v}`).boundingBox())!.y));
    for (const y of tops) expect(Math.abs(y - tops[0]!)).toBeLessThan(1);
    for (const v of VIEWS) {
      await expect(dock.getByTestId(`analysis-${v}`)).toHaveAttribute("data-window", "0,8759");
      await expect(dock.getByTestId(`analysis-${v}`).getByTestId("analysis-caption")).toContainText(
        windowText(lang, [0, 8759]),
      );
    }
    await expect(dock.getByTestId("heatmap")).toHaveAttribute("data-days", "365");

    const w = await brush(page, 0.3, 0.42);
    // The dock's chart and the three views, read at the same moment, draw the same span.
    await expect(page.getByTestId("dock-chart-frame")).toHaveAttribute("data-window", w.join(","));
    for (const v of VIEWS) {
      await expect(dock.getByTestId(`analysis-${v}`)).toHaveAttribute("data-window", w.join(","));
      await expect(dock.getByTestId(`analysis-${v}`).getByTestId("analysis-caption")).toContainText(
        windowText(lang, w),
      );
    }
    await expect(dock.getByTestId("heatmap")).toHaveAttribute(
      "data-days",
      String(Math.floor(w[1] / 24) - Math.floor(w[0] / 24) + 1),
    );
    // The profile names its statistic in the proposal's wording, in its title.
    await expect(dock.getByTestId("analysis-daily-profile").getByTestId("analysis-title")).toContainText(
      words(lang, "Daily profile, band"),
    );
    // Escape returns the whole year to all of them.
    await page.keyboard.press("Escape");
    for (const v of VIEWS) await expect(dock.getByTestId(`analysis-${v}`)).toHaveAttribute("data-window", "0,8759");
  });

test("the heat map is drawn on the map's own scale and outlines the cursor's cell; a click on a cell moves the cursor and the map", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the dock's derived views are a wide screen's");
  await open(page, "/map?lang=en&t=2005");
  const heat = page.getByTestId("heatmap");
  await expect(page.getByTestId("heatmap-canvas")).toHaveAttribute("data-drawn", "true");
  // The same ends as the map's legend, and the station dots' ramp while the map draws dots.
  const cap = Number(await heat.getAttribute("data-cap"));
  expect(cap).toBeGreaterThan(0);
  await expect(page.getByTestId("legend-ends")).toContainText(`+${nf(cap, "en")}`);
  await expect(heat).toHaveAttribute("data-ramp", "dots");
  // The cursor's cell: its day and its hour of the day.
  const cell = page.getByTestId("heatmap-cursor");
  await expect(cell).toHaveAttribute("data-day", String(Math.floor(2005 / 24)));
  await expect(cell).toHaveAttribute("data-row", String(2005 % 24));
  // A click in the middle of the plot moves the cursor to that cell's hour, and the map follows.
  const map = page.getByTestId("map-region");
  const plot = (await page.getByTestId("heatmap-plot").boundingBox())!;
  await page.mouse.click(plot.x + plot.width * 0.5, plot.y + plot.height * (18.5 / 24));
  await expect.poll(async () => Number(await map.getAttribute("data-hour")) % 24).toBe(18);
  const hour = Number(await map.getAttribute("data-hour"));
  expect(Math.abs(Math.floor(hour / 24) - 182)).toBeLessThanOrEqual(1);
  await expect(cell).toHaveAttribute("data-day", String(Math.floor(hour / 24)));
  await expect(cell).toHaveAttribute("data-row", "18");
});

test("no control chooses between the views, each explains itself behind its info button, and the duration curve is drawn once", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the dock's derived views are a wide screen's");
  await open(page, "/map?lang=en");
  const views = page.getByTestId("derived-views");
  await expect(views).toBeVisible();
  await expect(views.locator("[aria-pressed], [role=radio], [role=tab], [role=tablist], select")).toHaveCount(0);
  for (const [v, key] of [
    ["heat-map", "Heat map, info"],
    ["duration-curve", "Duration curve, info"],
    ["daily-profile", "Daily profile, info"],
  ] as const) {
    await page.getByTestId(`analysis-${v}-info-button`).click();
    const popover = page.getByTestId(`analysis-${v}-info-popover`);
    await expect(popover).toContainText(words("en", key));
    // The dock scrolls inside its own box, so an explanation that reached past its edge would be cut: it stays inside.
    const dock = (await page.getByTestId("time-region").boundingBox())!;
    const box = (await popover.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(dock.x);
    expect(box.x + box.width).toBeLessThanOrEqual(dock.x + dock.width);
    expect(box.y).toBeGreaterThanOrEqual(dock.y);
    await page.keyboard.press("Escape");
    await expect(page.getByTestId(`analysis-${v}-info-popover`)).toHaveCount(0);
  }
  // Moved, not duplicated: the right panel's Profile holds no analysis while the dock draws them.
  await show(page, "display");
  await expect(page.getByTestId("display-region").getByTestId("derived-views")).toHaveCount(0);
  await expect(page.getByTestId("duration-chart")).toHaveCount(1);
  await expect(page.getByTestId("time-region").getByTestId("duration-chart")).toHaveCount(1);
});

test("a shift-click adds the second station's duration curve and profile in its own colour; the heat map stays the highlighted station's", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the dock's derived views are a wide screen's");
  await open(page);
  const map = page.getByTestId("map-region");
  const first = await map.getAttribute("data-selected");
  const px = await page.evaluate(() => window.__pgdtMap!.project([136.7, 34.3]));
  await page.keyboard.down("Shift");
  await page.mouse.click(px[0], px[1]);
  await page.keyboard.up("Shift");
  await expect(map).toHaveAttribute("data-stations", `${first},AREA_B/S06`);
  for (const v of ["duration-curve", "daily-profile"])
    await expect(page.getByTestId(`analysis-${v}`)).toHaveAttribute("data-stations", `${first},AREA_B/S06`);
  const focus = await map.getAttribute("data-selected");
  await expect(page.getByTestId("analysis-heat-map")).toHaveAttribute("data-stations", focus!);
  for (const chart of ["duration-chart", "profile-chart"]) {
    await expect(page.getByTestId(chart)).toHaveAttribute("data-drawn", "true");
    const strokes = await page
      .getByTestId(chart)
      .locator("path[stroke-width='1.6'], path[stroke-width='1.2']")
      .evaluateAll((els) => els.map((e) => e.getAttribute("stroke")));
    expect(new Set(strokes).size, chart).toBe(2);
  }
});

test("where the dock has no room for them, the views follow the figures in the Profile, still over the window", async ({
  page,
}, info) => {
  test.skip(info.project.name === "phone", "the phone's sheet is slice 6");
  if (info.project.name === "desktop") await page.setViewportSize({ width: 1536, height: 639 });
  await open(page, "/map?lang=en&window=2000,2400");
  await expect(page.getByTestId("time-region").getByTestId("derived-views")).toHaveCount(0);
  await show(page, "display");
  const views = page.getByTestId("display-region").getByTestId("derived-views");
  await expect(views).toBeVisible();
  await expect(views).toHaveAttribute("data-window", "2000,2400");
  for (const v of VIEWS)
    await expect(views.getByTestId(`analysis-${v}`).getByTestId("analysis-caption")).toContainText(
      windowText("en", [2000, 2400]),
    );
  await expect(page.getByTestId("duration-chart")).toHaveCount(1);
});
