import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test, type Page } from "./base";
import { measure } from "./measure";

// The acceptance of docs/design/spec-one-fact-one-place.md section 7, as one place. Items that another spec already holds are indexed here, so a reader finds each one by its number:
//   4 the credit                      mapCredit.spec.ts, basemapOn.spec.ts
//   5 the inspector splitter          inspectorDock.spec.ts
//   7a every info button              infoButton.spec.ts, statusClaim.spec.ts, headroomStrip.spec.ts
//   7b the share bars' counts         inspectorProfile.spec.ts, headroomStrip.spec.ts
//   7c the net-flow strip             kpiStrip.spec.ts
//   7d the claim below 1100           statusClaim.spec.ts
//   7e, 7f the headroom strip         headroomStrip.spec.ts, headroomCellRule.spec.ts
//   7g the claim at every width       statusClaim.spec.ts, oneFact.spec.ts
// This file holds 1, 2, 3 (the time, the claim, the caveat and the period) and 6, which have no other home.

const SIZES = [
  { w: 1366, h: 768, before: 2063 },
  { w: 1536, h: 864, before: 2098 },
  { w: 1920, h: 1080, before: 2340 },
] as const;

for (const lang of ["en", "ja"] as const)
  for (const s of SIZES) {
    test(`acceptance 1 and 2 at ${s.w} x ${s.h}: the map's share and the text outside it, ${lang}`, async ({
      page,
    }, info) => {
      test.skip(info.project.name !== "desktop", "the size is set here");
      await page.setViewportSize({ width: s.w, height: s.h });
      await page.goto(`/map?lang=${lang}`);
      await expect(page.getByTestId("map-region")).toBeVisible();
      await page.waitForTimeout(600);
      const m = await measure(page);
      // 65% of the window with the inspector open; the spec's figure at 1366 is 64.5 where the bars leave no more (the Designer's amendment of 2026-11-19).
      expect(m.share!, `map share ${JSON.stringify(m.map)}`).toBeGreaterThanOrEqual(s.w === 1366 ? 64.5 : 65);
      // The text outside the map is at most half of the served page's figure before the change, counted by the same helper (the before figures are the Designer's own run).
      expect(m.charsOutside, `chars outside the map: ${m.charsOutside}`).toBeLessThanOrEqual(
        Math.round(s.before * 0.5),
      );
    });
  }

test("acceptance 1: with the inspector collapsed the map is at least 80% of a 1366 x 768 window", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await page.keyboard.press("]");
  await page.waitForTimeout(600);
  expect((await measure(page)).share!).toBeGreaterThanOrEqual(80);
});

// ---- Acceptance 3: each row of the table in section 1, counted by its copy row key, with the info popovers opened one after another (they close each other, so the page's visible text is
// the union of the page and of each popover in turn).
const row = (lang: "en" | "ja", ns: string, key: string) => {
  const v = SERVED_COPY[ns]?.[lang]?.[key];
  if (v === undefined) throw new Error(`no copy row ${ns} / ${key}`);
  return v;
};
/** A row's fixed words, in order, as a pattern: placeholders match anything short. */
const pattern = (text: string) =>
  new RegExp(
    text
      .split(/\{[a-z_]+\}/)
      .map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
      .join(".{0,40}"),
  );

/** The visible text of the page, of the inspector's Data and Method tabs, and of every info popover, as separate blocks (each is a list of the visible elements' own text). */
const everything = async (page: Page, tabs: boolean) => {
  const read = () =>
    page.evaluate(() => {
      const out: string[] = [];
      for (const el of document.querySelectorAll("body *")) {
        const own = [...el.childNodes]
          .filter((x) => x.nodeType === 3)
          .map((x) => x.textContent ?? "")
          .join("")
          .replace(/\s+/g, " ")
          .trim();
        if (!own) continue;
        const b = (el as HTMLElement).getBoundingClientRect();
        if (b.width > 0 && b.height > 0 && getComputedStyle(el).visibility !== "hidden") out.push(own);
      }
      return out;
    });
  const blocks: string[][] = [await read()];
  const openPopovers = async () => {
    // Every info button, and the strip's link to what the value is and its limits (its popover holds the rest of the caveat: the lead sentence is the strip's own line, so the count of the lead row stays 1 with that popover open).
    const buttons = page.locator(
      '[data-testid$="info-button"], [data-testid$="-info-button"], [data-testid="strip-caveat-link-button"]',
    );
    const n = await buttons.count();
    for (let i = 0; i < n; i++) {
      const b = buttons.nth(i);
      if (!(await b.isVisible())) continue;
      await b.click();
      await page.waitForTimeout(150);
      blocks.push(await read());
      await page.keyboard.press("Escape");
    }
  };
  await openPopovers();
  if (tabs)
    for (const tab of ["data", "method"]) {
      const t = page.getByTestId(`inspector-tab-${tab}`);
      if (!(await t.count())) continue;
      await t.click();
      await page.waitForTimeout(300);
      blocks.push(await read());
      await openPopovers();
    }
  return blocks;
};
/** How many of the blocks' elements carry the row; the popovers repeat the page's elements, so the largest count over the blocks is the count. */
const count = (blocks: string[][], re: RegExp) => Math.max(...blocks.map((b) => b.filter((t) => re.test(t)).length));

