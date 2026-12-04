import { expect, test } from "./base";
import { open, show } from "./helpers";
import { SERVED_COPY } from "../src/data/strings.served";

// The time panel opened inside the phone's sheet (Designer, Zetrach-Solution/power-grid-dt-history#1538 follow-up), with a window set: the sheet's time row above it carries play, the cursor's date and hour,
// and the way back to the whole year, so the panel leaves out its own play button, cursor date and text reset, and keeps the rest (the slider, the month bar and the window's
// label). A wide screen's panel keeps all of them.

const row = (lang: "en" | "ja", key: string) => SERVED_COPY["workbench-controls"]![lang]![key]!;

for (const lang of ["en", "ja"] as const) {
  test(`at 390 x 844 in ${lang} the time panel in the sheet leaves out the play button, the cursor date and the text reset that the row above carries`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set by the test; one project runs it");
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, `/map?lang=${lang}&window=1000,1200`);
    await show(page, "time");
    const panel = page.getByTestId("time-region");
    await expect(panel).toBeVisible();
    // The row carries them, once.
    await expect(page.getByTestId("phone-play")).toBeVisible();
    await expect(page.getByTestId("phone-hour")).toBeVisible();
    await expect(page.getByTestId("phone-hour")).toHaveAttribute("aria-expanded", "true");
    expect((await page.getByTestId("phone-hour").innerText()).trim().length).toBeGreaterThan(0);
    await expect(page.getByTestId("phone-window-reset")).toBeVisible();
    // The panel does not repeat them.
    for (const name of [row(lang, "Playback button"), row(lang, "Pause button")])
      await expect(panel.getByRole("button", { name, exact: true })).toHaveCount(0);
    await expect(panel.getByTestId("cursor-text")).toHaveCount(0);
    await expect(panel.getByTestId("window-reset")).toHaveCount(0);
    // And keeps the rest: the window is still named under the month bar.
    await expect(panel.getByTestId("window-label")).toBeVisible();
    await expect(panel.getByTestId("cursor-slider")).toBeAttached();
    // The month bar is the row's, once; the panel under it does not draw a second.
    await expect(page.getByTestId("phone-time-row").getByTestId("window-track-bed")).toBeVisible();
    await expect(panel.getByTestId("window-track-bed")).toHaveCount(0);
    // One play control on the screen in all.
    await expect(page.getByRole("button", { name: row(lang, "Playback button"), exact: true })).toHaveCount(1);
  });

  test(`at 1440 x 900 in ${lang} the time panel keeps its own play button, cursor date and text reset`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set by the test; one project runs it");
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, `/map?lang=${lang}&window=1000,1200`);
    const panel = page.getByTestId("time-region");
    await expect(panel).toBeVisible();
    await expect(panel.getByRole("button", { name: row(lang, "Playback button"), exact: true })).toBeVisible();
    await expect(panel.getByTestId("cursor-text")).toBeVisible();
    await expect(panel.getByTestId("window-reset")).toBeVisible();
    await expect(page.getByTestId("phone-time-row")).toHaveCount(0);
  });
}
