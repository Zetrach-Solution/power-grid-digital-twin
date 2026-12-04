import { expect, test } from "./base";

// Section 5 of docs/design/spec-one-fact-one-place.md: the inspector's splitter resizes between 280 and 560 px by pointer and by keyboard, resets to its default (20% of the window, between
// 280 and 392 px: 288 at 1440), collapses and expands, remembers its state per page, and the map resizes with it and stays at least 480 px wide. Walked on the development harness page (src/shell/Harness.tsx).

test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the dock is the desktop and tablet-wide layout; a phone has a sheet");
  return page.addInitScript(() => {
    try {
      // Cleared on the first load only, so a reload shows what the page remembered.
      if (!sessionStorage.getItem("dock-test-cleared")) {
        for (const k of Object.keys(localStorage)) if (k.startsWith("pgdt.inspector")) localStorage.removeItem(k);
        sessionStorage.setItem("dock-test-cleared", "1");
      }
    } catch {
      /* not available */
    }
  });
});

const widthOf = async (page: import("@playwright/test").Page, id: string) =>
  Math.round((await page.getByTestId(id).boundingBox())!.width);

// 20% of a 1440 px window.
const DEFAULT = 288;

test("opens at 20% of the window, 288 px at 1440, and the map takes the rest", async ({ page }) => {
  await page.goto("/__slots?dock=1");
  await expect(page.getByTestId("dock-inspector")).toBeVisible();
  expect(await widthOf(page, "dock-inspector")).toBe(DEFAULT);
  const dock = await widthOf(page, "inspector-dock");
  expect((await widthOf(page, "dock-map")) + 7 + DEFAULT).toBe(dock);
  // The default follows the window: 280 at 1366, 392 from 1960 up.
  for (const [w, h, want] of [
    [1366, 768, 280],
    [1536, 864, 307],
    [1920, 1080, 384],
  ] as const) {
    await page.setViewportSize({ width: w, height: h });
    await expect.poll(() => widthOf(page, "dock-inspector")).toBe(want);
  }
  await page.setViewportSize({ width: 2200, height: 900 });
  await expect.poll(() => widthOf(page, "dock-inspector")).toBe(392);
});

test("the splitter has a 7 px hit area and a grip mark", async ({ page }) => {
  await page.goto("/__slots?dock=1");
  expect(await widthOf(page, "dock-splitter")).toBe(7);
  expect(await page.getByTestId("dock-splitter").evaluate((e) => getComputedStyle(e).cursor)).toBe("col-resize");
  await expect(page.getByTestId("dock-splitter").locator("span")).toHaveCount(2);
});

test("the arrows move the splitter 16 px, Home and End jump to 280 and 560, Enter resets to the default", async ({
  page,
}) => {
  await page.goto("/__slots?dock=1");
  const splitter = page.getByTestId("dock-splitter");
  await splitter.focus();
  await page.keyboard.press("ArrowLeft");
  expect(await widthOf(page, "dock-inspector")).toBe(DEFAULT + 16);
  await page.keyboard.press("ArrowRight");
  expect(await widthOf(page, "dock-inspector")).toBe(DEFAULT);
  // 16 px under the default is under the 280 px minimum: the arrow stops at the minimum.
  await page.keyboard.press("ArrowRight");
  expect(await widthOf(page, "dock-inspector")).toBe(280);
  await page.keyboard.press("Home");
  expect(await widthOf(page, "dock-inspector")).toBe(280);
  await page.keyboard.press("End");
  expect(await widthOf(page, "dock-inspector")).toBe(560);
  await expect(splitter).toHaveAttribute("aria-valuenow", "560");
  await page.keyboard.press("Enter");
  expect(await widthOf(page, "dock-inspector")).toBe(DEFAULT);
});

test("a drag and a double-click resize and reset it, and the map follows", async ({ page }) => {
  await page.goto("/__slots?dock=1");
  const splitter = page.getByTestId("dock-splitter");
  const box = (await splitter.boundingBox())!;
  await page.mouse.move(box.x + 2, box.y + 100);
  await page.mouse.down();
  await page.mouse.move(box.x - 100, box.y + 100, { steps: 4 });
  await page.mouse.up();
  const wide = await widthOf(page, "dock-inspector");
  expect(wide).toBeGreaterThan(380);
  expect(wide).toBeLessThanOrEqual(560);
  const dock = await widthOf(page, "inspector-dock");
  expect((await widthOf(page, "dock-map")) + 7 + wide).toBe(dock);
  await splitter.dblclick();
  expect(await widthOf(page, "dock-inspector")).toBe(DEFAULT);
});

test("collapses to a 28 px strip by its control and by ], expands again, and remembers it after a reload", async ({
  page,
}) => {
  await page.goto("/__slots?dock=1");
  await page.getByTestId("dock-collapse").click();
  expect(await widthOf(page, "dock-inspector")).toBe(28);
  await expect(page.getByTestId("dock-inspector")).toHaveAttribute("data-collapsed", "true");
  const dock = await widthOf(page, "inspector-dock");
  expect(await widthOf(page, "dock-map")).toBe(dock - 28);
  await page.reload();
  expect(await widthOf(page, "dock-inspector")).toBe(28);
  await expect(page.getByTestId("dock-strip-label")).toBeVisible();
  await page.keyboard.press("]");
  expect(await widthOf(page, "dock-inspector")).toBe(DEFAULT);
  await page.getByTestId("dock-splitter").focus();
  await page.keyboard.press("End");
  await page.reload();
  expect(await widthOf(page, "dock-inspector")).toBe(560);
});

test("at the narrowest desktop window the widest inspector still leaves the map 480 px; below 1100 it is a drawer and has no splitter", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1100, height: 800 });
  await page.goto("/__slots?dock=1");
  await page.getByTestId("dock-splitter").focus();
  await page.keyboard.press("End");
  expect(await widthOf(page, "dock-inspector")).toBe(560);
  expect(await widthOf(page, "dock-map")).toBeGreaterThanOrEqual(480);
  await page.setViewportSize({ width: 1000, height: 800 });
  await expect(page.getByTestId("dock-splitter")).toHaveCount(0);
});

test("] does not collapse the inspector while a field is being typed in", async ({ page }) => {
  await page.goto("/__slots?dock=1");
  await page.evaluate(() => {
    const input = document.createElement("input");
    input.id = "probe";
    document.body.appendChild(input);
  });
  await page.locator("#probe").focus();
  await page.keyboard.type("]");
  expect(await widthOf(page, "dock-inspector")).toBe(DEFAULT);
});

test("the net-flow page and the headroom page keep their own width, and a width set survives a reload", async ({
  page,
}) => {
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("dock-inspector")).toBeVisible();
  await page.getByTestId("dock-splitter").focus();
  await page.keyboard.press("End");
  expect(await widthOf(page, "dock-inspector")).toBe(560);
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("dock-inspector")).toBeVisible();
  expect(await widthOf(page, "dock-inspector")).toBe(DEFAULT);
  await page.goto("/map?lang=en");
  expect(await widthOf(page, "dock-inspector")).toBe(560);
});
