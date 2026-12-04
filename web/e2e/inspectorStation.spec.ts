import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";

// The Profile at a station (the Designer's walk of Zetrach-Solution/power-grid-dt-history#1607): it carries the station's own chart and nothing that is the scope's, repeats no cell of the strip, and a station with no series of its own
// shows its row rather than an empty axis.
for (const lang of ["en", "ja"] as const) {
  test(`over Japan the Profile opens on what to click, and at a station it carries no sums and no values table: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the width is set here");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/map?lang=${lang}`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    // Over Japan the Profile says what to click (Zetrach-Solution/power-grid-dt-history#1805), and draws no chart of sums: the time dock draws the selection's year.
    await expect(page.getByTestId("inspector-empty-click")).toHaveText(
      SERVED_COPY["workbench-controls"]![lang]!["Inspector, empty, click"]!,
    );
    await expect(page.getByTestId("inspector-empty-shift").locator("kbd")).toHaveText("Shift");
    await expect(page.getByTestId("values")).toHaveCount(0);
    await page.goto(`/map?lang=${lang}&st=AREA_A%2FS02`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    await expect(page.getByTestId("inspector-empty-state")).toHaveCount(0);
    await expect(page.getByTestId("dock-inspector").getByTestId("dock-chart")).toHaveCount(0);
    await expect(page.getByTestId("time-region").getByTestId("dock-chart")).toBeVisible();
    await expect(page.getByTestId("values")).toHaveCount(0);
  });

  test(`a station with no series of its own shows its row in the Profile, and no empty axis or loading state: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the width is set here");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/map?lang=${lang}&st=AREA_A%2FS08`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    await expect(page.getByTestId("no-series")).toHaveText(
      SERVED_COPY["workbench"]![lang]!["Scope bar, station, no series"]!,
    );
    await expect(page.getByTestId("display-region")).toHaveCount(0);
    // The dock draws no line for it.
    await expect(page.getByTestId("dock-chart-frame")).toHaveAttribute("data-stations", "");
  });
}

// On a phone the sheet lies over the map when it is raised, so the map is its own stacking layer there: the credit (above the legend, as the tile terms require) and what the map draws lie
// under the sheet. A desktop and a tablet keep the credit above the legend, so the map is not isolated there.
test("on a phone the map is its own stacking layer under the raised sheet; elsewhere it is not", async ({
  page,
}, info) => {
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const isolation = await page.getByTestId("dock-map").evaluate((e) => getComputedStyle(e).isolation);
  expect(isolation).toBe(info.project.name === "phone" ? "isolate" : "auto");
});