for (const lang of ["en", "ja"] as const)
  test(`acceptance 3: the not-validated row is on each page once, and the screening caveat and the period are where the table says: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set here");
    await page.setViewportSize({ width: 1366, height: 768 });
    const claim = pattern(row(lang, "workbench", "Status bar, claim"));
    const lead = pattern(row(lang, "headroom", "Headroom, caveat, member, lead"));
    const period = row(lang, "workbench", "Top bar, period");

    // Net flow: the claim once; the screening caveat nowhere; no element of the top bar carries the period.
    await page.goto(`/map?lang=${lang}`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    const net = await everything(page, true);
    expect(count(net, claim), "net flow: the not-validated row").toBe(1);
    expect(count(net, lead), "net flow: the screening caveat").toBe(0);
    // Each element's own text in the header bar, the row looked for inside it: the bar's whole text (logo, breadcrumb, controls) would never equal the row, so a whole-text comparison cannot fail.
    const headerTexts = () =>
      page.getByTestId("frame-top-bar").evaluate((bar) =>
        [bar, ...bar.querySelectorAll("*")].map((el) =>
          [...el.childNodes]
            .filter((x) => x.nodeType === 3)
            .map((x) => x.textContent ?? "")
            .join("")
            .trim(),
        ),
      );
    expect(
      (await headerTexts()).filter((t) => t.includes(period)),
      "the header bar carries the period row",
    ).toEqual([]);
    // The check bites: the row written into one element of the header bar is found.
    await page.getByTestId("frame-top-bar").evaluate((bar, text) => {
      const probe = document.createElement("span");
      probe.setAttribute("data-probe", "");
      probe.textContent = text;
      bar.appendChild(probe);
    }, period);
    expect((await headerTexts()).filter((t) => t.includes(period)).length, "the period check finds a planted row").toBe(
      1,
    );
    await page.getByTestId("frame-top-bar").evaluate((bar) => bar.querySelector("[data-probe]")?.remove());

    // Headroom: the claim once, and the caveat's lead line once (it is the strip's, at this width).
    await page.goto(`/map?layer=headroom&lang=${lang}`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    const hr = await everything(page, true);
    expect(count(hr, claim), "headroom: the not-validated row").toBe(1);
    expect(count(hr, lead), "headroom: the caveat row").toBe(1);
    expect(
      (await headerTexts()).filter((t) => t.includes(period)),
      "headroom: the header bar carries the period row",
    ).toEqual([]);
  });

// The headroom figure is on the net-flow page nowhere: the strip's two cells of the headroom page and the headroom statistic's wording are not drawn there, on the page, the Data and Method tabs
// or any popover.
for (const lang of ["en", "ja"] as const)
  test(`acceptance 3: the headroom figure is on the net-flow page nowhere: ${lang}`, async ({ page }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set here");
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.goto(`/map?lang=${lang}&st=AREA_A%2FS01`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    const blocks = await everything(page, true);
    for (const key of [
      "Strip, cell, added generation",
      "Strip, cell, added load",
      "Strip, cell, added generation, this substation",
      "Strip, cell, added load, this substation",
      "Card label, median",
    ]) {
      expect(count(blocks, pattern(row(lang, "headroom", key))), `net flow: "${key}"`).toBe(0);
    }
  });

// The inspector repeats no cell of the strip: at a station the strip's cells carry its figures, and nothing of the strip's own (a cell, a figure of a cell) is drawn inside the inspector. The
// inspector's chart legitimately writes numbers of its own (axis ticks, the lowest net flow), so the check is on the strip's elements, never on a value that could coincide.
test("acceptance 3: the inspector has no element repeating a cell of the strip", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/map?lang=en&st=AREA_A%2FS01");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const cells = await page.locator('[data-testid^="scope-cell-"]').count();
  expect(cells, "the strip has its cells").toBeGreaterThanOrEqual(3);
  const inInspector = await page
    .getByTestId("dock-inspector")
    .evaluate((box) =>
      [...box.querySelectorAll("[data-testid]")]
        .map((e) => e.getAttribute("data-testid")!)
        .filter((id) => /^(scope-cell|scope-figure|scope-label|key-figure|inspector-figure)/.test(id)),
    );
  expect(inInspector, "strip elements inside the inspector").toEqual([]);
});

// The time is written in one place, the time card (the first row of the table in section 1): its hour label appears once on the page, not in a sentence bar, a label or an inspector line.
test("acceptance 3: the time card's hour label is the one place the time is written", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/map?lang=en&t=3000");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const label = (await page.getByTestId("cursor-text").innerText()).trim();
  const blocks = await everything(page, true);
  expect(count(blocks, new RegExp(label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))), `"${label}" on the page`).toBe(1);
});

// ---- Acceptance 6: the headroom page has no time card, and the resource-type control shows the types the data serves.
test("acceptance 6: the headroom page has no time card and the map keeps the full height", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await expect(page.getByTestId("frame-time")).toHaveCount(0);
  const hr = (await measure(page)).map!;
  const main = (await page.getByTestId("frame-main").boundingBox())!;
  expect(hr[3]).toBeGreaterThanOrEqual(main.height - 1);
  // One entry per served side (the API serves Added generation and Added load today), and nothing for a type that is not served: the control's entries are exactly the strip's cells.
  const entries = await page
    .locator('[data-testid^="resource-"]:not([data-testid="resource-type"])')
    .evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")));
  expect(entries.sort()).toEqual(["resource-load", "resource-reverse"]);
  const cells = await page
    .locator('[data-testid^="strip-cell-"]')
    .evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")));
  expect(cells.sort()).toEqual(["strip-cell-load", "strip-cell-reverse"]);
});
