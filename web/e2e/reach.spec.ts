import { expect, test, type Page } from "./base";
import { createFixtureData } from "../src/data/fixture";
import { pickArea } from "./helpers";
import { RASTER } from "./ports";

// Every inspector control is reachable at every width, whatever is selected (docs/design/spec-shell-control.md section 8, "The frame by width"). With nothing selected: a phone's sheet is already
// there at its peek, a tablet's drawer opens by the Details panel button, and the desktop's dock is open. Choosing an area must not close the panel that holds the area control.

const WIDTHS = [
  { width: 390, height: 844, band: "phone" },
  { width: 768, height: 1024, band: "tablet" },
  { width: 1024, height: 768, band: "tablet" },
  { width: 1440, height: 900, band: "desktop" },
] as const;

/** Brings the inspector into view with nothing selected, the way a member would at this width. */
const openInspector = async (page: Page, band: (typeof WIDTHS)[number]["band"]) => {
  const dock = page.getByTestId("dock-inspector");
  if (band === "tablet") {
    // The net-flow map opens with its opening station selected, which opens the drawer by itself; the headroom map opens with nothing selected and the button is the way in.
    if ((await dock.count()) === 0) await page.getByTestId("details-button").click();
  } else if (band === "phone") {
    // The sheet is always present, at its peek; the handle lifts it.
    await expect(dock).toHaveAttribute("data-snap", "peek");
    await page.getByTestId("dock-sheet-handle").click();
    await page.getByTestId("dock-sheet-handle").click();
  }
  await expect(dock).toBeVisible();
  // The headroom page's function controls are the first block of its Data tab; the net-flow page's are under Display, in the map toolbar or the phone sheet's controls (Zetrach-Solution/power-grid-dt-history#1805, slice 3).
  if (new URL(page.url()).searchParams.get("layer") === "headroom")
    await page.getByTestId("inspector-tab-data").click();
  else await page.getByTestId("display-button").click();
  await expect(page.getByTestId("function-region")).toBeVisible();
};

for (const { width, height, band } of WIDTHS)
  for (const layer of ["headroom", "net"] as const)
    test(`whatever is selected every control of the ${layer} map's inspector is reachable and choosing an area leaves the panel open: ${width} px`, async ({
      page,
    }, info) => {
      test.skip(info.project.name !== "desktop", "the width is set here");
      await page.setViewportSize({ width, height });
      await page.goto(`/map?layer=${layer}&lang=en`);
      await expect(page.getByTestId("map-region")).toBeVisible();
      if (layer === "headroom") await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "");
      await openInspector(page, band);
      const reach = async (id: string) => {
        const el = page.getByTestId(id).first();
        await el.scrollIntoViewIfNeeded();
        await expect(el, id).toBeVisible();
        return el;
      };
      // The area filter and "All areas": choosing an area does not close the panel, and the way back to all areas is still there.
      await (await reach("area-AREA_B")).click();
      await expect(page.getByTestId("dock-inspector")).toBeVisible();
      await (await reach("area-all")).click();
      await expect(page.getByTestId("dock-inspector")).toBeVisible();
      if (layer === "headroom") {
        await reach("direction-echo");
        await (await reach("tech-pv")).click();
        await (await reach("toggle-long-feeder")).click();
        const [download] = await Promise.all([page.waitForEvent("download"), (await reach("export")).click()]);
        expect(download.suggestedFilename()).toMatch(/\.csv$/);
      } else {
        // With nothing selected the panel opens on what to click (Zetrach-Solution/power-grid-dt-history#1805); the series are the time dock's, not the inspector's. Escape closes Display and leaves the panel open.
        await page.keyboard.press("Escape");
        await expect(page.getByTestId("display-panel")).toHaveCount(0);
        await expect(page.getByTestId("dock-inspector")).toBeVisible();
        await reach("inspector-empty-click");
        await expect(page.getByTestId("dock-inspector").getByTestId("dock-variables")).toHaveCount(0);
      }
      // A tablet's drawer and a phone's sheet go back by Escape: the drawer closes, the sheet returns to its peek and stays.
      if (band !== "desktop") {
        await page.keyboard.press("Escape");
        if (band === "tablet") await expect(page.getByTestId("dock-inspector")).toHaveCount(0);
        else await expect(page.getByTestId("dock-inspector")).toHaveAttribute("data-snap", "peek");
      }
    });

