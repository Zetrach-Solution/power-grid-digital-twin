import { expect, test } from "./base";

// The map page is a route loaded on demand (its libraries are two thirds of the page's code); it still draws when it is the first page. The prefetch is unit-tested in lib/prefetch.test.ts.
test("the map page opened first draws, behind the frame's skeleton", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "one viewport is enough");
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
});

// The map page's file is asked for ahead when the Map rail item is approached or focused. The browser's idle callback is switched off here, so only the rail can be what asks, and the
// map page is not an import of the page it starts on (it is loaded on demand), so nothing else asks for it either.
for (const how of ["hover", "focus"] as const)
  test(`the Map rail item loads the map page ahead on ${how}`, async ({ page }, info) => {
    test.skip(info.project.name !== "desktop", "a pointer and a rail beside the map");
    await page.addInitScript(() => {
      (window as unknown as { requestIdleCallback: () => number }).requestIdleCallback = () => 0;
    });
    const asked: string[] = [];
    page.on("request", (r) => {
      if (/\/pages\/MapPage\.tsx/.test(r.url())) asked.push(r.url());
    });
    await page.goto("/?lang=en");
    await expect(page.getByTestId("overview")).toBeVisible();
    await page.waitForTimeout(1000);
    expect(asked, "nothing asks for the map page before the rail is approached").toHaveLength(0);
    const net = page.getByTestId("rail").getByRole("link", { name: "Net flow" });
    if (how === "hover") await net.hover();
    else await net.focus();
    await expect.poll(() => asked.length).toBeGreaterThan(0);
    await expect(page.getByTestId("map-region")).toHaveCount(0);
  });
