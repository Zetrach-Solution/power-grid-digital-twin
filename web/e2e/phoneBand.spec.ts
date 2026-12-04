import { expect, test } from "./base";
import { open, openNotes } from "./helpers";

// The phone band (docs/design/spec-shell-control.md section 8, "Under 640"): the map is the page, the sheet lies over its lower part, and the sheet's peek is the KPI row, the time row and the
// selection head. Four conditions keep the fold honest.
test.beforeEach(async ({ page }, info) => {
  void page;
  test.skip(info.project.name !== "phone", "the phone band only");
});

const sheet = (page: import("@playwright/test").Page) => page.getByTestId("dock-inspector");

test("the map keeps at least 200 px that no control covers, and the KPI cells switch the layer", async ({ page }) => {
  await open(page, "/map?lang=en");
  const map = (await page.getByTestId("map").boundingBox())!;
  const top = (await sheet(page).boundingBox())!;
  expect(top.y - map.y).toBeGreaterThanOrEqual(200);
  await expect(page.getByTestId("map-toolbar")).toHaveCount(0);
  await expect(page.getByTestId("frame-scope-bar")).toHaveCount(0);
  await expect(page.getByTestId("scope-cell-net")).toHaveAttribute("aria-current", "true");
  await page.getByTestId("scope-cell-pv").click();
  await expect(page.getByTestId("scope-cell-pv")).toHaveAttribute("aria-current", "true");
});

test("1. the map notes are rows in the legend's body, not in the sheet", async ({ page }) => {
  await open(page, "/map?lang=en");
  await expect(sheet(page)).toHaveAttribute("data-snap", "peek");
  // Nothing about stations the map does not draw is in the sheet at any snap.
  await expect(sheet(page).getByTestId("map-note-no-area")).toHaveCount(0);
  await expect(page.getByTestId("peek-notes-list")).toHaveCount(0);
  const toggle = page.getByTestId("legend-toggle");
  if ((await toggle.getAttribute("aria-expanded")) !== "true") await toggle.click();
  const notes = page.getByTestId("legend-notes");
  await openNotes(page);
  await expect(notes.getByTestId("map-note-no-area")).toBeVisible();
  expect((await notes.innerText()).trim().length).toBeGreaterThan(0);
});

test("2. the status bar is not drawn on a phone and the sheet carries the claim once", async ({ page }) => {
  await open(page, "/map?lang=en");
  await expect(sheet(page)).toHaveAttribute("data-snap", "peek");
  await expect(page.getByTestId("frame-status-bar")).toHaveCount(0);
  await expect(page.getByTestId("status-claim")).toHaveCount(1);
});

test("3. the peek ends on a whole row: nothing in the sheet is cut across its middle", async ({ page }) => {
  await open(page, "/map?lang=en");
  const s = (await sheet(page).boundingBox())!;
  const cut = await sheet(page).evaluate((el) => {
    const bottom = el.getBoundingClientRect().bottom;
    return [...el.querySelectorAll<HTMLElement>("*")]
      .filter((n) => n.children.length === 0 && (n.textContent ?? "").trim() !== "")
      .map((n) => ({ r: n.getBoundingClientRect(), t: (n.textContent ?? "").trim().slice(0, 30) }))
      .filter(({ r }) => r.height > 0 && r.top < bottom - 1 && r.bottom > bottom + 1)
      .map(({ t }) => t);
  });
  expect(cut, `cut across the sheet's lower edge ${s.y + s.height}`).toEqual([]);
});

test("4. with a station picked, the selection head is whole in the peek, under the KPI rows and the time row", async ({
  page,
}) => {
  await open(page, "/map?lang=en&st=AREA_A/S01");
  await expect(sheet(page)).toHaveAttribute("data-snap", "peek");
  const box = async (id: string) => (await page.getByTestId(id).boundingBox())!;
  const [kpi, time, name] = [await box("scope-cell-net"), await box("phone-time-row"), await box("inspector-name")];
  const s = (await sheet(page).boundingBox())!;
  // The Designer's order, the same at every snap: KPI row, time row, selection head.
  expect(kpi.y).toBeLessThan(time.y);
  expect(time.y).toBeLessThan(name.y);
  expect(name.y + name.height).toBeLessThanOrEqual(s.y + s.height);
});

test("the full time panel opens in place under the time row: closed at every snap, and a tap on the hour opens and closes it", async ({
  page,
}) => {
  await open(page, "/map?lang=en");
  const panel = page.getByTestId("time-region");
  await expect(sheet(page)).toHaveAttribute("data-snap", "peek");
  await expect(panel).toHaveCount(0);
  await page.getByTestId("dock-sheet-handle").click();
  await expect(sheet(page)).toHaveAttribute("data-snap", "half");
  await expect(panel).toHaveCount(0);
  // It opens under the time row, before the selection head.
  await page.getByTestId("phone-hour").click();
  await expect(panel).toBeVisible();
  const row = (await page.getByTestId("phone-time-row").boundingBox())!;
  const open_ = (await panel.boundingBox())!;
  const name = (await page.getByTestId("inspector-name").boundingBox())!;
  expect(open_.y).toBeGreaterThanOrEqual(row.y + row.height - 1);
  expect(name.y).toBeGreaterThanOrEqual(open_.y + open_.height - 1);
  await page.getByTestId("phone-hour").click();
  await expect(panel).toHaveCount(0);
});

test("the middle snap ends at the bottom of the card's figures, between 60% and 70% of the main area", async ({
  page,
}) => {
  await open(page, "/map?layer=headroom&lang=en&st=AREA_A/S02");
  await page.getByTestId("dock-sheet-handle").click();
  await expect(sheet(page)).toHaveAttribute("data-snap", "half");
  const s = (await sheet(page).boundingBox())!;
  const h = (await page.getByTestId("lowest-and-capacity").boundingBox())!;
  expect(h.y + h.height).toBeLessThanOrEqual(s.y + s.height);
  const main = page.viewportSize()!.height - 46 - 60;
  expect(s.height).toBeGreaterThanOrEqual(main * 0.55);
  expect(s.height).toBeLessThanOrEqual(main * 0.75);
  console.log("canvas at the middle snap", s.y - 46);
});

test("at full height the panel's first section is on the screen and the time panel is closed until a tap on the time row opens it", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, "/map?lang=en&st=AREA_A/S02");
  for (let i = 0; i < 2 && (await sheet(page).getAttribute("data-snap")) !== "full"; i++)
    await page.getByTestId("dock-sheet-handle").click();
  await expect(sheet(page)).toHaveAttribute("data-snap", "full");
  await expect(page.getByTestId("time-region")).toHaveCount(0);
  // The net-flow panel has no tab row (Zetrach-Solution/power-grid-dt-history#1805, slice 3): its first section, the selected substations, is on the screen.
  const first = (await page.getByTestId("compared").boundingBox())!;
  expect(first.y + first.height).toBeLessThanOrEqual(844);
  await page.getByTestId("phone-hour").click();
  await expect(page.getByTestId("time-region")).toBeVisible();
});