test("on a phone a change of area returns the sheet to its peek, and the status bar is not drawn", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the width is set here");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  // Below 1100 the status bar is not drawn; the sheet carries the claim once.
  await expect(page.getByTestId("frame-status-bar")).toHaveCount(0);
  await page.getByTestId("dock-sheet-handle").click();
  await page.getByTestId("dock-sheet-handle").click();
  await expect(page.getByTestId("dock-inspector")).toHaveAttribute("data-snap", "full");
  await page.getByTestId("inspector-tab-data").click();
  await page.getByTestId("area-AREA_B").first().click();
  await expect(page.getByTestId("dock-inspector")).toHaveAttribute("data-snap", "peek");
});

test("choosing a municipality is a selected scope: it opens a tablet's drawer on the list of its substations", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the width is set here");
  await page.setViewportSize({ width: 768, height: 1024 });
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await expect(page.getByTestId("dock-inspector")).toHaveCount(0);
  const bundle = await createFixtureData("member").getBundle();
  const town = bundle.units.find((u) => u.municipality && u.area === "AREA_B")!.municipality!;
  await page.getByTestId("map-search-input").fill(town);
  await page.getByTestId("map-search-municipality").filter({ hasText: town }).click();
  await expect(page.getByTestId("dock-inspector")).toBeVisible();
  await expect(page.getByTestId("place-list")).toBeVisible();
});

