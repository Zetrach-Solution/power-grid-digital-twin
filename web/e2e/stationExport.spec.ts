import { readFileSync } from "node:fs";
import { expect, test, type Page } from "./base";
import { createFixtureData, FIXTURE_EXPORT_LIMIT } from "../src/data/fixture";
import { SERVED_COPY } from "../src/data/strings.served";

// The substation export (docs/design/spec-station-grid.md, Export, E1 to E8) against the fixture's stand-in for the data side. A development build plays the route's states with ?stationExport=.

const row = (lang: "en" | "ja", key: string) =>
  (key.startsWith("Series export") ? SERVED_COPY["workbench"] : SERVED_COPY["workbench-controls"])![lang][key]!;
const fill = (text: string, vars: Record<string, string | number>) =>
  Object.entries(vars).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, String(v)), text);

const grid = async (page: Page, query = "") => {
  await page.goto(`/data/stations?lang=en${query}`);
  await expect(page.getByTestId("station-grid")).toBeVisible();
};
/** The list narrowed to one area, so it fits one file. */
const narrow = async (page: Page, area = "AREA_A") => {
  // A phone has the filters in a sheet.
  const phone = await page.getByTestId("grid-filters-button").isVisible();
  if (phone) await page.getByTestId("grid-filters-button").click();
  const bar = phone ? page.getByTestId("grid-sheet-filters") : page;
  await bar.getByTestId("grid-filter-area").locator("summary").click();
  await bar.getByTestId(`grid-area-${area}`).check();
  await page.getByRole("heading", { level: 2 }).click();
};
const openPanel = async (page: Page, id = "station-export") => {
  await page.getByTestId(`${id}-button`).click();
  await expect(page.getByTestId(`${id}-panel`)).toBeVisible();
};

for (const lang of ["en", "ja"] as const)
  test(`the Download button opens the panel in the member's language: ${lang}`, async ({ page }) => {
    await page.goto(`/data/stations?lang=${lang}`);
    await expect(page.getByTestId("station-grid")).toBeVisible();
    await expect(page.getByTestId("station-export-button")).toHaveText(row(lang, "Export, button"));
    await openPanel(page);
    const panel = page.getByTestId("station-export-panel");
    await expect(panel.getByRole("heading")).toHaveText(row(lang, "Export, heading"));
    await expect(page.getByTestId("station-export-terms")).toHaveText(row(lang, "Series export, terms"));
    await expect(page.getByTestId("station-export-caveat")).not.toBeEmpty();
    await expect(page.getByTestId("station-export-scope-list")).toBeChecked();
  });

test("the count before the click equals the rows of the file, in CSV and in GeoJSON; the file has no run id or version", async ({
  page,
}) => {
  const units = (await createFixtureData("member").getBundle()).units.filter((u) => u.area === "AREA_A");
  await grid(page);
  await narrow(page);
  await openPanel(page);
  await expect(page.getByTestId("station-export-count")).toHaveText(
    fill(row("en", "Export, count"), { n: units.length }),
  );
  const [csv] = await Promise.all([page.waitForEvent("download"), page.getByTestId("station-export-go").click()]);
  expect(csv.suggestedFilename()).toMatch(/^pgdt_list_\d{4}-\d{2}-\d{2}\.csv$/);
  const text = readFileSync((await csv.path())!, "utf-8");
  expect(text.trim().split(/\r?\n/).length).toBe(1 + units.length);
  expect(text).not.toMatch(/run[-_ ]?id|estimate[-_ ]?version|fixture-run/i);
  await expect(page.getByTestId("station-export-state")).toContainText(csv.suggestedFilename());
  await page.getByTestId("station-export-format-geojson").check();
  const [geo] = await Promise.all([page.waitForEvent("download"), page.getByTestId("station-export-go").click()]);
  expect(geo.suggestedFilename()).toMatch(/\.geojson$/);
  expect(JSON.parse(readFileSync((await geo.path())!, "utf-8")).features).toHaveLength(units.length);
});

