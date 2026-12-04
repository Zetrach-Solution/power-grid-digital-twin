import { expect, test } from "./base";
import { open, pickArea } from "./helpers";

// The net-flow Profile (docs/design/spec-one-fact-one-place.md, section 3 and acceptance 7b): the head states the counted set once, with an info button; each share bar has its base at the bar.
test("the Profile head at Japan states the counted set once, and its info button opens the basis", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the width is set here");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const head = page.getByTestId("profile-head");
  await expect(head).toHaveCount(1);
  await expect(head).toContainText(/\d[\d,]* of \d[\d,]* substations counted/);
  const button = page.getByTestId("profile-head-info-button");
  await button.focus();
  await page.keyboard.press("Enter");
  const panel = page.getByTestId("profile-head-info-popover");
  await expect(panel).toBeVisible();
  const box = (await panel.boundingBox())!;
  expect(box.x, "the popover starts inside the window").toBeGreaterThanOrEqual(0);
  expect(box.x + box.width, "the popover ends inside the window").toBeLessThanOrEqual(1440);
  // The full wording and the basis sentence are in the popover, and the head's short line is the only one on the page.
  expect((await panel.innerText()).length).toBeGreaterThan(40);
  await page.keyboard.press("Escape");
  await expect(button).toBeFocused();
  await expect(panel).toHaveCount(0);
});

test("the Profile head is drawn at an area and not at a station", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the width is set here");
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/map?lang=en");
  await expect(page.getByTestId("profile-head")).toHaveCount(0);
  await pickArea(page, "AREA_A");
  await page.getByTestId("inspector-close").click();
  await expect(page.getByTestId("profile-head")).toHaveCount(1);
});

for (const lang of ["en", "ja"] as const)
  test(`each share bar has its station count at the bar, as a tooltip and as its accessible name: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the width is set here");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/map?lang=${lang}`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    const bars = page.getByTestId("ranking-bar");
    const n = await bars.count();
    expect(n).toBeGreaterThan(0);
    for (let i = 0; i < n; i++) {
      const label = await bars.nth(i).getAttribute("aria-label");
      expect(label, `bar ${i}`).toMatch(/\d/);
      await expect(bars.nth(i)).toHaveAttribute("title", label!);
      // The name carries the count behind the share: "{n} of {m}" in English, "{m}か所のうち{n}か所" in Japanese, and the share itself. cjk-ok: ja-ui
      expect(label, `bar ${i}`).toMatch(
        lang === "en" ? /\d+ of \d+ counted substations? \(\d+%\)/ : /\d+か所のうち\d+か所\(\d+%\)/, // cjk-ok: ja-ui
      );
      expect(label, `bar ${i}`).not.toContain("{");
    }
  });

// At the 280 px default the nearby rows of a headroom station give their name a line of its own rather than an ellipsis: nothing in the body is cut.
test("at 280 px the nearby substations' names are whole", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the width is set here");
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/map?layer=headroom&lang=en&st=AREA_A%2FS01");
  await expect(page.getByTestId("dock-inspector")).toBeVisible();
  expect((await page.getByTestId("dock-inspector").boundingBox())!.width).toBe(280);
  const rows = page.getByTestId("nearby-row");
  await expect(rows.first()).toBeVisible();
  for (const row of await rows.all()) {
    const cut = await row.locator("button").evaluate((e) => e.scrollWidth > e.clientWidth + 1);
    expect(cut, await row.innerText()).toBe(false);
  }
});

// The net station's two figures (spec-one-fact-one-place.md section 3), now rows of its properties (Zetrach-Solution/power-grid-dt-history#1805, slice 3): the lowest net flow of the year with its hour, in the long form that
// names the year, and the operating capacity. The hour row never reads without the year, so a station seen under another date cannot show a label that ends up wrong. The hour stands
// beside the value where the column has room, and under it at the 280 px panel.
for (const [width, height] of [
  [1440, 900],
  [1366, 768],
] as const)
  for (const lang of ["en", "ja"] as const)
    test(`the net station's properties show its lowest net flow with the hour, year included, and its capacity: ${width} ${lang}`, async ({
      page,
    }, info) => {
      test.skip(info.project.name !== "desktop", "the width is set here");
      await page.setViewportSize({ width, height });
      await page.goto(`/map?lang=${lang}&st=AREA_A%2FS01`);
      const lowest = page.getByTestId("property-lowest").getByTestId("property-value");
      await expect(lowest).toBeVisible();
      await expect(lowest).toContainText("MW");
      const hour = lowest.getByTestId("property-lowest-hour");
      expect(await hour.innerText()).toMatch(/2024|2025/);
      await expect(page.getByTestId("property-capacity").getByTestId("property-value")).toContainText("MW");
      // Inside the inspector's box, and not cut.
      const h = (await hour.boundingBox())!;
      const dock = (await page.getByTestId("dock-inspector").boundingBox())!;
      expect(h.x + h.width).toBeLessThanOrEqual(dock.x + dock.width + 1);
      expect(await hour.evaluate((e) => e.scrollWidth <= e.clientWidth + 1)).toBe(true);
      // It is not the headroom card's lowest hour.
      await expect(page.getByTestId("lowest")).toHaveCount(0);
    });
