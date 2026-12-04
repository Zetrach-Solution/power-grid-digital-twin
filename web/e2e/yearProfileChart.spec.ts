import { expect, test } from "./base";
import { openingStation } from "./helpers";

// The year profile is drawn by the chart library (Zetrach-Solution/power-grid-dt-history#1513): it is a named image with the chart inside it, the same axis labels as before, and the library is fetched only when the card first
// shows, so the headroom map of the national opening loads none of it.

test("the year profile is drawn by the chart library, named, with its axis, and the library is not fetched before the card shows", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "one width is enough: the chart fills its box");
  await page.setViewportSize({ width: 1440, height: 900 });
  const fetched: string[] = [];
  page.on("request", (r) => {
    if (/echarts|zrender/.test(r.url())) fetched.push(r.url());
  });
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await page.waitForTimeout(1500);
  expect(fetched).toHaveLength(0);

  await page.goto(`/map?layer=headroom&lang=en&st=${await openingStation()}`);
  const card = page.getByTestId("year-profile-card");
  await card.scrollIntoViewIfNeeded();
  const chart = card.getByTestId("year-profile");
  await expect(chart).toHaveAttribute("data-drawn", "true");
  await expect(chart).toHaveAttribute("role", "img");
  await expect(chart).toHaveAccessibleName(/\S/);
  const svg = chart.locator("svg").first();
  await expect(svg).toBeVisible();
  // The value axis carries its unit, and the horizontal axis its three hour marks.
  await expect(chart.locator("text", { hasText: /^MW$/ })).toHaveCount(1);
  // ("0" is on both axes.)
  for (const [mark, n] of [
    ["0", 2],
    ["4,380", 1],
    ["8,760", 1],
  ] as const)
    await expect(chart.locator("text", { hasText: new RegExp(`^${mark}$`) })).toHaveCount(n);
  expect(fetched.length).toBeGreaterThan(0);
  // The band, the median and the ring are drawn: paths for the tinted band and the line, one symbol for the lowest hour.
  expect(await svg.locator("path").count()).toBeGreaterThanOrEqual(2);
});