for (const [path, name] of [
  ["/map?layer=headroom", "headroom"],
  ["/map?layer=net", "net flow"],
] as const)
  test(`at 768 the open drawer is the topmost thing over its whole height and starts below the toolbar and the search field: ${name}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the width is set here");
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto(`${path}&lang=en`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    await openInspector(page, "tablet");
    const dock = page.getByTestId("dock-inspector");
    const box = (await dock.boundingBox())!;
    // The drawer starts below everything that floats over the top of the map.
    for (const id of ["map-toolbar", "map-toolbar-strip", "map-search"]) {
      const over = page.getByTestId(id);
      if ((await over.count()) === 0) continue;
      const b = await over.first().boundingBox();
      if (b && b.width > 0 && b.height > 0)
        expect(box.y, `${id} ends above the drawer`).toBeGreaterThanOrEqual(b.y + b.height - 1);
    }
    // The topmost element at the drawer's first row and at its centre belongs to the drawer, not to the map's polygons or to anything over the map.
    const first = (await dock.locator("button, select, input, a, h2, h3, p").first().boundingBox())!;
    const probes = [
      { x: box.x + box.width / 2, y: box.y + box.height / 2 },
      { x: first.x + first.width / 2, y: first.y + first.height / 2 },
      { x: box.x + box.width / 2, y: box.y + box.height - 8 },
    ];
    for (const p of probes) {
      const ours = await page.evaluate(
        ({ x, y }) => !!document.elementFromPoint(x, y)?.closest('[data-testid="dock-inspector"]'),
        p,
      );
      expect(ours, `the drawer is topmost at ${Math.round(p.x)},${Math.round(p.y)}`).toBe(true);
    }
  });

for (const { width, height, band } of WIDTHS)
  if (band !== "desktop")
    test(`the controls are 44 px targets at ${width}: ${band}`, async ({ page }, info) => {
      test.skip(info.project.name !== "desktop", "the width is set here");
      await page.setViewportSize({ width, height });
      await page.goto("/map?layer=net&lang=en");
      await expect(page.getByTestId("map-region")).toBeVisible();
      // The KPI cells switch the layer.
      const ids = ["scope-cell-net", "legend-toggle", ...(band === "tablet" ? ["details-button"] : [])];
      for (const id of ids) {
        const b = await page.getByTestId(id).first().boundingBox();
        expect(b, `${id} is drawn`).not.toBeNull();
        expect(b!.height, `${id} height`).toBeGreaterThanOrEqual(44);
      }
      // The drawer's close control (a tablet's drawer opens by its button).
      if (band === "tablet") {
        if ((await page.getByTestId("dock-inspector").count()) === 0) await page.getByTestId("details-button").click();
        const close = (await page.getByTestId("dock-close").boundingBox())!;
        expect(close.height, "dock-close height").toBeGreaterThanOrEqual(44);
        expect(close.width, "dock-close width").toBeGreaterThanOrEqual(44);
        await page.getByTestId("dock-close").click();
      }
      // Every button in the map's toolbar.
      const heights = await page
        .getByTestId("map-toolbar")
        .locator("button")
        .evaluateAll((els) =>
          els.map((e) => [e.getAttribute("data-testid") ?? e.textContent, e.getBoundingClientRect().height]),
        );
      for (const [label, h] of heights.filter(([, h]) => (h as number) > 0))
        expect(h as number, `toolbar button ${label}`).toBeGreaterThanOrEqual(44);
    });

// The map's credit is drawn only where a basemap is, which is the second build (the one mapCredit.spec uses); with the drawer open it must not lie over the drawer's rows.
test.describe("the map's credit and the open drawer", () => {
  test.use({ baseURL: RASTER });
  const PNG = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==",
    "base64",
  );
  for (const [width, height, lang] of [
    [768, 1024, "en"],
    [1024, 768, "en"],
    [768, 1024, "ja"],
    [1024, 768, "ja"],
  ] as const)
    test(`at ${width} in ${lang} the credit stays out of the drawer, and the drawer's bottom rows are the drawer's`, async ({
      page,
    }, info) => {
      test.skip(info.project.name !== "desktop", "the width is set here");
      await page.route("**/tiles/**", (r) => r.fulfill({ status: 200, contentType: "image/png", body: PNG }));
      await page.setViewportSize({ width, height });
      await page.goto(`/map?layer=headroom&lang=${lang}`);
      await expect(page.locator(".maplibregl-ctrl-attrib")).toHaveCount(1);
      await openInspector(page, "tablet");
      const box = (await page.getByTestId("dock-inspector").boundingBox())!;
      const credit = (await page.locator(".maplibregl-ctrl-attrib").boundingBox())!;
      expect(credit.x + credit.width, "the credit ends left of the drawer").toBeLessThanOrEqual(box.x + 1);
      // The short mark is whole on the page: inside the viewport on the left and the right, and not cut by the drawer.
      const short = (await page.getByTestId("map-credit-short").boundingBox())!;
      expect(short.x, "the credit starts inside the viewport").toBeGreaterThanOrEqual(0);
      expect(short.x + short.width, "the credit ends left of the drawer").toBeLessThanOrEqual(box.x + 1);
      expect((await page.getByTestId("map-credit-short").innerText()).length).toBeGreaterThan(10);
      // Along the drawer's bottom 48 px, every probe lands in the drawer.
      for (const dy of [4, 16, 32, 44])
        for (const fx of [0.1, 0.5, 0.9]) {
          const hit = await page.evaluate(
            ({ x, y }) => !!document.elementFromPoint(x, y)?.closest('[data-testid="dock-inspector"]'),
            { x: box.x + box.width * fx, y: box.y + box.height - dy },
          );
          expect(hit, `topmost at ${fx} of the width, ${dy} px from the bottom`).toBe(true);
        }
    });
});

// The phone's map at 375 x 812 (the Designer's acceptance): the canvas no control covers is at least 200 px tall on both maps, the peek ends at a whole row within 45% of the main area, the notes are in the legend, and
// choosing an area fits that area, not the country.
for (const [layer, name] of [
  ["net", "net flow"],
  ["headroom", "headroom"],
] as const)
  test(`at 375 x 812 the ${name} map keeps a 200 px canvas, no notes in the sheet, and fits a chosen area`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set here");
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto(`/map?layer=${layer}&lang=en`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    await expect(page.getByTestId("dock-inspector")).toHaveAttribute("data-snap", "peek");
    await expect
      .poll(async () => (await page.locator("[data-zoom]").first().boundingBox())?.height ?? 0)
      .toBeGreaterThanOrEqual(200);
    const peek = await page.evaluate(() => {
      const sheet = document.querySelector('[data-testid="dock-inspector"]')!.getBoundingClientRect();
      const cut = (e: Element) => {
        const r = e.getBoundingClientRect();
        return r.height > 0 && r.top < sheet.bottom - 1 && r.bottom > sheet.bottom + 1;
      };
      const said = [...document.querySelectorAll('[data-testid="dock-inspector"] [data-testid^="map-note-"]')];
      // Nothing that says something may run off the peek, and the sentence is not clamped to fewer lines than it has.
      const clamped = said.filter(
        (e) => e.scrollHeight > e.clientHeight + 1 || e.scrollWidth > e.clientWidth + 1,
      ).length;
      const chips = [
        ...document.querySelectorAll(
          '[data-testid="dock-inspector"] button, [data-testid="dock-inspector"] [role=radio]',
        ),
      ];
      return {
        height: sheet.height,
        canvas: sheet.top - (document.querySelector("[data-zoom]")?.getBoundingClientRect().top ?? 0),
        viewport: window.innerHeight,
        notes: said.length,
        saidCut: said.filter(cut).length,
        saidBelow: said.filter((e) => e.getBoundingClientRect().top > sheet.bottom).length,
        chipsCut: chips.filter(cut).length,
        clamped,
      };
    });
    expect(peek.saidCut, JSON.stringify(peek)).toBe(0);
    expect(peek.saidBelow, JSON.stringify(peek)).toBe(0);
    expect(peek.chipsCut, JSON.stringify(peek)).toBe(0);
    expect(peek.clamped, JSON.stringify(peek)).toBe(0);
    // The peek ends at the last whole row of the head within 45% of the main area (the one-third rule is retired), and the canvas no control covers keeps its 200 px.
    expect(peek.height, JSON.stringify(peek)).toBeLessThanOrEqual(peek.viewport * 0.45);
    expect(peek.canvas, JSON.stringify(peek)).toBeGreaterThanOrEqual(200);
    // The map notes are not in the sheet at any snap: they are rows in the legend's body.
    expect(peek.notes, JSON.stringify(peek)).toBe(0);
    // Choosing an area fits that area: the view is on it and it is not the national zoom.
    const opening = await page.evaluate(() => window.__pgdtMap!.bounds());
    await page.getByTestId("dock-sheet-handle").click();
    await page.getByTestId("dock-sheet-handle").click();
    // The area filter is the headroom page's Data tab, and the net-flow page's Display (Zetrach-Solution/power-grid-dt-history#1805, slice 3): pickArea opens whichever this page has.
    await pickArea(page, "AREA_C");
    const bundle = await createFixtureData("member").getBundle();
    const cs = bundle.units.filter((u) => u.area === "AREA_C" && u.centre).map((u) => u.centre!);
    const west = Math.min(...cs.map((c) => c[0]));
    const east = Math.max(...cs.map((c) => c[0]));
    await expect
      .poll(async () => {
        const [w, , e] = await page.evaluate(() => window.__pgdtMap!.bounds());
        return w <= west && e >= east && e - w < (opening[2] - opening[0]) * 0.8;
      })
      .toBe(true);
  });
