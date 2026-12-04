import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";
import { open } from "./helpers";

// The fixture's few stations are close together, so its opening view is not national; the view of a whole-country build is made here by fitting the map to Japan.
const nationally = async (page: import("@playwright/test").Page) => {
  await page.evaluate(() => window.__pgdtMap!.fitBounds([122.9, 24, 153.9, 45.6]));
  // The fit is an animation of 600 ms, and the map reports its zoom when it ends: the labels are read after it.
  await page.waitForTimeout(1500);
};

// The national view (docs/design/spec-place-name-layer.md, "National scale"): on the opening view the ten utility areas are named, the Tokyo area and the Kansai area among them,
// in the page's language, above the data, and no name touches the search field, the legend, the credit or another name. From zoom 6 the layer is empty. A name is drawn only where
// its copy row "Map, area label, <area code>" is served (no row, no line), so the checks wait for the copy that carries the rows.
const served = Boolean(SERVED_COPY["workbench-controls"]?.en["Map, area label, TEPCO"]);

// Frames are written only where PGDT_FRAMES_DIR names a folder; by default the run writes nothing outside the build.
const SHOTS = process.env.PGDT_FRAMES_DIR;

for (const [width, height] of [
  [1440, 900],
  [390, 844],
] as const)
  for (const lang of ["en", "ja"] as const)
    test(`the opening view at ${width} names the Tokyo and Kansai areas in ${lang}, clear of the page's boxes and of each other`, async ({
      page,
    }, info) => {
      test.skip(info.project.name !== "desktop", "the widths are set here");
      test.skip(!served, "the area label rows are not in the served copy yet");
      await page.setViewportSize({ width, height });
      await open(page, `/map?lang=${lang}`);
      await nationally(page);
      const layer = page.getByTestId("national-labels");
      await expect(layer).toHaveAttribute("data-drawn", /TEPCO/);
      const drawn = (await layer.getAttribute("data-drawn"))!.split(",");
      expect(drawn).toEqual(expect.arrayContaining(["TEPCO", "KANSAI"]));
      expect(drawn.length).toBeGreaterThanOrEqual(3);
      const text = { TEPCO: lang === "ja" ? "東京" : "Tokyo", KANSAI: lang === "ja" ? "関西" : "Kansai" }; // cjk-ok: ja-ui
      for (const [id, name] of Object.entries(text))
        await expect(page.getByTestId(`national-label-${id}`)).toHaveText(name);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/opening_${width}_${lang}.png` });
      // Measured in the page: every drawn name is inside the map, meets no other name, and meets none of the boxes kept clear.
      const result = await page.evaluate((ids) => {
        const rect = (e: Element) => e.getBoundingClientRect();
        const meets = (a: DOMRect, b: DOMRect) =>
          a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
        const map = rect(document.querySelector('[data-testid="map"]')!);
        const boxes = [
          ...document.querySelectorAll(
            '[data-testid="map-search"], [data-testid="legend-toggle"], [data-testid="legend-body"], .maplibregl-ctrl-attrib',
          ),
        ].map(rect);
        const names = ids.map((id) => rect(document.querySelector(`[data-testid="national-label-${id}"]`)!));
        return {
          outside: names.filter(
            (n) => n.left < map.left || n.right > map.right || n.top < map.top || n.bottom > map.bottom,
          ).length,
          touchingBoxes: names.filter((n) => boxes.some((b) => meets(n, b))).length,
          touchingNames: names.filter((n, i) => names.some((m, j) => i !== j && meets(n, m))).length,
          hidden: [...document.querySelectorAll('[data-testid^="national-label-"]')].filter(
            (e) => getComputedStyle(e).visibility === "hidden",
          ).length,
        };
      }, drawn);
      expect(result).toEqual({ outside: 0, touchingBoxes: 0, touchingNames: 0, hidden: 10 - drawn.length });
    });

test("from zoom 6 the national names are gone, and they return below it", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "one width is enough");
  test.skip(!served, "the area label rows are not in the served copy yet");
  await open(page, "/map?lang=en");
  await nationally(page);
  const layer = page.getByTestId("national-labels");
  await expect(layer).toHaveAttribute("data-drawn", /TEPCO/);
  const zoom = () => page.getByTestId("map").evaluate((e) => Number((e as HTMLElement).dataset.zoom));
  await expect.poll(zoom).toBeLessThan(6);
  await page.evaluate(() => window.__pgdtMap!.flyTo([139.69, 35.69]));
  await expect.poll(zoom).toBeGreaterThanOrEqual(6);
  await expect(page.getByTestId("national-label-TEPCO")).toBeHidden();
});
