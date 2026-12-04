import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";
import { setSlider } from "./helpers";

// The KPI strip (docs/design/spec-one-fact-one-place.md, section 3 and acceptance 7c): empty until a station is selected, then that station's values at the time bar's hour.
const row = (lang: "en" | "ja", ns: string, key: string) => SERVED_COPY[ns]![lang]![key]!;
const cells = ["net", "pv", "demand"] as const;

for (const lang of ["en", "ja"] as const)
  test(`with nothing selected every cell reads "\u2014", the hint is drawn, and no count, sum or scope is: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name === "phone", "a phone has the KPI row in its sheet (below)");
    await page.goto(`/map?lang=${lang}`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    const strip = page.getByTestId("scope-bar");
    for (const c of cells) await expect(page.getByTestId(`scope-figure-${c}`)).toHaveText("\u2014");
    await expect(page.getByTestId("strip-hint")).toHaveText(row(lang, "workbench", "KPI strip, hint"));
    await expect(strip).toHaveAttribute("aria-label", row(lang, "workbench", "KPI strip, no selection"));
    // No national or area sum, no scope name, no count and no hour in the strip.
    const text = await strip.innerText();
    expect(text).not.toMatch(/\d/);
    await expect(page.getByTestId("scope-name")).toHaveCount(0);
    await expect(page.getByTestId("scope-hour")).toHaveCount(0);
    await expect(page.getByTestId("scope-basis")).toHaveCount(0);
    await expect(page.getByTestId("scope-cell-headroom")).toHaveCount(0);
  });

test("with a station selected the cells show its values in MW, the hint is gone, and moving the time bar changes them", async ({
  page,
}, info) => {
  test.skip(info.project.name === "phone", "a phone has the KPI row in its sheet (below)");
  await page.goto("/map?lang=en&st=AREA_A%2FS01");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await expect(page.getByTestId("strip-hint")).toHaveCount(0);
  const read = async () => Promise.all(cells.map((c) => page.getByTestId(`scope-figure-${c}`).innerText()));
  const before = await read();
  for (const v of before) expect(v).toMatch(/MW/);
  await setSlider(page, 5000);
  await expect.poll(read).not.toEqual(before);
  // The time itself is not written in the strip.
  await expect(page.getByTestId("scope-bar")).not.toContainText(/2024|:00/);
});

for (const lang of ["en", "ja"] as const)
  test(`a selected station that is not counted shows its values, the mark and its reason in the strip: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the width is set here");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/map?lang=${lang}&st=AREA_A%2FS08`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    const mark = page.getByTestId("strip-not-counted");
    await expect(mark).toContainText(row(lang, "workbench", "KPI strip, not counted"));
    await expect(page.getByTestId("strip-not-counted-reason")).toContainText(
      row(lang, "grid-web", "notCounted.series-shared"),
    );
    await expect(page.getByTestId("strip-hint")).toHaveCount(0);
    // At 1100 the reason goes behind the mark's info button; the mark stays.
    await page.setViewportSize({ width: 1100, height: 900 });
    await expect(mark).toBeVisible();
    await expect(page.getByTestId("strip-not-counted-reason")).toBeHidden();
    const button = page.getByTestId("strip-not-counted-info-button");
    await button.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("strip-not-counted-info-popover")).toContainText(
      row(lang, "grid-web", "notCounted.series-shared"),
    );
    await page.keyboard.press("Escape");
    await expect(button).toBeFocused();
  });
