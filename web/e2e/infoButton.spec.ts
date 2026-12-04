import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";
import { open } from "./helpers";

// The top bar's info button (docs/design/spec-shell-control.md section 3): it opens the about text in a popover (a bottom sheet on a phone), says where the documentation is, and closes on
// Escape or a click outside. It appears only once its name row is served.
const NAME = SERVED_COPY["workbench"]?.en["Top bar, info, name"];

test("the info button opens the about text, links to the docs, and closes on Escape and on an outside click", async ({
  page,
}) => {
  test.skip(!NAME, "waits for the PM's 'Top bar, info, name' row");
  await open(page, "/map?lang=en");
  const button = page.getByTestId("info-button");
  await expect(button).toHaveAccessibleName(NAME!);
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await button.click();
  const pop = page.getByTestId("info-popover");
  await expect(pop).toBeVisible();
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await expect(pop.getByRole("link").last()).toHaveAttribute("href", /\/docs/);
  await page.keyboard.press("Escape");
  await expect(pop).toBeHidden();
  await button.click();
  await expect(pop).toBeVisible();
  await page.getByTestId("map").click({ position: { x: 5, y: 5 }, force: true });
  await expect(pop).toBeHidden();
});

test("the info popover stays inside the window", async ({ page }) => {
  test.skip(!NAME, "waits for the PM's 'Top bar, info, name' row");
  await open(page, "/map?lang=en");
  await page.getByTestId("info-button").click();
  const box = (await page.getByTestId("info-popover").boundingBox())!;
  const vp = page.viewportSize()!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(vp.width + 1);
  expect(box.y + box.height).toBeLessThanOrEqual(vp.height + 1);
});
