import { expect, test } from "./base";
import { createFixtureData } from "../src/data/fixture";

// The Validation view of Monitoring (Zetrach-Solution/power-grid-dt-history#799 item 18, docs/design/spec-accuracy-panel.md, spec-monitoring.md): one card per area in one fixed order, up to four blocks each, the row each cell shows named by
// the key, partial figures apart, nothing graded, nothing sorted. From 1280 two columns in reading order; on a phone each card is a 44 px row that opens in place, one at a time.

const VERDICT =
  /accurate|accuracy|precise|reliab|trustworth|\bgood\b|\bpoor\b|validated|verified|passes|最高|優れ|信頼できる/i; // cjk-ok: ja-ui
const BLOCKS = ["whole", "partial", "monthly", "total"] as const;

for (const lang of ["en", "ja"] as const)
  test(`the Validation view opens on its own route and shows one card per area from the key: ${lang}`, async ({
    page,
  }, info) => {
    const areas = (await createFixtureData("member").getBundle()).areas;
    await page.goto(`/monitoring/validation?lang=${lang}`);
    await expect(page.getByTestId("monitoring-tab-validation")).toHaveAttribute("aria-selected", "true");
    await expect(page.getByTestId("validation-page")).toBeVisible();
    // The header: sums from the published per-area counts; the two kinds are separate lines.
    await expect(page.getByTestId("accuracy-header-whole")).toContainText("16");
    await expect(page.getByTestId("accuracy-header-partial")).toContainText("9");
    // One card per area, in the fixed order; no control sorts.
    const ids = await page
      .getByTestId("accuracy-areas")
      .locator(":scope > li")
      .evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")));
    expect(ids).toEqual(areas.map((a) => `accuracy-area-${a}`));
    const phone = info.project.name === "phone";
    if (!phone) {
      // Every block has its basis line; the partial block is set apart the same way on every card.
      for (const a of areas) {
        for (const b of BLOCKS)
          if (a !== "AREA_C") await expect(page.getByTestId(`accuracy-card-${b}-${a}`)).toBeVisible();
        if (a !== "AREA_C")
          await expect(page.getByTestId(`accuracy-card-partial-${a}`)).toHaveCSS("border-left-width", "2px");
      }
      const rules = await page
        .locator('[data-testid^="accuracy-card-partial-"]')
        .evaluateAll((els) => [
          ...new Set(els.map((e) => `${getComputedStyle(e).borderLeftColor}|${getComputedStyle(e).backgroundColor}`)),
        ]);
      expect(rules.length, "the partial block's rule and ground").toBe(1);
      // The calibration area: its mark and a scored cell; no other card carries the mark.
      await expect(page.getByTestId("accuracy-calibration-AREA_A")).toBeVisible();
      await expect(page.getByTestId("accuracy-calibration-AREA_B")).toHaveCount(0);
      await expect(page.getByTestId("accuracy-whole-AREA_A")).toContainText("14");
      // A count below the key's own threshold is marked in words and bold; one at or above it is not.
      await expect(page.getByTestId("accuracy-whole-AREA_A-small")).toBeVisible();
      await expect(page.getByTestId("accuracy-whole-AREA_A-n")).toHaveCSS("font-weight", "700");
      await expect(page.getByTestId("accuracy-whole-AREA_A-n")).toHaveText("14");
      await expect(page.getByTestId("accuracy-partial-AREA_B-small")).toBeVisible();
      // Below the threshold: the count only, no median. Its partial figures are in the partial block.
      await expect(page.getByTestId("accuracy-whole-AREA_B")).toContainText("2");
      await expect(page.getByTestId("accuracy-whole-AREA_B")).not.toContainText(/0\.\d/);
      await expect(page.getByTestId("accuracy-partial-AREA_B")).toContainText("9");
      // No station-level truth: said in the whole and the partial block; the monthly ratio and the area total are still there.
      await expect(page.getByTestId("accuracy-whole-AREA_C-none")).toBeVisible();
      // ... once, for the card: neither block is drawn, so the fact has no heading and no basis line of its own.
      await expect(page.getByTestId("accuracy-card-whole-AREA_C")).toHaveCount(0);
      await expect(page.getByTestId("accuracy-card-partial-AREA_C")).toHaveCount(0);
      await expect(page.getByTestId("accuracy-partial-AREA_C-none")).toHaveCount(0);
      await expect(page.getByTestId("accuracy-monthly-AREA_C")).toBeVisible();
      // Outside the band in words, only where the key puts it.
      await expect(page.getByTestId("accuracy-outside-AREA_C")).toBeVisible();
      await expect(page.getByTestId("accuracy-outside-AREA_A")).toHaveCount(0);
      // A definition list: a label and its value row by row. One rounding: r and the monthly ratio take two decimals, CV-RMSE one.
      await expect(page.getByTestId("accuracy-whole-AREA_A").locator("dt")).toHaveCount(3);
      await expect(page.getByTestId("accuracy-whole-AREA_A").locator("dd").nth(1)).toHaveText(/^0[.,]\d{2}$/);
      await expect(page.getByTestId("accuracy-whole-AREA_A").locator("dd").nth(2)).toHaveText(/^\d+[.,]\d$/);
      await expect(page.getByTestId("accuracy-monthly-AREA_A").locator("dd").nth(0)).toHaveText(/^\d[.,]\d{2}$/);
      await expect(page.getByTestId("accuracy-monthly-AREA_A").locator("dd").nth(1)).toHaveText(
        /^\d[.,]\d{2}(\s?to\s?|〜)\d[.,]\d{2}$/,
      );
      // The capture is shown as the key publishes it (whole percent today), and the band beside it.
      await expect(page.getByTestId("accuracy-total-AREA_A").locator("dd").nth(0)).toHaveText(/^\d+$/);
      // No colour that varies with a value: every figure line of a block has the same computed colour.
      for (const b of BLOCKS) {
        const colours = await page
          .locator(`[data-testid^="accuracy-${b}-"]`)
          .evaluateAll((els) => [...new Set(els.map((e) => getComputedStyle(e).color))]);
        expect(colours.length, `${b}: text colours`).toBeLessThanOrEqual(2);
      }
      // Two columns from 1280 in reading order; one column below.
      const w = page.viewportSize()!.width;
      const tops = await page
        .getByTestId("accuracy-areas")
        .locator(":scope > li")
        .evaluateAll((els) =>
          els.map((e) => [Math.round(e.getBoundingClientRect().left), Math.round(e.getBoundingClientRect().top)]),
        );
      if (w >= 1280) {
        expect(tops[0]![1]).toBe(tops[1]![1]);
        expect(tops[1]![0]!).toBeGreaterThan(tops[0]![0]!);
        expect(tops[2]![1]!).toBeGreaterThan(tops[0]![1]!);
      } else {
        expect(tops[1]![0]).toBe(tops[0]![0]);
      }
    } else {
      // A phone: collapsed 44 px rows; a row opens that card in place, one at a time.
      const box = (await page.getByTestId("accuracy-area-toggle-AREA_B").boundingBox())!;
      expect(box.height).toBeGreaterThanOrEqual(44);
      await expect(page.getByTestId("accuracy-card-AREA_A")).toBeHidden();
      // The collapsed row is one line and may clip; the open row shows the whole calibration sentence, unclipped.
      const full = await page.getByTestId("accuracy-calibration-AREA_A").evaluate((e) => e.textContent ?? "");
      await page.getByTestId("accuracy-area-toggle-AREA_A").click();
      await expect(page.getByTestId("accuracy-card-AREA_A")).toBeVisible();
      const mark = page.getByTestId("accuracy-calibration-AREA_A");
      await expect(mark).toBeVisible();
      await expect(mark).toHaveText(full);
      const clipped = await mark.evaluate(
        (e) => e.scrollHeight > e.clientHeight + 1 || e.scrollWidth > e.clientWidth + 1,
      );
      expect(clipped, "the calibration sentence is shown whole in the open row").toBe(false);
      for (const b of BLOCKS) await expect(page.getByTestId(`accuracy-card-${b}-AREA_A`)).toBeVisible();
      await page.getByTestId("accuracy-area-toggle-AREA_B").click();
      await expect(page.getByTestId("accuracy-card-AREA_A")).toBeHidden();
      await expect(page.getByTestId("accuracy-card-AREA_B")).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
    }
    // No verdict word anywhere on the page.
    expect(await page.getByTestId("validation-page").innerText()).not.toMatch(VERDICT);
  });

test("the Validation view and the Status view switch, and Documentation no longer has a Validation tab", async ({
  page,
}) => {
  await page.goto("/monitoring?lang=en");
  await page.getByTestId("monitoring-tab-validation").click();
  await expect(page.getByTestId("validation-page")).toBeVisible();
  await page.getByTestId("monitoring-tab-status").click();
  await expect(page.getByTestId("monitoring-status")).toBeVisible();
  await page.goto("/docs/method?lang=en");
  await expect(page.getByTestId("method-page")).toBeVisible();
  await expect(page.getByTestId("docs-tab-validation")).toHaveCount(0);
});
