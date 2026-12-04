import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";
import { open } from "./helpers";

// The screen's conditions popover fits the window (the Designer, on Zetrach-Solution/power-grid-dt-history#1551's walk). At a short window two conditions ran it below the window's bottom, so "Add condition" and a third
// condition could not be reached and the page does not scroll. Its height is capped at its room (the window, or the map's region where that clips it) less its top and 16 px; the
// conditions scroll inside it; the heading with "Remove the screen", the mode and "Add condition" stay in view. Here, at 1440 x 727 and 1024 x 727 in EN and JA, three conditions are
// added through the popover and every control in it is brought into view and found where a click lands.
const MARGIN = 16;
const row = (lang: "en" | "ja", key: string) => SERVED_COPY["workbench"]![lang]![key]!;

for (const vp of [
  { width: 1440, height: 727 },
  { width: 1024, height: 727 },
])
  for (const lang of ["en", "ja"] as const)
    test(`at ${vp.width} x ${vp.height} in ${lang} every control of the screen's popover is reachable with three conditions`, async ({
      page,
    }, info) => {
      test.skip(info.project.name !== "desktop", "the window is set by the test; one project runs it");
      await page.setViewportSize(vp);
      await open(page, `/map?lang=${lang}`);
      await page.getByTestId("screen-button").click();
      const panel = page.getByTestId("screen-panel");
      await expect(panel).toBeVisible();
      const add = panel.getByTestId("screen-add");
      await expect(add).toHaveText(row(lang, "Screen, add"));
      // "Add condition" is in the window with one condition and with two, so the third is reached through it.
      for (const n of [1, 2]) {
        await expect(panel.getByTestId(/^screen-condition-\d$/)).toHaveCount(n);
        await expect(add).toBeInViewport({ ratio: 1 });
        await add.click();
      }
      await expect(panel.getByTestId(/^screen-condition-\d$/)).toHaveCount(3);
      // The limit is three, so "Add condition" leaves the popover.
      await expect(add).toHaveCount(0);

      // The popover's bottom is in the window, 16 px clear of its edge, and nothing of it is cut off: at 1024 px the map's region, which clips at its own bottom, is its room. The page
      // has not scrolled.
      const box = (await panel.boundingBox())!;
      expect(box.y + box.height).toBeLessThanOrEqual(vp.height - MARGIN + 1);
      await expect(panel).toBeInViewport({ ratio: 1 });
      expect(await page.evaluate(() => document.scrollingElement!.scrollTop)).toBe(0);
      // Three conditions are taller than the popover's room here: they scroll inside it.
      const list = panel.getByTestId("screen-conditions");
      expect(await list.evaluate((e) => e.scrollHeight > e.clientHeight)).toBe(true);

      // The heading and "Remove the screen" stay in view while the list scrolls to its end.
      await list.evaluate((e) => (e.scrollTop = e.scrollHeight));
      await expect(panel.getByRole("heading", { name: row(lang, "Screen, title") })).toBeInViewport({ ratio: 1 });
      const close = panel.getByTestId("screen-panel-close");
      await expect(close).toHaveAccessibleName(row(lang, "Screen, close"));
      await expect(close).toBeInViewport({ ratio: 1 });

      // Every control is reachable: brought into view inside the popover, wholly in the window, and the element a click at its centre lands on.
      const controls = panel.locator("button, select, input");
      const count = await controls.count();
      expect(count).toBeGreaterThan(9);
      for (let i = 0; i < count; i++) {
        const c = controls.nth(i);
        await c.scrollIntoViewIfNeeded();
        await expect(c).toBeInViewport({ ratio: 1 });
        const hit = await c.evaluate((e) => {
          const r = e.getBoundingClientRect();
          const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          return !!at && (at === e || e.contains(at) || (e instanceof HTMLInputElement && at === e.labels?.[0]));
        });
        expect(hit, `control ${i} is where a click lands`).toBe(true);
      }
      // The last condition's own controls are usable once scrolled to: its value takes a number.
      const lastValue = panel.getByTestId("screen-condition-2").locator("input").first();
      await lastValue.fill("5");
      await expect(lastValue).toHaveValue("5");
      expect(await page.evaluate(() => document.scrollingElement!.scrollTop)).toBe(0);
    });
