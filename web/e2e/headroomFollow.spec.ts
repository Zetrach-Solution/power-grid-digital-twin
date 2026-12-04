import { expect, test, type Page } from "./base";
import { createFixtureData } from "../src/data/fixture";
import { allAreas, mapArrives, pickArea, projectStable, show } from "./helpers";

// S3: the headroom map follows the area and the search. The fixture lays three areas side by side: A, B and C, 1.4 degrees apart.

const view = (page: Page) => page.evaluate(() => window.__pgdtMap!.bounds());
const extentOfArea = async (area: string) => {
  const b = await createFixtureData("member").getBundle();
  const cs = b.units.filter((u) => u.area === area && u.centre).map((u) => u.centre!);
  return {
    w: Math.min(...cs.map((c) => c[0])),
    e: Math.max(...cs.map((c) => c[0])),
    s: Math.min(...cs.map((c) => c[1])),
    n: Math.max(...cs.map((c) => c[1])),
  };
};

/** The view is on the area: its centre is inside the area's extent, every unit of the area is in view, and it is not a country-wide view. */
const onArea = async (page: Page, area: string) => {
  const x = await extentOfArea(area);
  await expect
    .poll(async () => {
      const [w, s, e, n] = await view(page);
      const cx = (w + e) / 2;
      const cy = (s + n) / 2;
      return (
        cx >= x.w &&
        cx <= x.e &&
        cy >= x.s &&
        cy <= x.n &&
        w <= x.w &&
        e >= x.e &&
        s <= x.s &&
        n >= x.n &&
        // Fitted: the tighter of the two dimensions (the pane's shape decides which) is within three extents.
        Math.min((e - w) / (x.e - x.w), (n - s) / (x.n - x.s)) < 3
      );
    })
    .toBe(true);
};

test("an area in the address opens the map on that area", async ({ page }) => {
  await page.goto("/map?layer=headroom&lang=en&area=AREA_B");
  await mapArrives(page);
  await onArea(page, "AREA_B");
});

test("choosing an area moves the map to it, and all areas moves it back", async ({ page }) => {
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await page.waitForTimeout(600);
  const opening = await view(page);
  await show(page, "function");
  await pickArea(page, "AREA_C");
  await show(page, "map");
  await onArea(page, "AREA_C");
  await show(page, "function");
  await allAreas(page);
  await show(page, "map");
  await expect
    .poll(async () => {
      const v = await view(page);
      return v[2] - v[0];
    })
    .toBeGreaterThan((opening[2] - opening[0]) * 0.8);
});

test("a selection outside the new area is cleared; one inside it stays", async ({ page }) => {
  // Two map pages and two area picks: 16-53 s on the CI pool, past the 60 s default when the shards load the host.
  test.slow();
  await page.goto("/map?layer=headroom&lang=en&st=AREA_A%2FS02");
  await mapArrives(page);
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "AREA_A/S02");
  await show(page, "function");
  await pickArea(page, "AREA_B");
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "");
  await page.goto("/map?layer=headroom&lang=en&st=AREA_A%2FS02");
  await mapArrives(page);
  await show(page, "function");
  await pickArea(page, "AREA_A");
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "AREA_A/S02");
});

test("picking a search result centres the map on the substation and selects it", async ({ page }) => {
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await page.getByTestId("map-search-input").fill("AREA_C/S10");
  await page.getByTestId("map-search-result").first().click();
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "AREA_C/S10");
  const u = (await createFixtureData("member").getBundle()).units.find((x) => x.key === "AREA_C/S10")!;
  // The station is put in the middle of the map's area, and stays there when the phone's sheet changes the area's height after the pick. The position is read once the layout has settled
  // (projectStable closes the sheet), and the area is measured in that same layout, so the two never describe different heights.
  await expect
    .poll(async () => {
      const [px, py] = await projectStable(page, u.centre!);
      const box = (await page.getByTestId("map-canvas-area").boundingBox())!;
      return (
        Math.abs(px - (box.x + box.width / 2)) < box.width * 0.35 &&
        Math.abs(py - (box.y + box.height / 2)) < box.height * 0.35
      );
    })
    .toBe(true);
});

test("picking a municipality fits the map to the stations in it", async ({ page }) => {
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const bundle = await createFixtureData("member").getBundle();
  const town = bundle.units.find((u) => u.municipality && u.area === "AREA_B")!.municipality!;
  await page.getByTestId("map-search-input").fill(town);
  await page.getByTestId("map-search-municipality").filter({ hasText: town }).click();
  const here = bundle.units.filter((u) => u.municipality === town && u.centre);
  // The map flies to the municipality: the view is read until the flight has ended there, not after a fixed pause.
  await expect
    .poll(async () => {
      const [w, s, e, n] = await view(page);
      const outside = here.filter(
        (u) => u.centre![0] < w || u.centre![0] > e || u.centre![1] < s || u.centre![1] > n,
      ).length;
      // The view is closer than the whole country, and holds every station of the municipality.
      return { outside, closer: e - w < 3 };
    })
    .toEqual({ outside: 0, closer: true });
  // The panel is still empty: a municipality is not a station.
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "");
});

test("picking a municipality lists its substations in the panel; choosing one opens its card", async ({ page }) => {
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const bundle = await createFixtureData("member").getBundle();
  const town = bundle.units.find((u) => u.municipality && u.area === "AREA_B")!.municipality!;
  const here = bundle.units.filter((u) => u.municipality === town);
  await page.getByTestId("map-search-input").fill(town);
  await page.getByTestId("map-search-municipality").filter({ hasText: town }).click();
  // No dead screen: the panel names the municipality and lists its substations, one button each.
  // On a phone the panel is one tap away, from the bar that names the municipality.
  if (await page.getByTestId("peek").isVisible()) await page.getByTestId("peek").click();
  await expect(page.getByTestId("place-station")).toHaveCount(here.length);
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "");
  await page.getByTestId("place-station").first().click();
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", here[0]!.key);
  await expect(page.getByTestId("place-list")).toHaveCount(0);
});
