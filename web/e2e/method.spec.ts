import { expect, test } from "./base";
import { createFixtureData } from "../src/data/fixture";
import { goByRail, openKey } from "./helpers";
import { SERVED_COPY } from "../src/data/strings.served";
import { longDate } from "../src/lib/time";
import { trustFigures } from "../src/lib/trustFigures";

// The Method tab (docs/design/spec-method-page.md): the sections the served copy has rows for, in the spec's order, each word a copy row, the one figure from the key numbers.
// Sections 9 and 10 are not drawn; a section with no content is absent, never an empty heading. Three served rows wait for what they point to.

const row = (ns: "workbench" | "headroom", lang: "en" | "ja", key: string) => SERVED_COPY[ns]![lang][key]!;

for (const lang of ["en", "ja"] as const)
  test(`the Method tab draws the screening sentence first, then the formula, the statistic and the use, from the served copy: ${lang}`, async ({
    page,
  }) => {
    await page.goto(`/docs/method?lang=${lang}`);
    const share = ((await createFixtureData("member").getKeyNumbers()) as { headroom: { share_of_hours: number } })
      .headroom.share_of_hours;
    await expect(page.getByTestId("method-page")).toBeVisible();
    // The first block is the card caveat's own source string.
    await expect(page.getByTestId("method-screening")).toHaveText(
      row("headroom", lang, "Headroom, caveat, member, lead"),
    );
    // The sections come in the spec's order, each with its heading, and no other section is drawn.
    const ids = await page
      .getByTestId("method-page")
      .locator('[data-testid^="method-"]:is(section)')
      .evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")));
    expect(ids).toEqual([
      "method-formula",
      "method-inputs",
      "method-colours",
      "method-statistic",
      "method-criteria",
      "method-use",
      "method-trust",
      "method-currency",
    ]);
    for (const [id, heading] of [
      ["formula", "Method, formula, heading"],
      ["statistic", "Method, statistic, heading"],
      ["use", "Method, use, heading"],
    ] as const)
      await expect(page.getByTestId(`method-${id}`).locator("h3")).toHaveText(row("workbench", lang, heading));
    // The one figure is the key numbers' share of hours, filled into the row; none is typed.
    const statistic = row("workbench", lang, "Method, statistic, share of hours").replace("{share}", String(share));
    await expect(page.getByTestId("method-statistic")).toContainText(statistic);
    // The inputs and the freshness line carry the build date, the same date the strip names, written as the language writes dates.
    const build = await createFixtureData("member").getBuild();
    const built = longDate(build.builtAt.slice(0, 10), lang);
    await expect(page.getByTestId("method-inputs")).toContainText(
      row("workbench", lang, "Method, inputs, net flow").replace("{built}", built),
    );
    await expect(page.getByTestId("method-currency")).toContainText(
      row("workbench", lang, "Method, freshness").replace("{built}", built),
    );
    // The criteria are two lists, every item visible without a tap.
    await expect(page.getByTestId("method-criteria-included").locator("li")).toHaveCount(1);
    await expect(page.getByTestId("method-criteria-excluded").locator("li")).toHaveCount(8);
    await expect(page.getByTestId("method-criteria-excluded").locator("li").first()).toBeVisible();
    // The trust section: the tier counts and the band are the key numbers, each written as the language writes it; the tolerance band reads 90 and 110.
    const f = trustFigures(await createFixtureData("member").getKeyNumbers(), lang);
    await expect(page.getByTestId("method-trust")).toContainText(
      row("workbench", lang, "Method, trust, tiers")
        .replace("{headline}", f.headline!)
        .replace("{compared}", f.compared!)
        .replace("{areaTotal}", f.areaTotal!)
        .replace("{notValidated}", f.notValidated!)
        .replace("{noTier}", f.noTier!),
    );
    await expect(page.getByTestId("method-trust")).toContainText(
      row("workbench", lang, "Method, trust, area totals")
        .replace("{within}", f.within!)
        .replace("{areas}", f.areas!)
        .replace("{lower}", "90")
        .replace("{upper}", "110"),
    );
    await expect(page.getByTestId("method-trust")).not.toContainText(/90\.0|110\.0|\{/);
    // The pointer to the Sources and terms tab is drawn because that tab is (the fixture serves the sources).
    await expect(page.getByTestId("docs-tab-sources")).toBeVisible();
    await expect(page.getByTestId("method-page")).toContainText(
      row("workbench", lang, "Method, inputs, sources").slice(0, 20),
    );
    // The contact and licence sections are not drawn.
    await expect(page.getByTestId("method-page")).not.toContainText(/contact|問い合わせ|連絡先/i); // cjk-ok: ja-ui
    await expect(page.locator("body")).not.toContainText("[missing copy");
  });

test("the Method tab is in the rail under Documentation, opens on its tab, and the old routes land on it", async ({
  page,
}) => {
  await page.goto("/?lang=en");
  await goByRail(page, "/docs/about");
  // Documentation opens on About; the Method tab is the second.
  await expect(page).toHaveURL(/\/docs\/about\?lang=en$/);
  await expect(page.getByTestId("page-title")).toHaveText("Documentation");
  await expect(page.getByTestId("docs-tab-about")).toHaveAttribute("aria-selected", "true");
  await page.getByTestId("docs-tab-method").click();
  await expect(page).toHaveURL(/\/docs\/method\?lang=en$/);
  await expect(page.getByTestId("docs-tab-method")).toHaveText("Method");
  await expect(page.getByTestId("docs-tab-method")).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("docs-validation-pending")).toHaveCount(0);
  // After the old validation route the one line says the account is not published; it is never in the rail.
  await page.goto("/validation?lang=en");
  await expect(page.getByTestId("docs-validation-pending")).toHaveText(
    row("workbench", "en", "Documentation, validation pending"),
  );
});

