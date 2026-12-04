import { expect, test } from "./base";
import { allAreas, open, pickArea } from "./helpers";

// The inspector opens on its body: no key-figure block (docs/design/spec-one-fact-one-place.md, section 3). The header is the scope label and the name at every scope, so the body starts at
// the same top; the sentences that qualify a scope are in the body, and why a station is not counted is the KPI strip's.
test("the header is the same height at Japan, an area and a station, a flagged one included, and the body starts at the same top", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the width is set here");
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/map?layer=net&lang=en");
  await expect(page.getByTestId("key-figures")).toHaveCount(0);
  const read = async () => ({
    head: Math.round((await page.getByTestId("inspector-header").boundingBox())!.height),
    top: Math.round((await page.getByTestId("inspector-body").boundingBox())!.y),
  });
  const seen = [] as { head: number; top: number }[];
  await page
    .getByTestId("inspector-close")
    .click()
    .catch(() => undefined);
  seen.push(await read());
  await pickArea(page, "AREA_A");
  seen.push(await read());
  await allAreas(page);
  await page.getByTestId("map-search-input").fill("AREA_A/S08");
  await page.getByTestId("map-search-result").first().click();
  // The reason is in the strip, beside the station's values, and not repeated in the inspector.
  await expect(page.getByTestId("strip-not-counted")).toBeVisible();
  await expect(page.getByTestId("flagged")).toHaveCount(0);
  await expect(page.getByTestId("dock-inspector")).not.toContainText("Not among the counted substations");
  seen.push(await read());
  for (const s of seen) expect(s, JSON.stringify(seen)).toEqual(seen[0]);
});

test("the net-flow page has no tabs (#1805, slice 3); the headroom page has Headroom, Data and Method", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the width is set here");
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/map?layer=net&lang=en");
  await expect(page.getByTestId("inspector-frame")).toBeVisible();
  await expect(page.getByTestId("inspector-tabs")).toHaveCount(0);
  await open(page, "/map?layer=headroom&lang=en");
  const ids = await page
    .getByTestId("inspector-tabs")
    .locator("button")
    .evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")!.replace("inspector-tab-", "")));
  expect(ids).toEqual(["headroom", "data", "method"]);
});