test("one area and one substation are scopes of the same panel, and the count follows the choice", async ({ page }) => {
  const units = (await createFixtureData("member").getBundle()).units;
  await grid(page);
  await openPanel(page);
  await page.getByTestId("station-export-scope-area").check();
  await page.getByTestId("station-export-area").selectOption("AREA_B");
  await expect(page.getByTestId("station-export-count")).toHaveText(
    fill(row("en", "Export, count"), { n: units.filter((u) => u.area === "AREA_B").length }),
  );
  await page.getByTestId("station-export-scope-station").check();
  await page.getByTestId("station-export-find").fill(units[3]!.name);
  await page.getByTestId(`station-export-pick-${units[3]!.key}`).click();
  await expect(page.getByTestId("station-export-count")).toHaveText(row("en", "Export, count_one").replace("{n}", "1"));
});

test("the whole list is over the limit: the action is off, the panel says why, and a nearer scope fits", async ({
  page,
}) => {
  await grid(page);
  await openPanel(page);
  await expect(page.getByTestId("station-export-count")).toHaveText(
    fill(row("en", "Export, too large"), { limit: FIXTURE_EXPORT_LIMIT }),
  );
  await expect(page.getByTestId("station-export-go")).toBeDisabled();
  await page.getByTestId("station-export-scope-area").check();
  await expect(page.getByTestId("station-export-go")).toBeEnabled();
});

test("the hourly series says how many of the chosen stations have one, before the download", async ({ page }) => {
  const bundle = await createFixtureData("member").getBundle();
  const units = bundle.units.filter((u) => u.area === "AREA_A");
  // The route's own per-area count, served with the bundle.
  const n = bundle.seriesExportableByArea!.AREA_A!;
  expect(n).toBeGreaterThan(0);
  expect(n).toBeLessThan(units.length);
  await grid(page);
  await openPanel(page);
  await page.getByTestId("station-export-scope-area").check();
  await page.getByTestId("station-export-area").selectOption("AREA_A");
  await page.getByTestId("station-export-content-series").check();
  await expect(page.getByTestId("station-export-count")).toHaveText(
    fill(row("en", "Export, count, series fewer"), { n, m: units.length }),
  );
  await expect(page.getByTestId("station-export-go")).toBeEnabled();
});

test("a station with no hourly series: the route has no file, and the panel says series none, with no retry", async ({
  page,
}) => {
  const none = (await createFixtureData("member").getBundle()).units.find((u) => !u.hasSeries)!;
  await grid(page);
  await openPanel(page);
  await page.getByTestId("station-export-scope-station").check();
  await page.getByTestId("station-export-find").fill(none.name);
  await page.getByTestId(`station-export-pick-${none.key}`).click();
  await page.getByTestId("station-export-content-series").check();
  await page.getByTestId("station-export-go").click();
  await expect(page.getByTestId("station-export-panel")).toContainText(row("en", "Export, count, series none"));
  await expect(page.getByTestId("station-export-retry")).toHaveCount(0);
});

test("a station's card has Download this substation, and the panel opens on that one substation", async ({ page }) => {
  const u = (await createFixtureData("member").getBundle()).units[2]!;
  await grid(page);
  await page
    .getByTestId(`grid-row-${u.key}`)
    .or(page.getByTestId(`grid-card-${u.key}`))
    .locator("visible=true")
    .first()
    .click();
  await expect(page.getByTestId("grid-drawer")).toBeVisible();
  await expect(page.getByTestId("station-export-card-button")).toHaveText(row("en", "Export, button, substation"));
  await openPanel(page, "station-export-card");
  await expect(page.getByTestId("station-export-card-count")).toHaveText(
    row("en", "Export, count_one").replace("{n}", "1"),
  );
});

test("not switched on: the panel says it is not available, and offers no retry", async ({ page }) => {
  await grid(page, "&stationExport=503");
  await openPanel(page);
  await expect(page.getByTestId("station-export-count")).toHaveText(row("en", "Export, not available"));
  await expect(page.getByTestId("station-export-go")).toBeDisabled();
  await expect(page.getByTestId("station-export-retry")).toHaveCount(0);
});

test("a failed request gives no file and one retry, which succeeds; the page names no station", async ({ page }) => {
  await grid(page, "&stationExport=500-once");
  await narrow(page);
  await openPanel(page);
  await page.getByTestId("station-export-go").click();
  await expect(page.getByTestId("station-export-state")).toHaveText(
    new RegExp(`^${row("en", "Export, not created").replace(/[.]/g, "\\.")}`),
  );
  await expect(page.getByTestId("station-export-state")).not.toContainText("AREA_");
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByTestId("station-export-retry").click()]);
  expect(file.suggestedFilename()).toMatch(/^pgdt_list_/);
});

