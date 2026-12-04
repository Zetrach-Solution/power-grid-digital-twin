import { expect, test } from "./base";
import { open } from "./helpers";

// Guards for the facts that have one home (docs/design/spec-one-fact-one-place.md, section 1), counted by the elements a reader can see.
const visible = (page: import("@playwright/test").Page, source: string) =>
  page.evaluate((s) => {
    const re = new RegExp(s);
    let n = 0;
    for (const el of document.querySelectorAll("body *")) {
      const own = [...el.childNodes].some((x) => x.nodeType === 3 && re.test(x.textContent ?? ""));
      const b = (el as HTMLElement).getBoundingClientRect();
      if (own && b.width > 0 && b.height > 0 && getComputedStyle(el).visibility !== "hidden") n++;
    }
    return n;
  }, source);

for (const width of [1100, 1366, 1536, 1920])
  test(`the not-validated line is on the net-flow page once at ${width}, with a station selected or not`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set here");
    await page.setViewportSize({ width, height: 900 });
    for (const url of ["/map?lang=en", "/map?lang=en&st=AREA_A%2FS01"]) {
      await open(page, url);
      expect(await visible(page, "not validated"), url).toBe(1);
    }
  });

test("the screening caveat is on the net-flow page nowhere", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/map?lang=en");
  // Its home is the headroom page; the net-flow page draws it nowhere.
  expect(await visible(page, "screening value")).toBe(0);
  await expect(page.getByTestId("frame-status-bar")).not.toContainText("screening value");
});

test("the counted set and its denominator are stated at the national scope", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  // The strip names no count; the inspector's Profile states the counted set. The Profile head with its info button takes this over in the inspector slice.
  await expect(page.getByTestId("scope-bar")).not.toContainText(/\d/);
  await expect(page.getByTestId("dock-inspector")).toContainText(/counted substations/);
});
