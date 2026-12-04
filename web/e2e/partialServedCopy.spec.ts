import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";
import { open } from "./helpers";

// A preview whose served copy lags the code must still draw every element with its own words (issue Zetrach-Solution/power-grid-dt-history#1535): the page takes its words from the published copy the build carries,
// so a served copy without the status-bar rows or the inspector's tab labels changes nothing. ?copyWithout= (a development build only) serves a copy without the rows named.
const WITHOUT = "copyWithout=Status%20bar|Inspector,%20tab";

for (const lang of ["en", "ja"] as const)
  for (const width of [700, 900, 1440])
    test(`a served copy without the status-bar rows still draws the claim in its own words at ${width} (${lang})`, async ({
      page,
    }, info) => {
      test.skip(info.project.name !== "desktop", "the size is set here");
      await page.setViewportSize({ width, height: 800 });
      await open(page, `/map?lang=${lang}&${WITHOUT}`);
      await page.waitForTimeout(800);
      const rows = SERVED_COPY["workbench"]![lang]!;
      const claim = page.getByTestId("status-claim");
      await expect(claim).toBeVisible();
      await expect(claim).toHaveText(rows["Status bar, claim"]!);
      expect(await page.content()).not.toContain("[missing copy:");
    });

// The tablet's way to the inspector at all times (docs/design/spec-shell-control.md section 8, the tablet band): the Details panel button at the right end of the map toolbar, drawn
// with its words even where the served copy lacks its two rows. A click opens the drawer (360 px wide, or 90% of the viewport under 720), selecting a station opens it, Escape closes it.
for (const width of [640, 768, 1000, 1099])
  test(`a served copy without the Details panel rows still draws the button, and it opens the drawer at ${width}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set here");
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/map?layer=headroom&lang=en&copyWithout=Toolbar,%20details%20panel");
    await expect(page.getByTestId("map-region")).toBeVisible();
    await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "");
    const rows = SERVED_COPY["workbench"]!.en;
    const button = page.getByTestId("details-button");
    const dock = page.getByTestId("dock-inspector");
    await expect(button).toBeVisible();
    await expect(button).toHaveText(rows["Toolbar, details panel"]!);
    await expect(button).toHaveAttribute("aria-label", rows["Toolbar, details panel, name"]!);
    await expect(dock).toHaveCount(0);
    await button.click();
    await expect(dock).toBeVisible();
    await expect(button).toHaveAttribute("aria-expanded", "true");
    const box = (await dock.boundingBox())!;
    expect(Math.round(box.width)).toBe(width < 720 ? Math.round(width * 0.9) : 360);
    await page.keyboard.press("Escape");
    await expect(dock).toHaveCount(0);
    // Selecting a station opens the drawer by itself; Escape closes it again.
    await page.getByTestId("map-search-input").fill("AREA_A/S02");
    await page.getByTestId("map-search-result").first().click();
    await expect(dock).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dock).toHaveCount(0);
    expect(await page.content()).not.toContain("[missing copy:");
  });
