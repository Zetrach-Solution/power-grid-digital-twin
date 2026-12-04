import { expect, test } from "./base";

// Navigation by task (docs/design/spec-navigation-by-task.md): the rail shows an entry only where its page has content, and an old route goes to where its content is now.

for (const lang of ["en", "ja"] as const)
  test(`the rail shows the entries that have content, in the buyer's order, and none opens an unfinished page: ${lang}`, async ({
    page,
  }) => {
    await page.goto(`/?lang=${lang}`);
    // Every entry's link, those a phone shows in the More sheet instead of the bar included (Designer, Zetrach-Solution/power-grid-dt-history#1542).
    const hrefs = await page
      .getByTestId("rail")
      .locator("a")
      .evaluateAll((els) =>
        els.map((e) => {
          const u = new URL((e as HTMLAnchorElement).href);
          return u.pathname + (u.searchParams.has("layer") ? `?layer=${u.searchParams.get("layer")}` : "");
        }),
      );
    expect(hrefs).toEqual(["/", "/map?layer=headroom", "/map?layer=net", "/data", "/monitoring", "/docs/about"]);
    for (const href of hrefs) {
      await page.goto(`${href}${href.includes("?") ? "&" : "?"}lang=${lang}`);
      await expect(page.getByTestId("stub")).toHaveCount(0);
      await expect(page.locator("body")).not.toContainText("[missing copy");
    }
  });

const MOVED: [string, RegExp][] = [
  ["/pv?lang=en", /^\/map\?.*layer=pv.*series=pv|^\/map\?.*series=pv.*layer=pv/],
  [
    "/headroom?lang=en&st=AREA_A%2FS01",
    /^\/map\?.*layer=headroom.*st=AREA_A%2FS01|^\/map\?.*st=AREA_A%2FS01.*layer=headroom/,
  ],
  ["/canvas/headroom?lang=en", /^\/map\?.*layer=headroom/],
  ["/canvas/map?lang=en", /^\/map\?.*layer=net/],
  // The net-flow map draws one variable at a time (Zetrach-Solution/power-grid-dt-history#1805), so the old balance page opens it on net flow.
  ["/balance?lang=en", /^\/map\?.*layer=net/],
  ["/register?lang=en", /^\/data\/stations\?lang=en$/],
  ["/about?lang=en", /^\/docs\/about\?lang=en$/],
  ["/validation?lang=en", /^\/docs\/method\?.*note=validation-pending/],
  ["/docs?lang=en", /^\/docs\/about\?lang=en$/],
  ["/docs/validation?lang=en", /^\/monitoring\/validation\?lang=en$/],
  ["/nowhere?lang=en", /^\/(\?.*)?$/],
];
for (const [from, to] of MOVED)
  test(`an old route goes to where its content is now, keeping the language: ${from}`, async ({ page }) => {
    await page.goto(from);
    await expect.poll(() => new URL(page.url()).pathname + new URL(page.url()).search).toMatch(to);
    await expect(page.getByTestId("stub")).toHaveCount(0);
    expect(new URL(page.url()).searchParams.get("lang")).toBe("en");
  });

test("the Overview's groups run on from the cards: Data, then About this site, each chip opens the tab that holds it", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?lang=en");
  const groups = page.getByTestId("overview-groups");
  await expect(groups).toBeVisible();
  // Under the four cards, in order; no sideways scroll; each chip is a 44 px target.
  const cards = (await page.getByTestId("task-card").last().boundingBox())!;
  const g = (await groups.boundingBox())!;
  expect(g.y).toBeGreaterThan(cards.y + cards.height - 1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  await expect(page.getByTestId("overview-group-data").locator("h3")).toHaveText("Data");
  await expect(page.getByTestId("overview-group-about").locator("h3")).toHaveText("About this site");
  for (const chip of await page.getByTestId("overview-chip").all())
    expect((await chip.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  // The chips: the register under Data; the Documentation tabs under About this site. The Validation account left Documentation for Monitoring, which has its own rail entry.
  await expect(page.getByTestId("overview-group-data").getByTestId("overview-chip")).toHaveText(["Register"]);
  await expect(page.getByTestId("overview-group-about").getByTestId("overview-chip")).toHaveText([
    "About",
    "Method",
    "Sources and terms",
  ]);
  for (const [group, label, url] of [
    ["data", "Register", /\/data\/stations\?lang=en/],
    ["about", "About", /\/docs\/about\?lang=en/],
    ["about", "Method", /\/docs\/method\?lang=en/],
    ["about", "Sources and terms", /\/docs\/sources\?lang=en/],
  ] as const) {
    await page.goto("/?lang=en");
    await page.getByTestId(`overview-group-${group}`).getByRole("link", { name: label }).click();
    await expect(page).toHaveURL(url);
  }
  // The old single register link is gone.
  await page.goto("/?lang=en");
  await expect(page.getByTestId("register-link")).toHaveCount(0);
});

test("a link that preselects a series opens the net-flow analysis with it chosen", async ({ page }) => {
  await page.goto("/pv?lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  // The strip marks the variable in view; the time dock draws the same one once a station is chosen.
  await expect(page.getByTestId("scope-cell-pv")).toHaveAttribute("aria-current", "true");
});

test("the Data tab is the current tab on /data", async ({ page }) => {
  await page.goto("/data?lang=en");
  const current = page.getByTestId("rail").locator('[aria-current="page"]');
  await expect(current).toHaveCount(1);
  await expect(current).toHaveText("Data");
});

test("the Overview shows its four cards two by two, each with its own icon", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/?lang=en");
  const cards = page.getByTestId("task-card");
  await expect(cards).toHaveCount(4);
  const boxes = await cards.evaluateAll((els) => els.map((e) => e.getBoundingClientRect()));
  expect(Math.abs(boxes[0]!.top - boxes[1]!.top)).toBeLessThan(2);
  expect(Math.abs(boxes[2]!.top - boxes[3]!.top)).toBeLessThan(2);
  expect(boxes[2]!.top).toBeGreaterThan(boxes[0]!.bottom - 1);
  expect(Math.abs(boxes[0]!.left - boxes[2]!.left)).toBeLessThan(2);
  const icons = await cards.evaluateAll((els) => els.map((e) => e.querySelector("svg")!.innerHTML));
  expect(new Set(icons).size).toBe(4);
});

test("the second Documentation row is quieter than the first: 36 px, smaller text", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/docs/method?lang=en");
  const tab = page.getByTestId("docs-tab-method");
  expect((await tab.boundingBox())!.height).toBe(36);
  const small = await tab.evaluate((e) => parseFloat(getComputedStyle(e).fontSize));
  const main = await page.getByTestId("page-title").evaluate((e) => parseFloat(getComputedStyle(e).fontSize));
  expect(small).toBeLessThan(main);
});

test("on a phone the second Documentation row is drawn 36 px high and still has a 44 px tap area", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/docs/method?lang=en");
  const tab = page.getByTestId("docs-tab-method");
  const b = (await tab.boundingBox())!;
  expect(b.height).toBe(36);
  // The tab answers a tap down to 44 px below its top edge (the tap area grows downward, so it never covers the main row), and not further.
  const x = b.x + b.width / 2;
  const hits = (y: number) =>
    page.evaluate(
      ([px, py]) => document.elementFromPoint(px!, py!)?.closest('[data-testid="docs-tab-method"]') !== null,
      [x, y],
    );
  expect(await hits(b.y + 43)).toBe(true);
  expect(await hits(b.y + 46)).toBe(false);
});
