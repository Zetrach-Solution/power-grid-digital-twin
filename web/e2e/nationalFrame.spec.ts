import { expect, test } from "./base";
import { NATIONAL_BOX } from "../src/lib/geo";
import { OVERFLOW_LIMIT } from "../src/lib/northAnchor";
import { projectStable } from "./helpers";

// The national opening frames the four main islands (the box of stations 30.9 to 45.6 N and 129 to 146 E, the Designer's ruling of 2026-11-18) inside the canvas and filling most of its limiting side as it is
// after layout (the time panel collapsed, the sheet at its peek), at the sizes walked on 2026-11-17. Okinawa and the remote islands are one pan or one area away.
// The basemap file draws land and water from zoom 3, so the national view never goes below it (below, the source draws nothing). On a 235 px canvas (1045x485) the box at zoom 3 is a little
// taller than the canvas, so that size allows the overflow of a fifth of the height; the other sizes keep the whole box inside.
for (const [w, h, over] of [
  [1536, 639, 0],
  [1045, 485, OVERFLOW_LIMIT],
  [390, 844, 0],
] as const)
  for (const layer of ["net", "headroom"] as const)
    test(`at ${w}x${h} the ${layer} map opens with the main islands inside the canvas and filling most of its limiting side`, async ({
      page,
    }, info) => {
      test.skip(info.project.name !== "desktop", "the size is set here");
      test.setTimeout(90_000);
      await page.setViewportSize({ width: w, height: h });
      await page.goto(`/map?layer=${layer}${layer === "net" ? "&series=net" : ""}&lang=en`);
      await expect(page.getByTestId("map-region")).toBeVisible();
      const corners: [number, number][] = [
        [NATIONAL_BOX.west, NATIONAL_BOX.south],
        [NATIONAL_BOX.east, NATIONAL_BOX.north],
      ];
      await expect
        .poll(
          async () => {
            const box = (await page.getByTestId("map-canvas-area").boundingBox())!;
            // The map is settled once, at the first corner; both corners are then projected in one call.
            await projectStable(page, corners[0]!);
            const pts = await page.evaluate((cs) => cs.map((c) => window.__pgdtMap!.project(c)), corners);
            const xs = pts.map((p) => p[0]);
            const ys = pts.map((p) => p[1]);
            const inside = pts.every(
              ([x, y]) =>
                x >= box.x &&
                x <= box.x + box.width &&
                y >= box.y - over * box.height &&
                y <= box.y + box.height * (1 + over),
            );
            // The box fills most of the canvas's limiting dimension: the view is fitted to the box, not to a margin that grew with what lies over the map.
            const fill = Math.max(
              (Math.max(...xs) - Math.min(...xs)) / box.width,
              (Math.max(...ys) - Math.min(...ys)) / box.height,
            );
            return inside && fill >= 0.6;
          },
          { timeout: 20_000 },
        )
        .toBe(true);
    });
