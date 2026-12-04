import { expect, test } from "./base";
import { createFixtureData } from "../src/data/fixture";

// The Designer's walk of the station grid (Zetrach-Solution/power-grid-dt-history#799): what the filters offer, what Back keeps, the card's own link to the map, the area popover.

const open = async (page: import("@playwright/test").Page) => {
  await page.goto("/data/stations?lang=en");
  await expect(page.getByTestId("station-grid")).toBeVisible();
};

test("the municipality list offers only the municipalities of the chosen areas, and a choice outside them is dropped with the area change", async ({
  page,
}, info) => {
  test.skip(info.project.name === "phone", "the filter bar is the wider layouts'");
  const units = (await createFixtureData("member").getBundle()).units;
  const inArea = (a: string) =>
    new Set(units.filter((u) => u.area === a && u.municipality).map((u) => u.municipality!));
  const areas = [...new Set(units.map((u) => u.area))];
  const [a, b] = areas as [string, string];
  const onlyB = [...inArea(b)].find((m) => !inArea(a).has(m));
  const onlyA = [...inArea(a)].find((m) => !inArea(b).has(m));
  expect(onlyA && onlyB, "the fixture has a municipality in each of two areas only").toBeTruthy();
  await open(page);
  await page.getByTestId(`grid-filter-area`).locator("summary").click();
  await page.getByTestId(`grid-area-${a}`).check();
  await page.getByTestId("grid-filter-area").locator("summary").click();
  await page.getByTestId("grid-filter-municipality").locator("summary").click();
  const list = page.getByTestId("grid-filter-municipality");
  await expect(list.getByText(onlyA!, { exact: true })).toBeVisible();
  await expect(list.getByText(onlyB!, { exact: true })).toHaveCount(0);
  // A municipality chosen, then its area un-chosen and another area chosen: the choice goes with the area.
  await list.getByText(onlyA!, { exact: true }).click();
  await page.getByTestId("grid-filter-municipality").locator("summary").click();
  await page.getByTestId("grid-filter-area").locator("summary").click();
  await page.getByTestId(`grid-area-${a}`).uncheck();
  await page.getByTestId(`grid-area-${b}`).check();
  await expect(page.getByTestId("grid-count")).not.toContainText(" 0 of ");
});

test("the area popover shows every area without scrolling", async ({ page }, info) => {
  test.skip(info.project.name === "phone", "the filter bar is the wider layouts'");
  await open(page);
  await page.getByTestId("grid-filter-area").locator("summary").click();
  const panel = page.getByTestId("grid-filter-area").locator("div").first();
  const [scroll, client] = await panel.evaluate((e) => [e.scrollHeight, e.clientHeight]);
  expect(scroll).toBeLessThanOrEqual(client + 1);
});

test("ticked rows are still ticked after Back from the map", async ({ page }, info) => {
  test.skip(info.project.name === "phone", "the side navigation and the table are the wider layouts'");
  const units = (await createFixtureData("member").getBundle()).units;
  await open(page);
  const [a, b] = [units[0]!.key, units[1]!.key];
  await page.getByTestId(`grid-tick-${a}`).check();
  await page.getByTestId(`grid-tick-${b}`).check();
  await page.getByTestId("grid-show-on-map").click();
  await expect(page.getByTestId("map-region")).toBeVisible();
  await page.goBack();
  await expect(page.getByTestId("station-grid")).toBeVisible();
  await expect(page.getByTestId(`grid-tick-${a}`)).toBeChecked();
  await expect(page.getByTestId(`grid-tick-${b}`)).toBeChecked();
  await expect(page.getByTestId("grid-show-on-map")).toContainText("2");
});

test("each phone card has its own link to the map, under the card", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "the cards are the phone's");
  const units = (await createFixtureData("member").getBundle()).units;
  await open(page);
  const link = page.getByTestId(`grid-map-card-${units[0]!.key}`);
  await expect(link).toBeVisible();
  expect((await link.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  const card = await page.getByTestId(`grid-card-${units[0]!.key}`).boundingBox();
  expect((await link.boundingBox())!.y).toBeGreaterThanOrEqual(card!.y + card!.height - 1);
  await link.click();
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-shown", "1");
});

test("in print a heading stays with the block under it", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "print is emulated once");
  await page.goto("/docs/method?lang=en");
  await expect(page.getByTestId("docs")).toBeVisible();
  await page.emulateMedia({ media: "print" });
  const kinds = await page.evaluate(() =>
    [...document.querySelectorAll("h2, h3")].map((h) => getComputedStyle(h).breakAfter),
  );
  expect(kinds.length).toBeGreaterThan(1);
  expect(new Set(kinds)).toEqual(new Set(["avoid"]));
});
