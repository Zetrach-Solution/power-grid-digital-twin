import { expect, test } from "./base";
import { SERVED_COPY } from "../src/data/strings.served";
import { openingStation, show } from "./helpers";

// Small fixes from the pre-rehearsal walk: the duration curve's horizontal axis names what it counts.

for (const lang of ["en", "ja"] as const)
  test(`the duration curve's horizontal axis carries its unit: ${lang}`, async ({ page }) => {
    await page.goto(`/map?layer=headroom&lang=${lang}&st=${encodeURIComponent(await openingStation())}`);
    await show(page, "display");
    await expect(page.getByTestId("duration-chart")).toBeVisible();
    await expect(page.getByTestId("axis-x-unit").first()).toHaveText(
      SERVED_COPY["workbench-controls"]![lang]!["Chart axis, hours of the year"]!,
    );
  });
