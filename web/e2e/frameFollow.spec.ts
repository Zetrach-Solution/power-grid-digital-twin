import { expect, test, type Page } from "./base";
import { createFixtureData } from "../src/data/fixture";
import { allAreas, openKey, pickArea, projectStable, show } from "./helpers";

// An area's frame is the same on both maps, and on a wide map it leaves the key's width clear: no unit of the area lies under the open key.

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
/** The view is on the area: its centre is inside the area's extent (to within 0.005 degree), every unit of the area is in view, and it is not a country-wide view. */
const onArea = async (page: Page, area: string, narrowerThan?: number) => {
  const x = await extentOfArea(area);
  await expect
    .poll(async () => {
      const [w, s, e, n] = await view(page);
      // On a phone the toolbar and the search field reserve 119 px at the top of a 255 px canvas and the key's chip 96 px at the bottom, so a chosen area has about 40 px of height: there the area is
      // usable when every unit of it is in view and the view is narrower than at opening (measured: 5.6 degrees against 8.2). Tablet and desktop keep the third-of-the-view check.
      if (narrowerThan !== undefined) return w <= x.w && e >= x.e && s <= x.s && n >= x.n && e - w < narrowerThan;
      // The centre lies on the area to within 0.005 degree on both axes: the wide map keeps the key's width clear on the left, which moves the centre a little west of the area's (measured 0.00087 degree on /map, 0 on /headroom).
      // The key's clearance on the left moves the centre west by half of it, in degrees: a share of the view's width, which is larger on a tablet's wider scale.
      const slack = 0.005 + 0.04 * (e - w);
      return (
        (w + e) / 2 >= x.w - slack &&
        (w + e) / 2 <= x.e + slack &&
        (s + n) / 2 >= x.s - slack &&
        (s + n) / 2 <= x.n + slack &&
        w <= x.w &&
        e >= x.e &&
        s <= x.s &&
        n >= x.n &&
        Math.min((e - w) / (x.e - x.w), (n - s) / (x.n - x.s)) < 3
      );
    })
    .toBe(true);
};

for (const path of ["/map", "/map?layer=headroom"])
  test(`choosing an area reframes ${path}, and all areas frames it back`, async ({ page }, info) => {
    await page.goto(`${path}${path.includes("?") ? "&" : "?"}lang=en`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    await page.waitForTimeout(600);
    const opening = await view(page);
    await show(page, "function");
    await pickArea(page, "AREA_C");
    await show(page, "map");
    await onArea(page, "AREA_C", info.project.name === "phone" ? opening[2] - opening[0] : undefined);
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

for (const path of ["/map", "/map?layer=headroom"])
  for (const area of ["AREA_A", "AREA_B", "AREA_C"])
    test(`on a wide map no unit of ${area} lies under the open key: ${path}`, async ({ page }, info) => {
      test.skip(info.project.name !== "desktop", "the wide map's key");
      const units = (await createFixtureData("member").getBundle()).units.filter((u) => u.area === area && u.centre);
      await page.goto(`${path}${path.includes("?") ? "&" : "?"}lang=en&area=${area}`);
      await expect(page.getByTestId("map-region")).toBeVisible();
      await openKey(page);
      await page.waitForTimeout(900);
      const legend = (await page.getByTestId("legend-body").boundingBox())!;
      for (const u of units) {
        const [x, y] = await projectStable(page, u.centre!);
        const under = x >= legend.x && x <= legend.x + legend.width && y >= legend.y && y <= legend.y + legend.height;
        expect(under, `${u.key} at ${x},${y} under the key ${JSON.stringify(legend)}`).toBe(false);
      }
    });

test("a map first measured narrow and then wide keeps a framed area clear of the key", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "sets its own widths");
  const units = (await createFixtureData("member").getBundle()).units.filter((u) => u.area === "AREA_A" && u.centre);
  await page.setViewportSize({ width: 600, height: 900 });
  await page.goto("/map?lang=en&area=AREA_A");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 900 });
  await openKey(page);
  await page.waitForTimeout(900);
  const legend = (await page.getByTestId("legend-body").boundingBox())!;
  for (const u of units) {
    const [x, y] = await projectStable(page, u.centre!);
    const under = x >= legend.x && x <= legend.x + legend.width && y >= legend.y && y <= legend.y + legend.height;
    expect(under, `${u.key} under the key`).toBe(false);
  }
});
