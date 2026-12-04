import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test } from "./base";
import { openingStation } from "./helpers";

// The Validator's ruling on the size mark (condition 5): on the load side the side is named and the basis marker "Built on a published flow" stands with it; the reverse-flow side carries none.
test("the size mark names the basis marker on the load side only", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`/map?layer=headroom&lang=en&st=${await openingStation()}`);
  await expect(page.getByTestId("map-region")).toBeVisible();
  const basis = SERVED_COPY["headroom"]!.en["Basis marker, published flow"]!;
  await page.getByTestId("size-mark-button").click();
  await page.getByTestId("size-mark-input").fill("1");
  await page.getByTestId("size-mark-button").click();
  const strip = page.getByTestId("size-mark-strip");
  await expect(strip).toBeVisible();
  await expect(page.getByTestId("size-mark-basis")).toHaveCount(0);
  await page.getByTestId("strip-cell-load").click();
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-direction", "load");
  await expect(page.getByTestId("size-mark-basis")).toHaveText(basis);
  await expect(strip).toContainText(SERVED_COPY["headroom"]!.en["Size mark, side, demand side"]!);
});
