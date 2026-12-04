// The shared fixture (base.ts), as in every other spec: its page load waits for the map region and loads a page again when the host failed a request.
import { expect, test } from "./base";
import { open } from "./helpers";

// A preview whose copy was loaded before the newest rows must still draw the inspector's three tabs: a missing label row shows the row's key, never nothing. Only the headroom page has
// tabs (#349, slice 3).
test("the three inspector tabs are drawn when their label rows are not served", async ({ page }) => {
  test.skip(test.info().project.name !== "desktop", "the frame is the same at every width; one project is enough");
  await open(page, "/map?layer=headroom&lang=en&copyWithout=Inspector,%20tab");
  for (const id of ["headroom", "data", "method"]) await expect(page.getByTestId(`inspector-tab-${id}`)).toBeVisible();
  await page.getByTestId("inspector-tab-data").click();
  await expect(page.getByTestId("inspector-body")).toHaveAttribute("data-tab", "data");
});
