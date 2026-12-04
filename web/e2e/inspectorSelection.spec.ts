import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";
import { openNational, show } from "./helpers";

// The net-flow page's details panel holds the selection only (Zetrach-Solution/power-grid-dt-history#1805, slice 3; the Designer's proposal of 2026-11-24, sections 3 and 4). One skeleton in every state: the same sections in
// the same order before and after the first click, no tab row, the properties as one table with a column per substation, and the map's own tools under Display in the map toolbar.

const words = (lang: "en" | "ja", key: string, ns = "workbench-controls") => SERVED_COPY[ns]![lang]![key]!;
const SECTIONS = ["inspector-selection", "inspector-properties", "inspector-series", "inspector-context"];
const sections = (page: import("@playwright/test").Page) =>
  page
    .getByTestId("inspector-frame")
    .locator("[data-section]")
    .evaluateAll((els) => els.map((e) => e.id));
const TABS = "[role=tablist], [role=tab], [role=tabpanel]";

/** Choose a substation as a member does who has no map to hand: by the top bar's search. A selection opens the tablet's drawer by itself. */
const pick = async (page: import("@playwright/test").Page, name: string) => {
  const field = page.getByTestId("map-search-input");
  await field.fill(name);
  await field.press("Enter");
};

for (const lang of ["en", "ja"] as const)
  test(`the same sections in the same order before and after the first selection, and no tabs: ${lang}`, async ({
    page,
  }) => {
    await openNational(page, `/map?lang=${lang}`);
    await show(page, "display");
    await expect(page.getByTestId("inspector-frame")).toBeAttached();
    const before = await sections(page);
    expect(before).toEqual(SECTIONS);
    await expect(page.getByTestId("inspector-frame").locator(TABS)).toHaveCount(0);
    await pick(page, "Substation B-06");
    await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "AREA_B/S06");
    await show(page, "display");
    await expect(page.getByTestId("compared").getByTestId("station-name")).toHaveCount(1);
    expect(await sections(page)).toEqual(before);
    await expect(page.getByTestId("inspector-frame").locator(TABS)).toHaveCount(0);
  });

test("a click on the map fills the frame and does not change it", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "a click on the open map, beside the panel, is a wide screen's");
  await openNational(page, "/map?lang=en");
  const before = await sections(page);
  const tops = async () =>
    page
      .getByTestId("inspector-frame")
      .locator("[data-section]:visible")
      .evaluateAll((els) => els.map((e) => e.id));
  const shownBefore = await tops();
  await expect(page.getByTestId("inspector-empty-state")).toBeVisible();
  const px = await page.evaluate(() => window.__pgdtMap!.project([136.7, 34.3]));
  await page.mouse.click(px[0], px[1]);
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "AREA_B/S06");
  expect(await sections(page)).toEqual(before);
  // The visible sections are the same ones: the series stand in the dock at this width, so their section stays empty.
  expect(await tops()).toEqual(shownBefore);
  await expect(page.getByTestId("inspector-empty-state")).toHaveCount(0);
  await expect(page.getByTestId("inspector-frame").locator(TABS)).toHaveCount(0);
});

