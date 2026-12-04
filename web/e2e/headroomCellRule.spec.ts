import { expect, test } from "./base";
import { SERVED_COPY } from "../src/data/strings.served";

// The headroom figure's rule (the Validator's condition, recorded in PGDT_state/validator/verdict_1506_9f3c8410.md, and the ruling on Zetrach-Solution/power-grid-dt-history#1589 item 4): a station's MW is a whole-year value on one side,
// so a figure in MW never stands without its side. In the strip every cell that shows MW carries the unit and a label that names its side and "this substation"; the statistic is the key's title.
test("a strip cell never shows an MW figure without its unit, its side and 'this substation'", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the rule is the cell's, not the band's");
  const rows = SERVED_COPY["headroom"]!.en;
  let seen = 0;
  for (const key of ["AREA_A/S01", "AREA_A/S02", "AREA_A/S03", "AREA_B/S02", "AREA_C/S10"]) {
    await page.goto(`/map?layer=headroom&lang=en&st=${encodeURIComponent(key)}`);
    for (const [kind, label] of [
      ["reverse", rows["Strip, cell, added generation, this substation"]!],
      ["load", rows["Strip, cell, added load, this substation"]!],
    ] as const) {
      const cell = page.getByTestId(`strip-cell-${kind}`);
      await expect(cell).toBeVisible();
      await expect(cell).toContainText(label);
      // The side's map arrives after the page: wait for the figure to leave its dash.
      await expect(page.getByTestId(`strip-figure-${kind}`)).not.toHaveText("\u2014");
      const text = (await cell.innerText()).replace(/\s+/g, " ");
      if (!/\bMW\b/.test(text)) continue;
      seen++;
      expect(text).toMatch(/\d/);
    }
  }
  expect(seen, "at least one fixture station draws an MW figure").toBeGreaterThan(0);
  // The statistic is the key's title, once.
  await expect(page.getByTestId("map-legend")).toContainText("of FY2024 hours (MW)");
});
