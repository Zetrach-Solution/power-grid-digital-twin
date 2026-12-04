import { expect, test } from "./base";
import { open, openingStation, show } from "./helpers";
import { RASTER } from "./ports";

const openHeadroom = async (page: import("@playwright/test").Page) => {
  await page.goto(`/map?layer=headroom&lang=ja&st=${await openingStation()}`);
  await expect(page.getByTestId("map-region")).toBeVisible();
};

// Three things the Zetrach-Solution/power-grid-dt-history#799 item 12 walk found: a popover that reached past the screen's edge on a phone, the slider's key hint drawn over the map's credit, and the four equipment choices
// wrapped into columns two characters wide. Each is read here as a box on the screen.

// The credit is drawn only on a build with a basemap, so this file runs on the one that names a tile server.
test.use({ baseURL: RASTER });

const overlap = (a: { x: number; y: number; width: number; height: number }, b: typeof a) =>
  a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

test("a popover stays inside the window's side gutters on a phone", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "the phone is where it reached past the edge");
  await openHeadroom(page);
  const link = page.getByTestId("strip-caveat-link-button");
  await link.scrollIntoViewIfNeeded();
  await link.click();
  const box = (await page.getByTestId("strip-caveat-link-popover").boundingBox())!;
  const width = page.viewportSize()!.width;
  expect(box.x).toBeGreaterThanOrEqual(11);
  expect(box.x + box.width).toBeLessThanOrEqual(width - 11);
  // Nor does it run under the bar of the five places at the foot: it opens upward where the room is larger.
  expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.y + box.height).toBeLessThanOrEqual(page.viewportSize()!.height - 56);
  // Its text is longer than its room, so it scrolls inside the box, and the end of the text can be brought into view.
  const panel = page.getByTestId("strip-caveat-link-popover");
  const scrolls = await panel.evaluate((e) => {
    const before = e.scrollHeight > e.clientHeight;
    e.scrollTop = e.scrollHeight;
    return before && e.scrollTop + e.clientHeight >= e.scrollHeight - 1;
  });
  expect(scrolls).toBe(true);
});

for (const vp of [
  { width: 1440, height: 900 },
  { width: 1536, height: 639 },
])
  test(`at ${vp.width} x ${vp.height} the slider's key hint does not cover the map's credit`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the window is set by the test; one project runs it");
    await page.setViewportSize(vp);
    await open(page, "/map?lang=ja");
    await page.getByTestId("cursor-slider").focus();
    const hint = page.getByTestId("cursor-keys-hint");
    await expect(hint).toBeVisible();
    const credit = page.locator(".maplibregl-ctrl-attrib").first();
    await expect(credit).toBeVisible();
    const h = (await hint.boundingBox())!;
    expect(h.x).toBeGreaterThanOrEqual(11);
    expect(h.x + h.width).toBeLessThanOrEqual(vp.width - 11);
    expect(overlap(h, (await credit.boundingBox())!)).toBe(false);
  });

test("the four equipment choices sit two by two with room for their words", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the panel's width is the desktop's");
  await openHeadroom(page);
  await show(page, "function");
  const tiles = page.locator('[data-testid^="tech-"]');
  await expect(tiles).toHaveCount(4);
  const boxes = [];
  for (let i = 0; i < 4; i++) boxes.push((await tiles.nth(i).boundingBox())!);
  expect(Math.abs(boxes[0]!.y - boxes[1]!.y)).toBeLessThan(2);
  expect(boxes[2]!.y).toBeGreaterThan(boxes[0]!.y + boxes[0]!.height - 2);
  for (const b of boxes) {
    expect(b.width).toBeGreaterThan(100);
    expect(b.height).toBeLessThan(70);
  }
  // A label breaks before its parenthesised word, never inside it: no line of a tile is one character long.
  for (let i = 0; i < 4; i++) {
    const lines = await tiles.nth(i).evaluate((e) => {
      const range = document.createRange();
      range.selectNodeContents(e);
      const rows = new Map<number, number>();
      for (const r of Array.from(range.getClientRects()))
        rows.set(Math.round(r.top), (rows.get(Math.round(r.top)) ?? 0) + r.width);
      return Array.from(rows.values());
    });
    for (const w of lines) expect(w).toBeGreaterThan(20);
  }
});
