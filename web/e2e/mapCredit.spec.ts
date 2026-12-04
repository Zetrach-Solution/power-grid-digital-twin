import { expect, test } from "./base";
import { RASTER } from "./ports";

// The map's credit is the served row in the page's language and follows a switch of language on the same page, in both directions, on both maps. The end-to-end build draws no
// basemap (so no credit); this runs on a second build whose basemap URL points back at the test, which answers its tiles with an empty image.

test.use({ baseURL: RASTER });

const PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==",
  "base64",
);
const EN = "GSI";
const JA = "国土地理院"; // cjk-ok: ja-ui

// The credit is one short mark at the map's bottom right with an info button (docs/design/spec-one-fact-one-place.md, section 1, acceptance 4).
for (const path of ["/map", "/map?layer=headroom"])
  test(`the short credit follows a language switch both ways on ${path}`, async ({ page }, info) => {
    test.skip(info.project.name !== "desktop", "one width is enough: the credit is the map's own control");
    await page.route("**/tiles/**", (r) => r.fulfill({ status: 200, contentType: "image/png", body: PNG }));
    await page.goto(`${path}${path.includes("?") ? "&" : "?"}lang=ja`);
    await expect(page.locator(".maplibregl-ctrl-attrib")).toHaveCount(1);
    const short = page.getByTestId("map-credit-short");
    await expect(short).toContainText(JA);
    for (const [want, gone] of [
      [EN, JA],
      [JA, EN],
      [EN, JA],
    ]) {
      await page.getByTestId("lang-switch").click();
      await expect(short).toContainText(want!);
      await expect(short).not.toContainText(gone!);
      await expect(page.locator(".maplibregl-ctrl-attrib")).toHaveCount(1);
    }
    // The mark is short: the long credit line is not on the page.
    await expect(short).not.toContainText("MLIT");
  });

for (const lang of ["en", "ja"])
  test(`the credit's info button opens the other credits and the terms, and works by keyboard: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "one width is enough");
    await page.route("**/tiles/**", (r) => r.fulfill({ status: 200, contentType: "image/png", body: PNG }));
    await page.goto(`/map?lang=${lang}`);
    const button = page.getByTestId("map-credit-info-button");
    await button.focus();
    await page.keyboard.press("Enter");
    const panel = page.getByTestId("map-credit-info-popover");
    await expect(panel).toBeVisible();
    // The fallback's own row already carries the borders words: they appear once, not twice.
    expect((await panel.innerText()).match(/N03/g)).toHaveLength(1);
    await expect(panel.getByRole("link").last()).toHaveAttribute("href", /\/docs\/sources/);
    await page.keyboard.press("Escape");
    await expect(panel).toHaveCount(0);
    await expect(button).toBeFocused();
  });

for (const lang of ["ja", "en"])
  test(`on a phone nothing covers the opened credit: ${lang}`, async ({ page }, info) => {
    test.skip(info.project.name !== "phone", "the narrow map's behaviour");
    await page.route("**/tiles/**", (r) => r.fulfill({ status: 200, contentType: "image/png", body: PNG }));
    await page.goto(`/map?lang=${lang}`);
    await page.getByTestId("map-credit-info-button").click();
    const panel = page.getByTestId("map-credit-info-popover");
    await expect(panel).toBeVisible();
    // Every point along the opened credit's panel answers to the credit itself: no chip, legend or card lies over its first words.
    const covered = await page.evaluate(() => {
      const box = document.querySelector('[data-testid="map-credit-info-popover"]')!;
      const r = box.getBoundingClientRect();
      const bad: string[] = [];
      for (const fx of [0.1, 0.5, 0.9])
        for (const fy of [0.15, 0.5, 0.85]) {
          const e = document.elementFromPoint(r.x + r.width * fx, r.y + r.height * fy);
          if (!e || !box.contains(e)) bad.push(`${fx},${fy}:${e?.getAttribute("data-testid") ?? e?.tagName}`);
        }
      return bad;
    });
    expect(covered).toEqual([]);
  });

test("on a phone the short credit is on the map and its info button opens on a tap", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "the narrow map's behaviour");
  await page.route("**/tiles/**", (r) => r.fulfill({ status: 200, contentType: "image/png", body: PNG }));
  await page.goto("/map?lang=ja");
  await expect(page.getByTestId("map-credit-short")).toBeVisible();
  await expect(page.getByTestId("map-credit-info-popover")).toHaveCount(0);
  await page.getByTestId("map-credit-info-button").click();
  await expect(page.getByTestId("map-credit-info-popover")).toBeVisible();
});

// The short credit lies clear of the legend's pill at the widths where both sit at the map's bottom.
for (const lang of ["ja", "en"])
  for (const width of [1440, 1000])
    test(`the short credit lies clear of the legend's pill at ${width}: ${lang}`, async ({ page }, info) => {
      test.skip(info.project.name !== "desktop", "the wide map's behaviour");
      await page.route("**/tiles/**", (r) => r.fulfill({ status: 200, contentType: "image/png", body: PNG }));
      await page.setViewportSize({ width, height: 900 });
      await page.goto(`/map?lang=${lang}`);
      await expect(page.locator(".maplibregl-ctrl-attrib")).toBeVisible();
      const credit = (await page.locator(".maplibregl-ctrl-attrib").boundingBox())!;
      const pill = (await page.getByTestId("legend-toggle").boundingBox())!;
      const apart =
        credit.x + credit.width <= pill.x + 1 ||
        pill.x + pill.width <= credit.x + 1 ||
        credit.y + credit.height <= pill.y + 1 ||
        pill.y + pill.height <= credit.y + 1;
      expect(apart, JSON.stringify({ credit, pill })).toBe(true);
    });
