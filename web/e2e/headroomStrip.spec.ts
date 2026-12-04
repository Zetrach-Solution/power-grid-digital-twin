import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";

// The headroom page's strip and Headroom tab (docs/design/spec-one-fact-one-place.md section 4; acceptance 4 and 7(b) to (f)). Rows are read from the served copy by key.
const row = (lang: "en" | "ja", ns: string, key: string) => SERVED_COPY[ns]![lang]![key]!;

for (const lang of ["en", "ja"] as const)
  test(`with nothing selected each strip cell reads a dash, the hint is drawn, and no count, sum or time card is: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the width is set here");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/map?layer=headroom&lang=${lang}`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    const strip = page.getByTestId("scope-bar");
    await expect(strip.getByTestId("strip-cell-reverse")).toContainText(
      row(lang, "headroom", "Strip, cell, added generation"),
    );
    await expect(strip.getByTestId("strip-cell-load")).toContainText(row(lang, "headroom", "Strip, cell, added load"));
    for (const kind of ["reverse", "load"]) await expect(page.getByTestId(`strip-figure-${kind}`)).toHaveText("—");
    await expect(page.getByTestId("strip-hint")).toHaveText(row(lang, "workbench", "KPI strip, hint"));
    await expect(strip).not.toContainText(/\d/);
    await expect(page.getByTestId("scope-name")).toHaveCount(0);
    // Headroom is a whole-year value: no time card under the map.
    await expect(page.getByTestId("frame-time")).toHaveCount(0);
  });

for (const width of [1440, 1366, 1280, 1100])
  test(`the caveat's link stays in the strip with and without a substation at ${width}, and the line drops into an info button where it is narrow`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the width is set here");
    await page.setViewportSize({ width, height: 800 });
    for (const query of ["", "&st=AREA_A%2FS02"]) {
      await page.goto(`/map?layer=headroom&lang=en${query}`);
      await expect(page.getByTestId("map-region")).toBeVisible();
      await expect(page.getByTestId("strip-caveat-link-button")).toBeVisible();
      const box = (await page.getByTestId("strip-caveat-link-button").boundingBox())!;
      expect(box.x + box.width, "the link is inside the window").toBeLessThanOrEqual(width);
      if (width >= 1280) await expect(page.getByTestId("strip-caveat-line")).toBeVisible();
      else {
        await expect(page.getByTestId("strip-caveat-line")).toBeHidden();
        await page.getByTestId("strip-caveat-info-button").click();
        await expect(page.getByTestId("strip-caveat-info-popover")).toContainText(
          row("en", "headroom", "Headroom, caveat, member, lead"),
        );
        await page.keyboard.press("Escape");
      }
    }
  });

test("a selected station with no value on a side shows the short reason in that cell, and the full sentence in the cell for assistive technology", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the width is set here");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/map?layer=headroom&lang=en&st=AREA_C%2FS16");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const cell = page.getByTestId("strip-cell-reverse");
  await expect(cell).toContainText(row("en", "headroom", "Strip, cell, added generation, this substation"));
  await expect(cell).toContainText(row("en", "workbench", "Why, short, no-capacity"));
  await expect(cell).toContainText(/No value|operating capacity/i);
  await expect(page.getByTestId("strip-hint")).toHaveCount(0);
});

for (const lang of ["en", "ja"] as const)
  test(`the Headroom tab at Japan states the count once, and each area bar has its own count as a tooltip and an accessible name: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the width is set here");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/map?layer=headroom&lang=${lang}`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    const head = page.getByTestId("headroom-head");
    await expect(head).toContainText(/\d+.*\d+/);
    await page.getByTestId("headroom-head-info-button").click();
    await expect(page.getByTestId("headroom-head-info-popover")).toContainText(/\d/);
    await page.keyboard.press("Escape");
    const bars = page.getByTestId("headroom-bar");
    const n = await bars.count();
    expect(n).toBeGreaterThan(0);
    for (let i = 0; i < n; i++) {
      const label = await bars.nth(i).getAttribute("aria-label");
      expect(label, `bar ${i}`).toMatch(/\d/);
      await expect(bars.nth(i)).toHaveAttribute("title", label!);
      // The bar's name carries its two counts: "{n} of {m}" in English, "{m}か所中{n}か所" in Japanese. cjk-ok: ja-ui
      expect(label, `bar ${i}`).toMatch(lang === "en" ? /\d+ of \d+/ : /\d+か所中\d+か所/); // cjk-ok: ja-ui
    }
  });

// At the 280 px default nothing in the Headroom tab runs past the dock: the national bars, the three figures, the duration curve and the capacity block (carried from Zetrach-Solution/power-grid-dt-history#1607).
for (const query of ["", "&st=AREA_A%2FS02"])
  test(`at 280 px nothing in the Headroom tab runs past the dock (${query ? "a station" : "Japan"})`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the width is set here");
    await page.setViewportSize({ width: 1366, height: 800 });
    await page.goto(`/map?layer=headroom&lang=en${query}`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    await expect(page.getByTestId(query ? "median" : "headroom-bars")).toBeVisible();
    const over = await page.getByTestId("dock-inspector").evaluate((dock) => {
      const d = dock.getBoundingClientRect();
      const out: string[] = [];
      for (const el of Array.from(dock.querySelectorAll("*"))) {
        const r = el.getBoundingClientRect();
        if (r.width > 0 && (r.right > d.right + 1 || r.left < d.left - 1))
          out.push(`${el.tagName} ${el.getAttribute("data-testid") ?? ""} ${Math.round(r.right - d.right)}`);
      }
      return { width: Math.round(d.width), out };
    });
    expect(over.width).toBe(280);
    expect(over.out).toEqual([]);
  });

// Headroom is a whole-year value: no time card under the map, and no time row in the phone's sheet.
test("the headroom page has no time row in the phone's sheet", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "the sheet is the phone layout");
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await expect(page.getByTestId("strip-cell-reverse")).toBeVisible();
  await expect(page.getByTestId("phone-hour")).toHaveCount(0);
});
