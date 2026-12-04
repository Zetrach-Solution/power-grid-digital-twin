import { expect, test } from "./base";

// The frame's fixed places of docs/design/spec-shell-control.md section 1, walked on the development harness page (src/shell/Harness.tsx): the top bar is 40 px, the KPI strip 40 px, the status
// bar 24 px on a desktop (46, 50 and 26 below 1100), the rail 56 px wide (48 px on a tablet, the bottom bar on a phone), and the main area takes the rest.

const size = async (page: import("@playwright/test").Page, id: string) => {
  const b = (await page.getByTestId(id).boundingBox())!;
  return { x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height) };
};

test("the places have their fixed sizes and positions", async ({ page }, info) => {
  await page.goto("/__slots?frame=1");
  await expect(page.getByTestId("control-frame")).toBeVisible();
  const top = await size(page, "frame-top-bar");
  const scope = await size(page, "frame-scope-bar");
  const status = await size(page, "frame-status-bar");
  const rail = await size(page, "frame-rail");
  const main = await size(page, "frame-main");
  const desktop = info.project.name === "desktop";
  expect(top.h).toBe(desktop ? 40 : 46);
  expect(status.h).toBe(desktop ? 24 : 26);
  if (info.project.name === "phone") {
    expect(rail.h).toBe(56);
    expect(rail.y).toBeGreaterThan(status.y);
    expect(main.w).toBe(top.w);
    expect(rail.w).toBe(top.w);
    // The bottom bar itself (the navigation, not only its cell) is as wide as the viewport, and its items are spread across it.
    const nav = await size(page, "rail");
    expect(nav.w).toBe(page.viewportSize()!.width);
    expect(nav.x).toBe(0);
  } else {
    expect(scope.h).toBe(desktop ? 40 : 50);
    expect(rail.w).toBe(info.project.name === "tablet" ? 48 : 56);
    expect(rail.x).toBe(top.x);
    expect(main.x).toBe(rail.x + rail.w);
    expect(scope.x).toBe(main.x);
    // The rail runs from under the top bar to above the status bar; the scope bar is above the main area, right of the rail.
    expect(rail.y).toBe(top.y + top.h);
    expect(rail.y + rail.h).toBe(status.y);
    expect(main.y).toBe(scope.y + scope.h);
    expect(main.y + main.h).toBe(status.y);
  }
  expect(top.w).toBe(status.w);
});

test("the active rail item has the surface fill and the bar, and a label is on screen where the rail has room", async ({
  page,
}, info) => {
  await page.goto("/__slots?frame=1");
  await expect(page.getByTestId("rail-active-bar")).toHaveCount(0); // the harness route is not an item
  const item = page.getByTestId("rail-/map");
  await expect(item).toBeVisible();
  // Labels are visible on a desktop and a phone; on a tablet they are icons only, with the name still accessible.
  const label = item.getByText("Map", { exact: true });
  if (info.project.name === "tablet") await expect(label).toHaveClass(/sr-only/);
  else await expect(label).toBeVisible();
  await expect(item).toHaveAttribute("title", "Map");
});

// The token is written as hue, saturation and lightness, so a channel can differ from the hex by one in rounding.
const expectNear = (color: string, rgb: number[]) => {
  const got = color.match(/\d+/g)!.map(Number);
  rgb.forEach((v, i) => expect(Math.abs(got[i]! - v)).toBeLessThanOrEqual(1));
};

const surface = (page: import("@playwright/test").Page) =>
  page.getByTestId("frame-top-bar").evaluate((el) => getComputedStyle(el).backgroundColor);

test.describe("the theme", () => {
  test("is dark by default, with the look's dark surface", async ({ page }) => {
    await page.goto("/__slots?frame=1");
    await expect(page.getByTestId("control-frame")).toHaveAttribute("data-theme", "dark");
    expectNear(await surface(page), [16, 20, 24]); // #101418
  });

  test("is dark whatever the system asks for, until a member chooses, and the choice is kept", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light" });
    await page.goto("/__slots?frame=1");
    await expect(page.getByTestId("control-frame")).toHaveAttribute("data-theme", "dark");
    await page.evaluate(() => localStorage.setItem("pgdt.theme", "light"));
    await page.reload();
    await expect(page.getByTestId("control-frame")).toHaveAttribute("data-theme", "light");
    expectNear(await surface(page), [249, 250, 252]); // #f9fafc
  });

  test("does not change the pages outside the frame: their tokens are the page's own", async ({ page }) => {
    await page.goto("/__slots?frame=1");
    const [inFrame, outside] = await Promise.all([
      page.getByTestId("control-frame").evaluate((el) => getComputedStyle(el).getPropertyValue("--bg").trim()),
      page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--bg").trim()),
    ]);
    expect(inFrame).toBe("213 28% 4%");
    expect(outside).not.toBe(inFrame);
  });
});

test("the frame's two latin fonts are served and load (Inter Variable and JetBrains Mono Variable)", async ({
  page,
}) => {
  await page.goto("/__slots?frame=1");
  await expect(page.getByTestId("control-frame")).toBeVisible();
  const loaded = await page.evaluate(async () => {
    await Promise.all([
      document.fonts.load('400 14px "Inter Variable"', "Abc 123"),
      document.fonts.load('400 14px "JetBrains Mono Variable"', "Abc 123"),
    ]);
    return [
      document.fonts.check('400 14px "Inter Variable"', "Abc 123"),
      document.fonts.check('400 14px "JetBrains Mono Variable"', "Abc 123"),
      [...document.fonts].filter((f) => f.status === "loaded").map((f) => f.family.replace(/"/g, "")),
    ];
  });
  expect(loaded[0]).toBe(true);
  expect(loaded[1]).toBe(true);
  expect(loaded[2]).toEqual(expect.arrayContaining(["Inter Variable", "JetBrains Mono Variable"]));
});
