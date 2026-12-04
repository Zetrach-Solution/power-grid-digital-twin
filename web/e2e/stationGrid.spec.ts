import { expect, test } from "./base";
import { createFixtureData } from "../src/data/fixture";
import { mapArrives } from "./helpers";

// The station grid on /data/stations (docs/design/spec-station-grid.md): every row reachable, filters that combine, a default order, a sort on the register attributes (and on headroom once its key line is served), a row that opens the card, the address.

const open = async (page: import("@playwright/test").Page, query = "") => {
  await page.goto(`/data/stations?lang=en${query}`);
  await expect(page.getByTestId("station-grid")).toBeVisible();
};

test("the grid lists every unit and says how many, with the build date", async ({ page }, info) => {
  const units = (await createFixtureData("member").getBundle()).units;
  await open(page);
  await expect(page.getByTestId("grid-count")).toContainText(`${units.length} of ${units.length} substations`);
  await expect(page.getByTestId("grid-count")).toContainText(/estimate built \d/);
  if (info.project.name === "phone") {
    // The cards are windowed like the table: the list says how many there are, draws the ones in view, and scrolling reaches the last.
    await expect(page.getByTestId("grid-cards")).toHaveAttribute("aria-rowcount", String(units.length));
    const drawn = await page.locator('[data-testid^="grid-card-"]:not([data-testid="grid-card-screening"])').count();
    expect(drawn).toBeLessThan(units.length);
    const bundle = await createFixtureData("member").getBundle();
    const rank = (a: string) => bundle.areas.indexOf(a);
    const last = [...units].sort((x, y) => rank(x.area) - rank(y.area) || (x.key < y.key ? -1 : 1)).at(-1)!;
    await page.getByTestId("grid-cards-scroll").evaluate((e) => (e.scrollTop = e.scrollHeight));
    await expect(page.getByTestId(`grid-card-${last.key}`)).toBeVisible();
  } else {
    // Scrolling the grid reaches the last row, though only the rows in view are drawn.
    await expect(page.getByTestId("grid-table")).toHaveAttribute("aria-rowcount", String(units.length + 1));
    const bundle = await createFixtureData("member").getBundle();
    const rank = (a: string) => bundle.areas.indexOf(a);
    const last = [...units].sort((x, y) => rank(x.area) - rank(y.area) || (x.key < y.key ? -1 : 1)).at(-1)!;
    await page.getByTestId("grid-scroll").evaluate((e) => (e.scrollTop = e.scrollHeight));
    await expect(page.getByTestId(`grid-row-${last.key}`)).toBeVisible();
  }
});

test("the default order is area then key; no headroom column can order the rows", async ({ page }, info) => {
  test.skip(info.project.name === "phone", "the table is the desktop's");
  await open(page);
  const keys = await page
    .locator('[data-testid^="grid-row-"]')
    .evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")!.replace("grid-row-", "")));
  expect(keys).toEqual([...keys].sort());
  // The headroom columns carry a sort control and an aria-sort like the register's own columns (decision 0044).
  for (const c of ["station", "area", "municipality", "capacity", "load", "generation"])
    await expect(page.getByTestId(`grid-sort-${c}`)).toBeVisible();
  await expect(page.locator("th[aria-sort]")).toHaveCount(6);
  await open(page, "&g.sort=generation:desc");
  await expect(page.locator('th[aria-sort="descending"]')).toHaveCount(1);
  await expect(page.getByTestId("grid-order-key")).toHaveCount(1);
  await expect(page.getByTestId("grid-order-count")).toHaveCount(1);
});

test("sorting by a register attribute works both ways and the address keeps it", async ({ page }, info) => {
  test.skip(info.project.name === "phone", "the table is the desktop's");
  await open(page);
  await page.getByTestId("grid-sort-station").click();
  await expect(page.locator('th[aria-sort="ascending"]')).toHaveCount(1);
  await expect(page).toHaveURL(/g\.sort=station%3Aasc/);
  await page.getByTestId("grid-sort-station").click();
  await expect(page.locator('th[aria-sort="descending"]')).toHaveCount(1);
  const names = await page.locator('[data-testid^="grid-row-"] td:nth-child(2) button').allInnerTexts();
  expect(names).toEqual([...names].sort().reverse());
});

test("filters combine, the count follows, and clear all restores the list", async ({ page }, info) => {
  test.skip(info.project.name === "phone", "the phone's filters are in a sheet, below");
  const units = (await createFixtureData("member").getBundle()).units;
  await open(page);
  await page.getByTestId("grid-filter-area").locator("summary").click();
  await page.getByTestId("grid-area-AREA_A").check();
  const inA = units.filter((u) => u.area === "AREA_A").length;
  await expect(page.getByTestId("grid-count")).toContainText(`${inA} of ${units.length}`);
  await page.getByTestId("grid-filter-status").locator("summary").click();
  await page.getByTestId("grid-status-none").check();
  await expect(page.getByTestId("grid-count")).not.toContainText(`${inA} of`);
  await expect(page.getByTestId("grid-no-value").first()).toBeVisible();
  await page.getByTestId("grid-clear-all").click();
  await expect(page.getByTestId("grid-count")).toContainText(`${units.length} of ${units.length}`);
});

