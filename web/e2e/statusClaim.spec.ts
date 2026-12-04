import { expect, test } from "./base";
import { open } from "./helpers";

// The claim that hourly values are not validated is drawn exactly once on a map page, wherever the frame puts it: in the status bar from 1100 up, and in the drawer or the sheet below it
// (docs/design/spec-one-fact-one-place.md, section 3). It has an info button that works by keyboard: it opens its explanation, Esc closes it and focus returns to the button.
for (const lang of ["en", "ja"] as const)
  for (const width of [1100, 1366, 1536]) {
    test(`the claim is in the status bar once at ${width} in ${lang}`, async ({ page }, info) => {
      test.skip(info.project.name !== "desktop", "the size is set here");
      await page.setViewportSize({ width, height: 800 });
      await open(page, `/map?lang=${lang}`);
      await expect(page.getByTestId("status-claim")).toHaveCount(1);
      await expect(page.getByTestId("status-claim")).toBeVisible();
      await expect(page.getByTestId("sheet-claim")).toHaveCount(0);
      expect((await page.getByTestId("frame-status-bar").boundingBox())!.height).toBeLessThanOrEqual(24.5);
      // The Method link ends the bar.
      await expect(page.getByTestId("status-bar").getByRole("link")).toBeVisible();
    });
  }

for (const lang of ["en", "ja"] as const)
  test(`the claim's info button works by keyboard and closes on Escape, returning focus: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set here");
    await page.setViewportSize({ width: 1366, height: 800 });
    await open(page, `/map?lang=${lang}`);
    const button = page.getByTestId("status-claim-info-button");
    await button.focus();
    await page.keyboard.press("Enter");
    await expect(button).toHaveAttribute("aria-expanded", "true");
    const panel = page.getByTestId("status-claim-info-popover");
    await expect(panel).toBeVisible();
    // The popover explains the claim and repeats neither the claim nor a count.
    expect((await panel.innerText()).length).toBeGreaterThan(20);
    await page.keyboard.press("Escape");
    await expect(panel).toHaveCount(0);
    await expect(button).toBeFocused();
    // A tap opens it as well.
    await button.click();
    await expect(panel).toBeVisible();
  });

test("below 1100 the status bar is not drawn and the drawer carries the claim once", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
  await page.setViewportSize({ width: 900, height: 800 });
  await open(page, "/map?lang=en");
  await expect(page.getByTestId("frame-status-bar")).toHaveCount(0);
  await expect(page.getByTestId("status-claim")).toHaveCount(1);
  await expect(page.getByTestId("sheet-claim")).toBeVisible();
});
