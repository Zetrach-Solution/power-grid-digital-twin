import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";
import { open, projectStable } from "./helpers";

// An area label never sits on the selection ring. The ring of the selected station is 11 px in radius with a 4 px stroke (its outer edge 13 px from the point). The check measures the gap from
// each drawn label's box to that outer edge at the national fit and just below zoom 6, and holds it to the labels' own padding. It waits for the copy that carries the label rows.
const served = Boolean(SERVED_COPY["workbench-controls"]?.en["Map, area label, TEPCO"]);
const RING_OUTER = 13;
const STATION: [number, number] = [136.7, 34.3];

for (const view of [
  { name: "national fit", box: [122.9, 24, 153.9, 45.6] },
  { name: "just below zoom 6", box: [131.5, 32.5, 142, 38.5] },
] as const)
  test(`no area label touches the selection ring: ${view.name}`, async ({ page }, info) => {
    test.skip(info.project.name !== "desktop", "one width is enough");
    test.skip(!served, "the area label rows are not in the served copy yet");
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, "/map?lang=en");
    const at = await projectStable(page, STATION);
    await page.mouse.click(at[0], at[1]);
    await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", /.+/);
    await page.evaluate((b) => window.__pgdtMap!.fitBounds(b as [number, number, number, number]), view.box);
    await page.waitForTimeout(1800);
    const [x, y] = await projectStable(page, STATION);
    const gaps = await page.evaluate(
      ([px, py]) =>
        [...document.querySelectorAll('[data-testid^="national-label-"]')]
          .filter((e) => getComputedStyle(e).visibility !== "hidden")
          .map((e) => {
            const r = e.getBoundingClientRect();
            return Math.hypot(Math.max(r.left - px!, 0, px! - r.right), Math.max(r.top - py!, 0, py! - r.bottom));
          }),
      [x, y],
    );
    const smallest = Math.min(...gaps) - RING_OUTER;
    console.log(`${view.name}: ${gaps.length} labels, smallest gap to the ring's outer edge ${smallest.toFixed(1)} px`);
    expect(smallest).toBeGreaterThanOrEqual(3);
  });
