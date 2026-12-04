import { expect, test } from "./base";
import { RASTER } from "./ports";

// The credit is drawn where a basemap is on: the build with the tile source, as in mapCredit.spec.ts.
test.use({ baseURL: RASTER });

// The basemap credit is drawn in the frame's own colours, `surface` at 85% with `mute` ink, in both themes.

for (const theme of ["dark", "light"] as const)
  test(`the credit is surface at 85% with mute ink, ${theme}`, async ({ page }) => {
    await page.goto(`/map?lang=en&theme=${theme}`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    const credit = page.locator(".maplibregl-ctrl-attrib").first();
    await expect(credit).toBeVisible();
    const seen = await page.evaluate(() => {
      const el = document.querySelector(".maplibregl-ctrl-attrib") as HTMLElement;
      const probe = document.createElement("i");
      const root = document.querySelector('[data-look="control"]') as HTMLElement;
      const tone = (name: string, alpha = "1") => {
        probe.style.color = `hsl(var(${name}) / ${alpha})`;
        root.appendChild(probe);
        const c = getComputedStyle(probe).color;
        probe.remove();
        return c;
      };
      const cs = getComputedStyle(el);
      return { bg: cs.backgroundColor, ink: cs.color, surface: tone("--surface", "0.85"), mute: tone("--mute") };
    });
    expect(seen.bg).toBe(seen.surface);
    expect(seen.ink).toBe(seen.mute);
  });

test("a pick from the search flies the map to the station, at street-group zoom", async ({ page }) => {
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const zoom = () => page.getByTestId("map").evaluate((e) => Number((e as HTMLElement).dataset.zoom));
  await page.getByTestId("map-search-input").fill("AREA_C/S10");
  await page.getByTestId("map-search-result").first().click();
  await expect.poll(zoom).toBeGreaterThanOrEqual(11);
});

test("a search result names the area and the municipality, never the register key", async ({ page }) => {
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await page.getByTestId("map-search-input").fill("a");
  const first = page.getByTestId("map-search-result").first();
  await expect(first).toBeVisible();
  const key = (await first.getAttribute("data-key"))!;
  await expect(first).not.toContainText(key);
  await expect(first).toContainText("Area");
});