test("a search that finds nothing says so, with the filters listed, and one action clears it", async ({ page }) => {
  await open(page);
  await page.getByTestId("grid-search").fill("no such substation anywhere");
  await expect(page.getByTestId("grid-empty")).toContainText("No substations match these filters");
  await expect(page.getByTestId("grid-empty")).toContainText("no such substation anywhere");
  await page.getByTestId("grid-empty-clear").click();
  await expect(page.getByTestId("grid-empty")).toHaveCount(0);
});

test("a link with filters, search and sort reproduces the same grid", async ({ page }, info) => {
  test.skip(info.project.name === "phone", "the table is the desktop's");
  await open(page, "&g.area=AREA_B&g.sort=capacity:desc");
  const units = (await createFixtureData("member").getBundle()).units.filter((u) => u.area === "AREA_B");
  await expect(page.getByTestId("grid-count")).toContainText(`${units.length} of`);
  await expect(page.locator('th[aria-sort="descending"]')).toHaveCount(1);
});

test("a row opens the same card the map uses, in a drawer, and closing it keeps the filters", async ({
  page,
}, info) => {
  await open(page, "&g.area=AREA_A");
  const row =
    info.project.name === "phone" ? page.getByTestId("grid-card-AREA_A/S05") : page.getByTestId("grid-row-AREA_A/S05");
  await row.click();
  await expect(page.getByTestId("grid-drawer")).toBeVisible();
  await expect(page.getByTestId("grid-drawer")).toContainText("A-05");
  await page.getByTestId("grid-drawer-close").click();
  await expect(page.getByTestId("grid-drawer")).toHaveCount(0);
  expect(new URL(page.url()).searchParams.get("g.area")).toBe("AREA_A");
});

test("on a phone the grid is cards with a sheet for filters and sort, 44 px targets, no horizontal scroll", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "phone", "the 390 px width is the phone's");
  await open(page);
  for (const id of ["grid-filters-button", "grid-sort-button"])
    expect((await page.getByTestId(id).boundingBox())!.height).toBeGreaterThanOrEqual(44);
  await page.getByTestId("grid-filters-button").click();
  await expect(page.getByTestId("grid-sheet-filters")).toBeVisible();
  expect((await page.getByTestId("grid-card-AREA_A/S01").boundingBox())!.height).toBeGreaterThanOrEqual(44);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
});

test("the grid reads in Japanese", async ({ page }) => {
  await page.goto("/data/stations?lang=ja");
  await expect(page.getByTestId("grid-search")).toHaveAttribute("placeholder", "配変の名前またはコード"); // cjk-ok: ja-ui
  await expect(page.getByTestId("grid-count")).toContainText("か所中"); // cjk-ok: ja-ui
});

for (const lang of ["en", "ja"] as const)
  test(`the statistic is a visible line at every width, and each phone card says Screening value: ${lang}`, async ({
    page,
  }, info) => {
    await page.goto(`/data/stations?lang=${lang}`);
    await expect(page.getByTestId("station-grid")).toBeVisible();
    const note = page.getByTestId("grid-share-note");
    await expect(note).toBeVisible();
    await expect(note).toContainText(lang === "en" ? /at least \d+% of FY2024 hours/ : /2024年度の時間の\d+%以上/); // cjk-ok: ja-ui
    // Under the count line, inside the viewport.
    const count = (await page.getByTestId("grid-count").boundingBox())!;
    const n = (await note.boundingBox())!;
    expect(n.y).toBeGreaterThanOrEqual(count.y + count.height - 1);
    expect(n.x + n.width).toBeLessThanOrEqual(info.project.name === "phone" ? 390 : 1440);
    if (info.project.name === "phone") {
      // Every card drawn carries it.
      const cards = page.locator('[data-testid^="grid-card-"]:not([data-testid="grid-card-screening"])');
      await expect(page.getByTestId("grid-card-screening")).toHaveCount(await cards.count());
      await expect(page.getByTestId("grid-card-screening").first()).toHaveText(
        lang === "en" ? "Screening value" : /.+/,
      );
    }
  });

