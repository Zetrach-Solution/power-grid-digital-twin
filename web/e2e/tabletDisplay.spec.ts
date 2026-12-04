import type { Locator } from "@playwright/test";
import { expect, test } from "./base";
import { open } from "./helpers";

// The Designer's condition on the tablet split (Zetrach-Solution/power-grid-dt-history#1342): in the display region, a selected station's name and its headline value line are inside the region's visible box
// without scrolling; with none selected, the one-line prompt is. Both tablet sizes, both maps.
// eslint-disable-next-line no-empty-pattern
test.beforeEach(({}, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
});

const within = async (display: Locator, line: Locator) => {
  const d = (await display.boundingBox())!;
  const l = await line.boundingBox();
  expect(l, "the line is on the page").not.toBeNull();
  return l!.y >= d.y - 0.5 && l!.y + l!.height <= d.y + d.height + 0.5;
};

for (const [width, height] of [
  [768, 1024],
  [1024, 768],
] as const) {
  test(`net flow at ${width}x${height}: the selected station's name and the list of the selection are inside the display`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await open(page, "/map?lang=en");
    // The drawer is one scrolling frame at this height: the name and the selected substations (the panel's first section; it has no tabs since Zetrach-Solution/power-grid-dt-history#1805, slice 3) are inside its visible
    // box without scrolling.
    const display = page.getByTestId("dock-inspector");
    await expect(page.getByTestId("inspector-name")).toBeVisible();
    const seen = {
      name: await within(display, page.getByTestId("inspector-name")),
      selection: await within(display, page.getByTestId("compared")),
    };
    console.log(width, height, "net", JSON.stringify(seen), (await display.boundingBox())!.height);
    expect(seen).toEqual({ name: true, selection: true });
  });

  test(`headroom at ${width}x${height}: the selected station's name and tabs are inside the display; with none selected the drawer is closed`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await open(page, "/map?layer=headroom&lang=en");
    const display = page.getByTestId("dock-inspector");
    await expect(page.getByTestId("inspector-tabs")).toBeVisible();
    const seen = {
      name: await within(display, page.getByTestId("inspector-name")),
      tabs: await within(display, page.getByTestId("inspector-tabs")),
    };
    console.log(width, height, "headroom", JSON.stringify(seen), (await display.boundingBox())!.height);
    expect(seen).toEqual({ name: true, tabs: true });
    // With none selected the tablet's drawer is closed: the prompt belongs to the wide screen's dock.
    await page.goto("/map?layer=headroom&lang=en");
    await expect(page.getByTestId("map-region")).toBeVisible();
    await expect(page.getByTestId("dock-inspector")).toHaveCount(0);
  });
}