test("a stale build is reloaded and asked once more, without the person doing anything", async ({ page }) => {
  await grid(page, "&stationExport=409-once");
  await narrow(page);
  await openPanel(page);
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByTestId("station-export-go").click()]);
  expect(file.suggestedFilename()).toMatch(/^pgdt_list_/);
});

test("a file being prepared shows its state under the button, and closing the panel does not cancel it", async ({
  page,
}) => {
  await grid(page, "&stationExport=slow");
  await narrow(page);
  await openPanel(page);
  await page.getByTestId("station-export-go").click();
  await expect(page.getByTestId("station-export-go")).toBeDisabled();
  await expect(page.getByTestId("station-export-state")).toHaveText(row("en", "Series download, preparing"));
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("station-export-panel")).toHaveCount(0);
  await expect(page.getByTestId("station-export-button")).toBeFocused();
  await expect(page.getByTestId("station-export-state")).toContainText("pgdt_list_", { timeout: 6000 });
});

test("on a phone the panel is a sheet that fits 390 with 44 px targets and no horizontal scroll", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "phone", "the narrow layout");
  await grid(page);
  await narrow(page, "AREA_A");
  await page.getByTestId("station-export-button").click();
  const panel = page.getByTestId("station-export-panel");
  await expect(panel).toBeVisible();
  const box = (await panel.boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  for (const el of await panel.locator("button, input, select").all()) {
    // A radio is a small mark inside its label: the label is the target.
    const b = await (
      (await el.evaluate((e) => e.closest("label") !== null)) ? el.locator("xpath=ancestor::label") : el
    ).boundingBox();
    if (b) expect(b.height, await el.evaluate((e) => e.outerHTML.slice(0, 80))).toBeGreaterThanOrEqual(43);
  }
});

test("an area over the hourly series' limit: the action is off before the click, the series row is shown, and no series request is made", async ({
  page,
}) => {
  await grid(page, "&stationExport=series-limit");
  await openPanel(page);
  await page.getByTestId("station-export-scope-area").check();
  await page.getByTestId("station-export-area").selectOption("AREA_A");
  await page.getByTestId("station-export-content-series").check();
  await expect(page.getByTestId("station-export-count")).toHaveText(
    fill(row("en", "Export, series too large"), { limit: 10 }),
  );
  await expect(page.getByTestId("station-export-go")).toBeDisabled();
  // No "choose one area" advice to a member who chose one area, and no "will hold" line.
  await expect(page.getByTestId("station-export-count")).not.toContainText(/choose one area|file will hold/);
  expect(
    await page.evaluate(() => (window as unknown as { __seriesExportCalls?: number }).__seriesExportCalls ?? 0),
  ).toBe(0);
  // One substation of that area is fine, and so is the list content of the area.
  await page.getByTestId("station-export-content-list").check();
  await expect(page.getByTestId("station-export-go")).toBeEnabled();
});

test("a count that fails is told as not created, with one retry that clears it", async ({ page }) => {
  await grid(page, "&stationExport=count-500-once");
  await narrow(page);
  await openPanel(page);
  await expect(page.getByTestId("station-export-count")).toHaveText(row("en", "Export, not created"));
  await expect(page.getByTestId("station-export-go")).toBeDisabled();
  await page.getByTestId("station-export-count-retry").click();
  await expect(page.getByTestId("station-export-go")).toBeEnabled();
});

test("an export the build has not switched on (a null limit) is not available, and no request is made for it", async ({
  page,
}) => {
  await grid(page, "&stationExport=limits-off");
  await openPanel(page);
  await expect(page.getByTestId("station-export-count")).toHaveText(row("en", "Export, not available"));
  await expect(page.getByTestId("station-export-go")).toBeDisabled();
  expect(
    await page.evaluate(() => (window as unknown as { __stationCountCalls?: number }).__stationCountCalls ?? 0),
  ).toBe(0);
  await page.getByTestId("station-export-scope-area").check();
  await page.getByTestId("station-export-content-series").check();
  await expect(page.getByTestId("station-export-count")).toHaveText(row("en", "Export, not available"));
  await expect(page.getByTestId("station-export-go")).toBeDisabled();
});

