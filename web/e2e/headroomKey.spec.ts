import { expect, test } from "./base";
import { createFixtureData } from "../src/data/fixture";
import { projectStable } from "./helpers";

// What lies over the map (the search box, the key, the credit) never lies over the fitted stations: the fit leaves the room between each of them and the edge it is nearer to.

for (const lang of ["en", "ja"] as const)
  for (const query of ["", "&area=AREA_B"])
    test(`no fitted station lies under the search box or the key: ${lang}${query ? ", an area chosen" : ", the opening"}`, async ({
      page,
    }) => {
      test.setTimeout(90_000);
      await page.goto(`/map?layer=headroom&lang=${lang}${query}`);
      await expect(page.getByTestId("map-region")).toBeVisible();
      const data = createFixtureData("member");
      const bundle = await data.getBundle();
      const areas = await data.getServiceAreas("");
      // Every corner of a unit's outline counts, not only its label point: the boundary is drawn too.
      const corners = (i: number): [number, number][] => {
        const f = areas.features.find((x) => (x.properties as { i?: number } | null)?.i === i);
        const out: [number, number][] = [];
        const walk = (c: unknown): void => {
          if (Array.isArray(c) && typeof c[0] === "number") out.push(c as [number, number]);
          else if (Array.isArray(c)) c.forEach(walk);
        };
        if (f?.geometry && f.geometry.type !== "GeometryCollection") walk(f.geometry.coordinates);
        return out;
      };
      // The map settles first (it re-fits after it mounts); then every point is projected in one call.
      const first = bundle.units.find((u) => u.centre)!.centre!;
      await projectStable(page, first);
      // The overlays are measured once the map has settled: the toolbar and its strip are measured after the first paint, and the search and the key move with them.
      const over: { x: number; y: number; width: number; height: number }[] = [];
      // The fit keeps the pill and the search box clear; the open key lies over the map and collapses to the pill.
      for (const id of ["map-search", "legend-toggle"]) {
        const b = await page.getByTestId(id).boundingBox();
        if (b && b.width > 0 && b.height > 0) over.push(b);
      }
      expect(over.length).toBeGreaterThanOrEqual(2);
      const points: { key: string; at: [number, number] }[] = [];
      for (const [i, u] of bundle.units.entries()) {
        if (!u.centre || (query && u.area !== "AREA_B")) continue;
        for (const at of [u.centre, ...corners(i)]) points.push({ key: u.key, at });
      }
      const at = await page.evaluate(
        (ps) =>
          ps.map((p) => {
            const [x, y] = window.__pgdtMap!.project(p.at);
            return [x, y] as [number, number];
          }),
        points,
      );
      points.forEach((p, n) => {
        const [x, y] = at[n]!;
        for (const b of over)
          expect(
            x >= b.x && x <= b.x + b.width && y >= b.y && y <= b.y + b.height,
            `${p.key} is under an overlay`,
          ).toBe(false);
      });
    });

test("opening the key never moves the map", async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto("/map?layer=headroom&lang=en&area=AREA_B");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const unit = (await createFixtureData("member").getBundle()).units.find((u) => u.area === "AREA_B" && u.centre)!;
  const before = await projectStable(page, unit.centre!);
  // Opening or closing the key, whichever it starts as, leaves the map where it is.
  await page.getByTestId("legend-toggle").click();
  await page.waitForTimeout(600);
  const after = await projectStable(page, unit.centre!);
  expect(Math.abs(after[0] - before[0])).toBeLessThan(1);
  expect(Math.abs(after[1] - before[1])).toBeLessThan(1);
});

test("a planned frame writes its zoom and the zoom the margins alone allow, and the boxes cost under half a level on the fixture", async ({
  page,
}) => {
  test.setTimeout(90_000);
  // The national opening is framed to the stations' extent by a fixed margin (no measured boxes, so no base zoom); a chosen area is framed by the plan that measures them.
  await page.goto("/map?layer=headroom&lang=en&area=AREA_B");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const box = page.locator("[data-zoom-base]");
  await expect(box).toHaveCount(1);
  await expect
    .poll(async () => {
      const z = Number(await box.getAttribute("data-zoom"));
      const base = Number(await box.getAttribute("data-zoom-base"));
      return base - z;
    })
    .toBeLessThan(0.5);
});

test("on a phone the open key is a sheet above the credit with a close, and never over the search box", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "phone", "the sheet is the chip's open state");
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await expect(page.getByTestId("legend-body")).toBeHidden();
  await page.getByTestId("legend-toggle").click();
  const sheet = (await page.getByTestId("legend-body").boundingBox())!;
  const pane = (await page.getByTestId("map-canvas-area").boundingBox())!;
  const search = (await page.getByTestId("map-search").boundingBox())!;
  expect(sheet.y).toBeGreaterThan(search.y + search.height - 1);
  expect(sheet.y + sheet.height).toBeLessThanOrEqual(pane.y + pane.height);
  await page.getByTestId("legend-toggle").click();
  await expect(page.getByTestId("legend-body")).toBeHidden();
});

test("the key collapses to one small pill and opens again, by click and by keyboard, and the choice lasts for the session on both maps", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "a wide map");
  await page.goto("/map?layer=headroom&lang=en");
  const pill = page.getByTestId("legend-toggle");
  const body = page.getByTestId("legend-body");
  // Closed on a first visit, so the key covers no stations: one pill, 32 px high, with the key word and no figures drawn.
  await expect(body).toBeHidden();
  await expect(pill).toHaveAttribute("aria-expanded", "false");
  // Open by click: the open key is at most 224 px wide.
  await pill.click();
  await expect(body).toBeVisible();
  await expect(pill).toHaveAttribute("aria-expanded", "true");
  expect((await body.boundingBox())!.width).toBeLessThanOrEqual(224.5);
  // Collapse by click.
  await pill.click();
  await expect(body).toBeHidden();
  const b = (await pill.boundingBox())!;
  expect(b.height).toBeCloseTo(32, 0);
  await expect(pill).toContainText("Headroom legend");
  // The choice (closed, here) lasts for the session and is the same on the other map.
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("legend-body")).toBeHidden();
  await expect(page.getByTestId("legend-toggle")).toHaveAttribute("aria-expanded", "false");
  // Each map's chip names its own layer.
  await expect(page.getByTestId("legend-toggle")).toContainText("Net flow legend");
  // Open again by keyboard.
  await page.getByTestId("legend-toggle").focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("legend-body")).toBeVisible();
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("legend-body")).toBeVisible();
});

test("a phone starts with the key closed, and the choice lasts for the session", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "a phone starts closed");
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("legend-toggle")).toBeVisible();
  await expect(page.getByTestId("legend-body")).toBeHidden();
  await page.getByTestId("legend-toggle").click();
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("legend-body")).toBeVisible();
});
