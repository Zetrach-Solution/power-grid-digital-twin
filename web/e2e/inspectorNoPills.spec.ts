// The shared fixture (base.ts), as in every other spec: its page load waits for the map region and loads a page again when the host failed a request.
import { expect, test } from "./base";
import { open, show } from "./helpers";

// spec-inspector-structure.md, acceptance 7: no control in the inspector is a pill (a computed radius of half its height or more), on any tab of either map. The net-flow map's inspector
// has no tabs (#349, slice 3), so its one body is checked.
for (const [url, tabs] of [
  ["/map?lang=en", ["none"]],
  ["/map?lang=en&layer=headroom", ["headroom", "data"]],
] as const) {
  for (const tab of tabs) {
    test(`no inspector control is a pill: ${url} ${tab}`, async ({ page }) => {
      await open(page, url);
      await show(page, "display");
      if (tab !== "none") await page.getByTestId(`inspector-tab-${tab}`).click();
      const pills = await page.getByTestId("inspector-body").evaluate((body) =>
        [...body.querySelectorAll<HTMLElement>("button, input, select, [role=radio], [role=tab]")]
          .filter((el) => el.offsetWidth > 4 && el.offsetHeight > 4)
          .filter((el) => parseFloat(getComputedStyle(el).borderTopLeftRadius) >= el.offsetHeight / 2 - 0.5)
          .map((el) => el.getAttribute("data-testid") ?? el.textContent?.trim() ?? el.tagName),
      );
      expect(pills).toEqual([]);
    });
  }
}

// The area ticks mirror what is counted (the Designer's ruling): all counted means every row is ticked; one unticked leaves "All areas" indeterminate; the last ticked row cannot be unticked.
test("the area ticks mirror what is counted, and never leave zero areas", async ({ page }) => {
  test.skip(test.info().project.name !== "desktop", "one project is enough");
  await open(page, "/map?lang=en");
  await show(page, "function");
  const rows = page.locator('[data-testid^="area-AREA_"]');
  const n = await rows.count();
  const all = page.getByTestId("area-all");
  const state = async () => ({
    all: await all.isChecked(),
    indeterminate: await all.evaluate((e) => (e as HTMLInputElement).indeterminate),
    ticked: await page.locator('[data-testid^="area-AREA_"]:checked').count(),
  });
  expect(await state()).toEqual({ all: true, indeterminate: false, ticked: n });
  await expect(all).toBeDisabled();
  await rows.first().click();
  expect(await state()).toEqual({ all: false, indeterminate: true, ticked: n - 1 });
  await all.click();
  expect(await state()).toEqual({ all: true, indeterminate: false, ticked: n });
  // Down to one counted area: its row cannot be unticked.
  for (let i = 1; i < n; i++) await rows.nth(i).click();
  expect((await state()).ticked).toBe(1);
  await expect(rows.first()).toBeDisabled();
});

// The areas run in two columns where the inspector is wide (392 on the desktop) and in one column on a phone's sheet and in the 360 px drawer.
for (const [width, height, columns] of [
  [1440, 900, 2],
  [390, 844, 1],
] as const)
  test(`the areas list has ${columns} column(s) at ${width} px`, async ({ page }, info) => {
    test.skip(info.project.name !== "desktop", "the width is set here");
    // The two columns are written for the 392 px dock; the default dock is 20% of the window (288 px at 1440), so the member's width is set to 392 here.
    await page.addInitScript(() => {
      localStorage.setItem("pgdt.inspector.net", JSON.stringify({ width: 392, collapsed: false }));
    });
    await page.setViewportSize({ width, height });
    await open(page, "/map?lang=en");
    await show(page, "function");
    const lefts = await page
      .locator('[data-testid^="area-AREA_"]')
      .evaluateAll((els) => new Set(els.map((e) => Math.round(e.getBoundingClientRect().left))).size);
    expect(lefts).toBe(columns);
  });