test("a build that serves no limits or per-area series count: the series is not available and no request is made", async ({
  page,
}) => {
  await grid(page, "&stationExport=limits-missing");
  await openPanel(page);
  await page.getByTestId("station-export-scope-area").check();
  await page.getByTestId("station-export-content-series").check();
  await expect(page.getByTestId("station-export-count")).toHaveText(row("en", "Export, not available"));
  await expect(page.getByTestId("station-export-go")).toBeDisabled();
  expect(
    await page.evaluate(() => (window as unknown as { __seriesExportCalls?: number }).__seriesExportCalls ?? 0),
  ).toBe(0);
});

test("a failure is the answer to a Download press only: a change of scope or contents, and reopening the panel, clear it", async ({
  page,
}) => {
  await grid(page, "&stationExport=500");
  await narrow(page);
  await openPanel(page);
  const state = page.getByTestId("station-export-state");
  await expect(state).toHaveCount(0);
  await page.getByTestId("station-export-go").click();
  await expect(state).toBeVisible();
  // A change of scope clears it.
  await page.getByTestId("station-export-scope-area").check();
  await expect(state).toHaveCount(0);
  await page.getByTestId("station-export-go").click();
  await expect(state).toBeVisible();
  // So does a change of contents, and opening the panel again.
  await page.getByTestId("station-export-content-series").check();
  await expect(state).toHaveCount(0);
  await page.getByTestId("station-export-go").click();
  await expect(state).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("station-export-panel")).toHaveCount(0);
  await expect(state).toBeVisible();
  await page.getByTestId("station-export-button").click();
  await expect(page.getByTestId("station-export-panel")).toBeVisible();
  await expect(state).toHaveCount(0);
});

test("typing a substation code is not a request: no count is asked for text that is not yet a substation, and nothing is told before a Download press", async ({
  page,
}) => {
  await grid(page, "&stationExport=count-500-once");
  await openPanel(page);
  await page.getByTestId("station-export-scope-station").check();
  const find = page.getByTestId("station-export-find");
  await find.fill("AREA_A/S0");
  await expect(page.getByTestId("station-export-count")).toHaveCount(0);
  await expect(page.getByTestId("station-export-state")).toHaveCount(0);
  await expect(page.getByTestId("station-export-go")).toBeDisabled();
  // Picking a station is the request.
  await page.getByTestId("station-export-pick-AREA_A/S01").click();
  await expect(page.getByTestId("station-export-count")).toBeVisible();
});

test("a request answered 413 on the press shows the too-large row with the limit from the answer: no file, no error wording, no retry that cannot change it", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the state rows are the same on every screen; one project is enough");
  await grid(page, "&stationExport=413-on-press");
  await openPanel(page);
  const state = page.getByTestId("station-export-state");
  const notCreated = row("en", "Export, not created");
  // The whole area, as the hourly series: the count fits, so the press is allowed; the answer is 413 with its own limit.
  await page.getByTestId("station-export-scope-area").check();
  await page.getByTestId("station-export-area").selectOption("AREA_A");
  await page.getByTestId("station-export-content-series").check();
  await expect(state).toHaveCount(0);
  let downloaded = false;
  page.on("download", () => (downloaded = true));
  await page.getByTestId("station-export-go").click();
  await expect(state).toHaveText(fill(row("en", "Export, series too large"), { limit: 40 }));
  await expect(state).not.toContainText(notCreated);
  await expect(state).not.toContainText(/^x$|413/);
  // The answer cannot change on a second try, so the panel points at a nearer scope and does not offer a retry.
  await expect(page.getByTestId("station-export-retry")).toHaveCount(0);
  // The same for the list content of the area.
  await page.getByTestId("station-export-content-list").check();
  await expect(state).toHaveCount(0);
  await page.getByTestId("station-export-go").click();
  await expect(state).toHaveText(fill(row("en", "Export, too large"), { limit: 40 }));
  await expect(page.getByTestId("station-export-retry")).toHaveCount(0);
  expect(downloaded, "no file is offered").toBe(false);
});