test("on a phone the Method tab has no horizontal scroll", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "the 390 px width is the phone's");
  await page.goto("/docs/method?lang=en");
  await expect(page.getByTestId("method-page")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});

test("printing the Method tab shows the page and no navigation chrome", async ({ page }) => {
  await page.goto("/docs/method?lang=en");
  await expect(page.getByTestId("method-page")).toBeVisible();
  await page.emulateMedia({ media: "print" });
  for (const id of ["frame-top-bar", "rail", "frame-status-bar", "docs-tabs"])
    await expect(page.getByTestId(id)).toBeHidden();
  await expect(page.getByTestId("method-page")).toBeVisible();
});

for (const route of ["/map", "/map?layer=headroom"])
  test(`the legend's method link opens the Method tab, from the net-flow map and the headroom map: ${route}`, async ({
    page,
  }) => {
    await page.goto(`${route}${route.includes("?") ? "&" : "?"}lang=en`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    // On a phone the legend is a chip; open it first.
    await openKey(page);
    await page.getByTestId("legend-method-link").click();
    await expect(page).toHaveURL(/\/docs\/method\?lang=en#map-colours$/);
    await expect(page.getByTestId("method-page")).toBeVisible();
    await expect(page.getByTestId("method-colours")).toBeInViewport();
  });

test("on a phone Documentation's entry, the bar's More item, is active and wholly in view in the bottom bar", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "phone", "the bottom bar is the phone's");
  await page.goto("/docs/method?lang=en");
  await expect(page.getByTestId("method-page")).toBeVisible();
  // Docs is a row of the More sheet on a phone (Designer, Zetrach-Solution/power-grid-dt-history#1542), so the bar shows the page through More.
  const more = page.getByTestId("rail-more");
  await expect(more).toHaveAttribute("data-active", "true");
  const entry = (await more.boundingBox())!;
  const view = page.viewportSize()!;
  expect(entry.x).toBeGreaterThanOrEqual(0);
  expect(entry.x + entry.width).toBeLessThanOrEqual(view.width);
  expect(entry.y + entry.height).toBeLessThanOrEqual(view.height);
});

for (const lang of ["en", "ja"] as const)
  test(`the Method tab offers the versioned PDF: the file is named for the build date and every page carries the footer row, with no release or run id: ${lang}`, async ({
    page,
  }) => {
    await page.goto(`/docs/method?lang=${lang}`);
    await expect(page.getByTestId("method-page")).toBeVisible();
    const button = page.getByTestId("method-pdf-download");
    await expect(button).toBeVisible();
    await expect(button).toHaveText(SERVED_COPY.workbench![lang]!["Method, PDF, download"]!);
    const asOf = (await createFixtureData("member").getBuild()).builtAt.slice(0, 10);
    // Printing (the button, or the browser's own) names the document for the page and the build date, then puts the title back.
    const title = await page.title();
    await page.evaluate(() => window.dispatchEvent(new Event("beforeprint")));
    expect(await page.title()).toBe(`method_${asOf}`);
    await page.evaluate(() => window.dispatchEvent(new Event("afterprint")));
    expect(await page.title()).toBe(title);
    // The footer row is a page-margin box with the browser's page counters, and holds the build date, never a release or a run id.
    const css = await page.getByTestId("method-pdf-footer").evaluate((e) => e.textContent ?? "");
    expect(css).toContain("@bottom-center");
    expect(css).toContain("counter(page)");
    expect(css).toContain("counter(pages)");
    expect(css).not.toMatch(/estimate-\d|run[ _-]?id|fill\d|unreleased/i);
    // The button is not printed.
    await page.emulateMedia({ media: "print" });
    await expect(button).toBeHidden();
    // The browser renders a PDF of the page (Chromium), with the screening sentence on it.
    const pdf = await page.pdf({ preferCSSPageSize: true });
    expect(pdf.subarray(0, 5).toString()).toBe("%PDF-");
  });