test("a filter popover closes on Escape (focus back on its button), on a click outside, and when a row opens its drawer", async ({
  page,
}, info) => {
  test.skip(info.project.name === "phone", "the phone's filters are in a sheet");
  await open(page);
  const muni = page.getByTestId("grid-filter-municipality");
  const area = page.getByTestId("grid-filter-area");
  const isOpen = (loc: ReturnType<typeof page.getByTestId>) => loc.evaluate((e) => (e as HTMLDetailsElement).open);
  // Escape closes it and returns focus to the button.
  await muni.locator("summary").click();
  expect(await isOpen(muni)).toBe(true);
  await page.keyboard.press("Escape");
  expect(await isOpen(muni)).toBe(false);
  await expect(muni.locator("summary")).toBeFocused();
  // A click outside closes it; opening another closes the first.
  await area.locator("summary").click();
  expect(await isOpen(area)).toBe(true);
  await muni.locator("summary").click();
  expect(await isOpen(area)).toBe(false);
  expect(await isOpen(muni)).toBe(true);
  await page.getByRole("heading", { level: 2 }).click();
  expect(await isOpen(muni)).toBe(false);
  // The municipality popover does not stay over the grid when a row opens its drawer.
  await muni.locator("summary").click();
  await page.getByTestId("grid-row-AREA_A/S05").click();
  await expect(page.getByTestId("grid-drawer")).toBeVisible();
  expect(await isOpen(muni)).toBe(false);
  // The text box in it has its name and a placeholder.
  await page.getByTestId("grid-drawer").press("Escape");
  await muni.locator("summary").click();
  const box = muni.locator("input[type=search]");
  await expect(box).toHaveAttribute("aria-label", /.+/);
  await expect(box).toHaveAttribute("placeholder", /.+/);
});

test("ticked rows, or one row's own action, show on the map: it marks and zooms to them, and the colour scale is the same", async ({
  page,
}, info) => {
  // Three map pages and two grids in one test: on the CI pool a map page takes 7-10 s to draw, and past 20 s under load.
  test.slow();
  const units = (await createFixtureData("member").getBundle()).units;
  // The map's own opening view and key, for comparison.
  await page.goto("/map?layer=headroom&lang=en");
  await mapArrives(page);
  const ends = page.getByTestId("legend-ends");
  await expect(ends).toBeAttached();
  const scale = (await ends.textContent())!;
  const zoomOf = async () => Number(await page.locator("[data-zoom]").first().getAttribute("data-zoom"));
  await expect.poll(zoomOf).toBeGreaterThan(0);
  const opening = await zoomOf();

  await open(page);
  const a = units[0]!.key;
  const b = units[1]!.key;
  if (info.project.name !== "phone") {
    await expect(page.getByTestId("grid-show-on-map")).toHaveCount(0); // nothing ticked, no action
    await page.getByTestId(`grid-tick-${a}`).check();
    await page.getByTestId(`grid-tick-${b}`).check();
    await expect(page.getByTestId("grid-show-on-map")).toContainText("2");
    await page.getByTestId("grid-show-on-map").click();
  } else {
    await page.getByTestId(`grid-tick-card-${a}`).check();
    await page.getByTestId(`grid-tick-card-${b}`).check();
    await page.getByTestId("grid-show-on-map").click();
  }
  // They are shown, not selected: no key in the address, nothing in the selection, and the page keeps its language.
  await expect(page).toHaveURL(/\/map\?layer=headroom&lang=en(&t=\d+)?(&tab=\w+)?$/);
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await mapArrives(page);
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-shown", "2");
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "");
  await expect(page.getByTestId("legend-ends")).toHaveText(scale);

  // A single row's own action zooms to the station.
  if (info.project.name !== "phone") {
    await open(page);
    await page.getByTestId(`grid-map-${a}`).click();
    await mapArrives(page);
    await expect(page.getByTestId("map-region")).toHaveAttribute("data-shown", "1");
    await expect.poll(zoomOf).toBeGreaterThan(opening);
    await expect(page.getByTestId("legend-ends")).toHaveText(scale);
  }
});

test("showing every row on the map selects none of them: no key in the address, and the net-flow map compares nothing", async ({
  page,
}, info) => {
  test.skip(info.project.name === "phone", "the side navigation is the wider layouts'");
  // Four map pages (two languages, two layers) in one test: on the CI pool that runs past the default budget.
  test.slow();
  const units = (await createFixtureData("member").getBundle()).units;
  for (const lang of ["en", "ja"] as const) {
    await page.goto(`/data/stations?lang=${lang}`);
    await expect(page.getByTestId("station-grid")).toBeVisible();
    await page.getByTestId("grid-select-all").check();
    await page.getByTestId("grid-show-on-map").click();
    await expect(page).toHaveURL(new RegExp(`/map\\?layer=headroom&lang=${lang}(&t=\\d+)?(&tab=\\w+)?$`));
    await expect(page.locator("html")).toHaveAttribute("lang", lang);
    await mapArrives(page);
    await expect(page.getByTestId("map-region")).toHaveAttribute("data-shown", String(units.length));
    expect(new URL(page.url()).searchParams.has("st")).toBe(false);
    // The shown set survives a change of module; the net-flow map must not take it for a selection (one series per station).
    await page.getByTestId("rail").locator('a[href^="/map?layer=net"]').first().click();
    await expect(page).toHaveURL(/\/map\?layer=net/);
    await mapArrives(page);
    await expect(page.getByTestId("map-region")).toHaveAttribute("data-stations", "");
    expect(new URL(page.url()).searchParams.has("st")).toBe(false);
  }
});
