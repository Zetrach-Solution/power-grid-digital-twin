import { expect, test } from "./base";
import { open, show } from "./helpers";

// The fixes from the project lead's walk: the station charts carry axis ticks and a unit, and the internal audience prints no marker and no English release label.

// The charts are drawn by the chart library: the unit is the text MW once, the value ticks are numbers in the column left of the plot (the plot starts 40 px from the box), and the marks along the
// horizontal axis are numbers or times of day or dates to the right of that column, each a text of the drawn chart.
const chartAxes = async (page: import("@playwright/test").Page, chart: string) => {
  const drawn = page.getByTestId(chart);
  await expect(drawn).toHaveAttribute("data-drawn", "true");
  await expect(drawn.locator("text", { hasText: /^MW$/ })).toHaveCount(1);
  const box = (await drawn.boundingBox())!;
  const marks = await drawn.locator("text", { hasText: /^(-?[\d,]+(\.\d)?|\d{2}:00|\d{1,2}\/\d{1,2})$/ }).all();
  let valueTicks = 0;
  let axisMarks = 0;
  for (const m of marks) {
    const b = (await m.boundingBox())!;
    if (b.x + b.width <= box.x + 40) valueTicks++;
    else axisMarks++;
  }
  expect(valueTicks).toBeGreaterThan(1);
  expect(axisMarks).toBeGreaterThan(1);
};

test("the time dock's chart and the derived duration curve and daily profile carry ticks on both axes and the unit", async ({
  page,
}) => {
  // A two-day window, so the dock's chart is labelled by the hour.
  await open(page, "/map?lang=en&window=1992,2039");
  await show(page, "display");
  const dock = page.getByTestId("dock-chart");
  await expect(dock).toHaveAttribute("data-drawn", "true");
  // The dock's chart names its unit in its caption, with what it draws.
  await expect(page.getByTestId("dock-chart-caption")).toContainText("MW");
  const box = (await dock.boundingBox())!;
  const texts = await dock.locator("text").all();
  let valueTicks = 0;
  let axisMarks = 0;
  for (const m of texts) {
    const b = (await m.boundingBox())!;
    if (b.x + b.width <= box.x + 40) valueTicks++;
    else if (/^(\d{2}:00|\d{1,2} \w{3})$/.test((await m.textContent()) ?? "")) axisMarks++;
  }
  expect(valueTicks).toBeGreaterThan(1);
  expect(axisMarks).toBeGreaterThan(1);
  await show(page, "display");
  await chartAxes(page, "duration-chart");
  await chartAxes(page, "profile-chart");
});

test("the headroom station card's day chart and duration curve carry ticks on both axes and the unit", async ({
  page,
}) => {
  // The headroom map opens with nothing selected, so the address names a station with a value.
  await page.goto("/map?layer=headroom&lang=en&st=AREA_A%2FS02");
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "AREA_A/S02");
  await show(page, "display");
  await chartAxes(page, "day-chart");
  await chartAxes(page, "duration-chart");
});

for (const audience of ["member", "internal"] as const)
  test(`the Japanese ${audience} page prints no missing-copy marker and no English release label`, async ({ page }) => {
    await open(page, `/map?lang=ja${audience === "internal" ? "&audience=internal" : ""}`);
    await expect(page.locator("body")).not.toContainText("[missing copy");
    await expect(page.getByTestId("release")).toHaveCount(0);
  });
