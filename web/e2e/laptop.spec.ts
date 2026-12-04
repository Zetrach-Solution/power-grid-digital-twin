import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";
import { cursorHour, open, openNational, setSlider } from "./helpers";

// The most common laptop is 1536x639 CSS px (125% scaling): the Designer's first real-Chrome walk. The net-flow map keeps its height, the way back to the opening hour stays in view
// with the slider, and the keyboard steps the cursor by a day.
// eslint-disable-next-line no-empty-pattern
test.beforeEach(({}, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
});

// The status bar is one 26 px line on a desktop (spec section 9) and the time panel is min(12rem, 22vh): the canvas keeps 240 px (spec Zetrach-Solution/power-grid-dt-history#1519) at the two laptop sizes, in both themes.
for (const [w, h] of [
  [1366, 768],
  [1536, 639],
] as const)
  for (const theme of ["dark", "light"] as const)
    test(`at ${w}x${h} the canvas keeps 240 px and the status bar is one line: ${theme}`, async ({ page }) => {
      await page.setViewportSize({ width: w, height: h });
      await page.addInitScript((t) => localStorage.setItem("pgdt.theme", t), theme);
      await open(page, "/map?lang=en");
      expect((await page.getByTestId("map-canvas-area").boundingBox())!.height).toBeGreaterThanOrEqual(240);
      expect((await page.getByTestId("frame-status-bar").boundingBox())!.height).toBeLessThanOrEqual(27);
    });

test("at 1536x639 the net-flow map has at least 240 px, and the slider is in view in the time card", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1536, height: 639 });
  await openNational(page, "/map?lang=en");
  await expect(page.getByTestId("time-region")).toBeVisible();
  const canvas = (await page.getByTestId("map-canvas-area").boundingBox())!;
  expect(canvas.height).toBeGreaterThanOrEqual(240);
  // The slider stands inside the time region's visible box, without scrolling.
  const region = (await page.getByTestId("time-region").boundingBox())!;
  const b = (await page.getByTestId("cursor-slider").boundingBox())!;
  expect(b.y).toBeGreaterThanOrEqual(region.y - 0.5);
  expect(b.y + b.height).toBeLessThanOrEqual(region.y + region.height + 0.5);
  // The mode caption, the time text and the slider share one row, so the bar is one control tall.
  expect((await page.getByTestId("cursor-bar").boundingBox())!.height).toBeLessThan(56);
});

test("the slider steps a day on Page Up and Page Down, and an hour on the arrow keys", async ({ page }) => {
  await page.setViewportSize({ width: 1536, height: 639 });
  await open(page, "/map?lang=en");
  await setSlider(page, 5000);
  await page.getByTestId("cursor-slider").focus();
  await page.keyboard.press("ArrowRight");
  expect(await cursorHour(page)).toBe(5001);
  await page.keyboard.press("PageUp");
  expect(await cursorHour(page)).toBe(5025);
  await page.keyboard.press("PageDown");
  await page.keyboard.press("PageDown");
  expect(await cursorHour(page)).toBe(4977);
});

test("the slider says which keys it answers to while it has the focus, in the PM's row, and the bar does not grow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1536, height: 639 });
  await open(page, "/map?lang=en");
  const hint = page.getByTestId("cursor-keys-hint");
  const slider = page.getByTestId("cursor-slider");
  await expect(hint).toBeHidden();
  const before = (await page.getByTestId("cursor-bar").boundingBox())!.height;
  await slider.focus();
  await expect(hint).toBeVisible();
  await expect(hint).toHaveText(SERVED_COPY["workbench-controls"]!.en["Cursor, keys hint"]!);
  expect((await page.getByTestId("cursor-bar").boundingBox())!.height).toBe(before);
  // It is also the slider's description for a screen reader.
  await expect(slider).toHaveAttribute("aria-describedby", "cursor-keys-hint");
  await page.getByTestId("cursor-text").first().click();
  await slider.blur();
  await expect(hint).toBeHidden();
});

// The glyph boxes of an element's text, not its layout box (the time value's element is wider than its text).
const textBoxes = (page: import("@playwright/test").Page, testId: string) =>
  page.getByTestId(testId).evaluate((el) => {
    const range = document.createRange();
    range.selectNodeContents(el);
    return [...range.getClientRects()].map((r) => ({ x: r.x, y: r.y, w: r.width, h: r.height }));
  });
const meets = (a: { x: number; y: number; w: number; h: number }, b: typeof a) =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

for (const [width, height] of [
  [1440, 900],
  [1536, 639],
] as const)
  for (const lang of ["en", "ja"] as const)
    test(`at ${width}x${height} (${lang}) the keys hint covers neither the time value nor the not-drawn notes`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height });
      await openNational(page, `/map?lang=${lang}`);
      await setSlider(page, 5000);
      await page.getByTestId("cursor-slider").focus();
      const hint = (await page.getByTestId("cursor-keys-hint").boundingBox())!;
      const box = { x: hint.x, y: hint.y, w: hint.width, h: hint.height };
      for (const id of ["cursor-text", "map-note-no-area", "map-note-unplaced"])
        for (const r of await textBoxes(page, id)) expect(meets(box, r), id).toBe(false);
    });