for (const lang of ["en", "ja"] as const)
  test(`the empty panel says click, Shift + click and "/" to search, and "/" reaches the search: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(
      info.project.name !== "desktop",
      "a phone has neither key; a tablet's drawer is closed until a selection",
    );
    await openNational(page, `/map?lang=${lang}`);
    await expect(page.getByTestId("inspector-empty-click")).toHaveText(words(lang, "Inspector, empty, click"));
    await expect(page.getByTestId("inspector-empty-shift")).toHaveText(words(lang, "Inspector, empty, shift-click"));
    await expect(page.getByTestId("inspector-empty-shift").locator("kbd")).toHaveText("Shift");
    await expect(page.getByTestId("inspector-empty-search")).toHaveText(words(lang, "Inspector, empty, search"));
    await expect(page.getByTestId("inspector-empty-search").locator("kbd")).toHaveText("/");
    // The properties show their labels with a dash for each value, so the first selection fills them in place.
    await expect(page.getByTestId("properties")).toHaveAttribute("data-columns", "0");
    for (const v of await page.getByTestId("property-value").allInnerTexts()) expect(v).toBe("—");
    // The context of the empty state is the scope: Japan's name, its count line and its share bars.
    await expect(page.getByTestId("context-scope")).toHaveText(words(lang, "Top bar, path, root", "workbench"));
    await expect(page.getByTestId("profile-bars").getByTestId("ranking")).toBeVisible();
    // "/" moves the focus to the top bar's search from anywhere that is not a text field.
    await page.getByTestId("map").focus();
    await page.keyboard.press("/");
    await expect(page.getByTestId("map-search-input")).toBeFocused();
    await expect(page.getByTestId("map-search-input")).toHaveValue("");
  });

test("with three substations the properties are one table, a column per substation in the selection's order", async ({
  page,
}) => {
  const keys = ["AREA_A/S01", "AREA_B/S06", "AREA_C/S03"];
  await openNational(page, `/map?lang=en&st=${keys.join(",")}`);
  await show(page, "display");
  const frame = page.getByTestId("inspector-frame");
  await expect(frame.getByTestId("properties")).toHaveCount(1);
  const table = frame.getByTestId("properties");
  await expect(table).toHaveAttribute("data-columns", "3");
  // The focus is written last in the address, so the order of the selection is the address's.
  expect(
    await table.getByTestId("property-column").evaluateAll((els) => els.map((e) => e.getAttribute("data-key"))),
  ).toEqual(keys);
  // Each heading carries the substation's colour, the same as its swatch in the list above.
  expect(
    await table
      .getByTestId("property-column")
      .getByTestId("station-swatch")
      .evaluateAll((els) => els.map((e) => e.getAttribute("data-colour"))),
  ).toEqual(["--series-5", "--series-4", "--series-3"]);
  for (const id of ["area", "municipality", "basis", "capacity", "lowest"]) {
    const row = table.getByTestId(`property-${id}`);
    await expect(row.getByTestId("property-value"), id).toHaveCount(3);
    expect(
      await row.getByTestId("property-value").evaluateAll((els) => els.map((e) => e.getAttribute("data-key"))),
    ).toEqual(keys);
  }
  // Each substation's own area, and its lowest net flow of the year with the hour it falls in.
  await expect(table.getByTestId("property-area").getByTestId("property-value").nth(1)).toHaveText("Area B");
  await expect(table.getByTestId("property-lowest").getByTestId("property-lowest-hour")).toHaveCount(3);
  // Three columns fit the panel at every width: nothing of the table hides behind a sideways scroll.
  expect(await table.evaluate((t) => t.parentElement!.scrollWidth <= t.parentElement!.clientWidth + 1)).toBe(true);
  // The panel draws no tab and no second table.
  await expect(frame.locator(TABS)).toHaveCount(0);
  await expect(frame.locator("table")).toHaveCount(1);
});

for (const [width, height] of [
  [1440, 900],
  [390, 844],
] as const)
  for (const lang of ["en", "ja"] as const)
    test(`in the comparison table no name breaks inside a word and no basis badge leaves one character alone: ${width} ${lang}`, async ({
      page,
    }, info) => {
      test.skip(info.project.name !== "desktop", "the size is set here");
      await page.setViewportSize({ width, height });
      await openNational(page, `/map?lang=${lang}&st=AREA_A/S01,AREA_B/S06,AREA_C/S03`);
      await show(page, "display");
      const table = page.getByTestId("properties");
      await expect(table).toHaveAttribute("data-columns", "3");
      await table.scrollIntoViewIfNeeded();
      // A name stands on one line, cut with an ellipsis where it is too long, and its whole text is the heading's title.
      for (const name of await table.getByTestId("property-column-name").all()) {
        const lines = await name.evaluate((e) => {
          const r = document.createRange();
          r.selectNodeContents(e);
          return new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size;
        });
        expect(lines, await name.innerText()).toBe(1);
        await expect(name.locator("xpath=..")).toHaveAttribute("title", (await name.textContent())!);
      }
      // Every line of a basis badge holds at least two characters.
      const badges = table.getByTestId("property-basis-badge");
      await expect(badges).toHaveCount(3);
      for (const badge of await badges.all()) {
        const perLine = await badge.evaluate((e) => {
          const text = e.firstChild!;
          const tops = new Map<number, number>();
          for (let i = 0; i < (text.textContent ?? "").length; i++) {
            if (/\s/.test(text.textContent![i]!)) continue;
            const r = document.createRange();
            r.setStart(text, i);
            r.setEnd(text, i + 1);
            const top = Math.round(r.getBoundingClientRect().top);
            tops.set(top, (tops.get(top) ?? 0) + 1);
          }
          return [...tops.values()];
        });
        expect(Math.min(...perLine), `${await badge.innerText()}: ${JSON.stringify(perLine)}`).toBeGreaterThanOrEqual(
          2,
        );
      }
    });

test("the list highlights and removes, and the same municipality's substations add to the comparison", async ({
  page,
}, info) => {
  test.skip(
    info.project.name === "tablet",
    "the drawer closes and opens on a change of selection; the desktop and the phone cover the list",
  );
  await openNational(page, "/map?lang=en&st=AREA_A/S01");
  await show(page, "display");
  const before = await sections(page);
  const add = page.getByTestId("same-municipality-add");
  // Substations A-01 to A-04 share a municipality in the fixture: the other three are offered, in the register's order.
  expect(await add.evaluateAll((els) => els.map((e) => e.getAttribute("data-key")))).toEqual([
    "AREA_A/S02",
    "AREA_A/S03",
    "AREA_A/S04",
  ]);
  await add.first().click();
  const map = page.getByTestId("map-region");
  await expect(map).toHaveAttribute("data-stations", "AREA_A/S01,AREA_A/S02");
  await expect(page.getByTestId("properties")).toHaveAttribute("data-columns", "2");
  // The one added leaves the offer; the frame keeps its sections.
  await expect(add).toHaveCount(2);
  expect(await sections(page)).toEqual(before);
  // A click on a name highlights that substation; the remove button takes it out.
  const names = page.getByTestId("compared").getByTestId("station-name");
  await names.first().click();
  await expect(names.first()).toHaveAttribute("aria-pressed", "true");
  await expect(map).toHaveAttribute("data-selected", "AREA_A/S01");
  await page.getByTestId("station-remove").nth(1).click();
  await expect(map).toHaveAttribute("data-stations", "AREA_A/S01");
  await expect(page.getByTestId("properties")).toHaveAttribute("data-columns", "1");
});

test("the area filter is reached from the map toolbar by the keyboard, and Escape returns to Display", async ({
  page,
}, info) => {
  test.skip(info.project.name === "phone", "a phone has no toolbar: Display heads the sheet's controls");
  await openNational(page, "/map?lang=en");
  const button = page.getByTestId("display-button");
  await expect(page.getByTestId("map-toolbar").getByTestId("display-button")).toBeVisible();
  // Tab from the top of the page until Display has the focus, as a keyboard user does.
  await page.locator("body").focus();
  let reached = false;
  for (let i = 0; i < 80 && !reached; i++) {
    await page.keyboard.press("Tab");
    reached = await button.evaluate((el) => el === document.activeElement);
  }
  expect(reached, "Display is in the page's tab order").toBe(true);
  await page.keyboard.press("Enter");
  const panel = page.getByTestId("display-panel");
  await expect(panel).toBeVisible();
  await expect(button).toHaveAttribute("aria-expanded", "true");
  // The panel holds the area filter, the layers and the scale, and the focus is inside it.
  await expect(panel.getByTestId("area-list")).toBeVisible();
  await expect(panel.getByTestId("layer-service-areas")).toBeVisible();
  await expect(panel.getByTestId("legend-scale-note")).toBeVisible();
  let area: string | null = null;
  for (let i = 0; i < 6 && !area; i++) {
    await page.keyboard.press("Tab");
    area = await page.evaluate(() => {
      const id = document.activeElement?.getAttribute("data-testid") ?? "";
      return /^area-AREA_/.test(id) ? id : null;
    });
  }
  expect(area, "an area's checkbox takes the focus").toBe("area-AREA_A");
  // Space unticks it: the filter now counts the other areas, and the address says so.
  await page.keyboard.press("Space");
  await expect(page).toHaveURL(/[?&]area=AREA_B%2CAREA_C|[?&]area=AREA_B,AREA_C/);
  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await expect(button).toBeFocused();
  // The area filter, the layers and the scale are nowhere in the details panel.
  await show(page, "display");
  await expect(page.getByTestId("inspector-frame").getByTestId("area-list")).toHaveCount(0);
});

test("on a phone Display heads the sheet's controls and opens the map's tools as a sheet", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "the phone's sheet");
  await openNational(page, "/map?lang=ja");
  await show(page, "function");
  const panel = page.getByTestId("display-panel");
  await expect(panel).toHaveAttribute("data-sheet", "true");
  await expect(panel.getByTestId("area-list")).toBeVisible();
  // The sheet has no tab named Data any more (proposal F9): the panel has no tabs at all.
  await expect(page.getByTestId("inspector-frame").locator(TABS)).toHaveCount(0);
});

for (const lang of ["en", "ja"] as const)
  test(`the series' method is behind the dock's info button, with the method page's link: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the dock's header is a wide screen's");
    await openNational(page, `/map?lang=${lang}&st=AREA_B/S06`);
    await page.getByTestId("dock-method-button").click();
    const pop = page.getByTestId("dock-method-popover");
    await expect(pop).toContainText(words(lang, "Inspector, method, net flow", "workbench"));
    await expect(pop.getByRole("link")).toHaveAttribute("href", new RegExp(`/docs/method\\?lang=${lang}`));
    await page.keyboard.press("Escape");
    await page.getByTestId("dock-variable-pv").click();
    await page.getByTestId("dock-method-button").click();
    await expect(pop).toContainText(words(lang, "Inspector, method, PV", "workbench"));
  });
