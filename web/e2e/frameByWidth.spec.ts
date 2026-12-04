import { expect, test } from "./base";

// "The frame by width" of docs/design/spec-shell-control.md section 8, walked on the development harness page: at 390, 768 and 1440 the frame is exactly the viewport and the page does not scroll
// sideways; the desktop docks the inspector, the tablet shows it as a drawer over the map once something is selected, the phone as a bottom sheet with three snap heights.

const fits = async (page: import("@playwright/test").Page) => {
  const w = page.viewportSize()!.width;
  await page.getByTestId("control-frame").waitFor();
  const m = await page.evaluate(() => ({
    scroll: document.documentElement.scrollWidth,
    frame: document.querySelector('[data-testid="control-frame"]')!.getBoundingClientRect().width,
    // Whatever is at the bottom left corner belongs to the frame: no ground of the page shows around it.
    corner: !!document.elementFromPoint(2, window.innerHeight - 2)?.closest('[data-testid="control-frame"]'),
    bg: getComputedStyle(document.querySelector('[data-testid="control-frame"]')!).backgroundColor,
  }));
  expect(m.frame).toBe(w);
  expect(m.scroll).toBeLessThanOrEqual(w);
  expect(m.corner).toBe(true);
  return m;
};

test.beforeEach(({ page }, info) => {
  void page;
  test.skip(info.project.name !== "desktop", "the widths are set in each test");
});

test("1440: the inspector is docked beside the map, with a splitter", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/__slots?frame=1");
  await expect(page.getByTestId("inspector-dock")).toHaveAttribute("data-band", "desktop");
  await expect(page.getByTestId("dock-splitter")).toBeVisible();
  const m = await fits(page);
  // Dark is the default: the frame's ground is dark.
  expect(m.bg).not.toBe("rgb(255, 255, 255)");
});

test("768: the inspector is a 360 px drawer over the map once something is selected, closed by Escape and by a tap on the map, and the map is not resized", async ({
  page,
}) => {
  await page.setViewportSize({ width: 768, height: 900 });
  await page.goto("/__slots?frame=1");
  await fits(page);
  await expect(page.getByTestId("inspector-dock")).toHaveAttribute("data-band", "tablet");
  await expect(page.getByTestId("dock-inspector")).toHaveCount(0);
  await expect(page.getByTestId("dock-splitter")).toHaveCount(0);
  const mapWidth = (await page.getByTestId("dock-map").boundingBox())!.width;
  await page.getByTestId("harness-select").click();
  const drawer = page.getByTestId("dock-inspector");
  await expect(drawer).toHaveAttribute("data-mode", "drawer");
  expect(Math.round((await drawer.boundingBox())!.width)).toBe(360);
  expect((await page.getByTestId("dock-map").boundingBox())!.width).toBe(mapWidth);
  await page.keyboard.press("Escape");
  await expect(drawer).toHaveCount(0);
  await page.getByTestId("harness-select").click();
  await expect(drawer).toHaveCount(1);
  await page.getByTestId("dock-map").click({ position: { x: 40, y: 200 } });
  await expect(drawer).toHaveCount(0);
  await fits(page);
});

test("390: the frame is the viewport, and the inspector is a bottom sheet with three snap heights", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/__slots?frame=1");
  await fits(page);
  await expect(page.getByTestId("inspector-dock")).toHaveAttribute("data-band", "phone");
  // The sheet is always present, at its peek, with nothing selected.
  const sheet = page.getByTestId("dock-inspector");
  await expect(sheet).toHaveAttribute("data-mode", "sheet");
  await expect(sheet).toHaveAttribute("data-snap", "peek");
  await page.getByTestId("harness-select").click();
  const height = async () => Math.round((await sheet.boundingBox())!.height);
  const peek = await height();
  await page.getByTestId("dock-sheet-handle").click();
  await expect(sheet).toHaveAttribute("data-snap", "half");
  const half = await height();
  await page.getByTestId("dock-sheet-handle").click();
  await expect(sheet).toHaveAttribute("data-snap", "full");
  const full = await height();
  expect(peek).toBeLessThan(half);
  expect(half).toBeLessThan(full);
  // Escape returns the sheet to its peek; it never closes.
  await page.keyboard.press("Escape");
  await expect(sheet).toHaveAttribute("data-snap", "peek");
  await fits(page);
});

test("320: the frame's minimum still fits", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/__slots?frame=1");
  await fits(page);
});
