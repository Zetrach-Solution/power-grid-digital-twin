import { expect, test } from "./base";
import { captureMap, MAX_INK_SHARE, measure } from "./ink";

// How a mark is drawn, measured on the rendered map by the rule in ink.ts: with most of the selection marked, at an area's zoom (the fixture's few stations do not reach the zoom a ring is drawn from at the national opening), the mark adds no more than 10% of the map canvas's pixels in
// ink (the same view with the mark set minus with none, the rule of Zetrach-Solution/power-grid-dt-history#1462 as the Lead set it).

for (const theme of ["dark", "light"] as const)
  test(`a mark on most of the selection adds no more than 10% of the map's pixels in ink (${theme})`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set here");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.addInitScript((t) => localStorage.setItem("pgdt.theme", t), theme);
    await page.goto("/map?layer=headroom&lang=en&area=AREA_A");
    await expect(page.getByTestId("map-region")).toBeVisible();
    await page.waitForTimeout(1500);
    // The same view with no mark set: the canvas already draws place names and borders in ink-like colours, so the rule is the increase in ink over this.
    const base = await measure(page, await captureMap(page));
    // A size so small that nearly every unit with a value is marked.
    await page.getByTestId("size-mark-button").click();
    await page.getByTestId("size-mark-input").fill("0.001");
    const count = await page.getByTestId("size-mark-count").innerText();
    const [, n, m] = /([\d,]+) of the ([\d,]+)/.exec(count)!.map((x) => Number(x.replace(/,/g, "")));
    expect(n! / m!).toBeGreaterThanOrEqual(0.9);
    await page.getByTestId("size-mark-button").click();
    await page.waitForTimeout(800);
    const set = await measure(page, await captureMap(page));
    const added = (set.ink - base.ink) / set.pixels;
    console.log(
      `${theme}: marked ${n}/${m}, ink ${base.ink} -> ${set.ink} of ${set.pixels}, added ${(100 * added).toFixed(2)}%`,
    );
    // The rings are drawn at all (a measurement of nothing would pass), and add no more than the share the rule allows.
    expect(set.ink).toBeGreaterThan(base.ink);
    expect(added).toBeLessThanOrEqual(MAX_INK_SHARE);
  });
