import { expect, test } from "./base";

// A short window (a small laptop, or 150% browser zoom on one: 1045 by 485 CSS px): the map keeps 240 px, the time panel is its one row, the national view is framed on the canvas's real size.
test("a short window keeps a 240 px map and a national view", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
  await page.setViewportSize({ width: 1045, height: 485 });
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await page.waitForTimeout(2500);
  expect((await page.getByTestId("map-canvas-area").boundingBox())!.height).toBeGreaterThanOrEqual(240);
  await expect(page.getByTestId("frame-time")).toHaveAttribute("data-one-row", "true");
  await expect(page.getByTestId("phone-time-row")).toBeVisible();
  // The national view is framed again on the canvas's real size: a fit to the stations' extent (not the opening default, 7.2) that is not wider than the fit on a tall window.
  const read = async () => {
    const e = page.locator("[data-zoom]").first();
    return { zoom: Number(await e.getAttribute("data-zoom")), base: await e.getAttribute("data-zoom-base") };
  };
  const short = await read();
  expect(Math.abs(short.zoom - 7.2)).toBeGreaterThan(0.05);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.waitForTimeout(1500);
  expect(short.zoom).toBeLessThanOrEqual((await read()).zoom + 0.01);
});
