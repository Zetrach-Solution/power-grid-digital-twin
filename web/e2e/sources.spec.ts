import { expect, test } from "./base";
import { SERVED_COPY } from "../src/data/strings.served";

// The Sources and terms tab of Documentation (docs/product/copy/register-sources.md): the rows the route serves, in the page's language, links only where an address exists.

for (const lang of ["en", "ja"] as const)
  test(`the Sources and terms tab lists every source the route serves, in the page's language: ${lang}`, async ({
    page,
  }, info) => {
    await page.goto(`/docs/method?lang=${lang}`);
    await page.getByTestId("docs-tab-sources").click();
    await expect(page).toHaveURL(new RegExp(`/docs/sources[?]lang=${lang}`));
    await expect(page.getByTestId("docs-tab-sources")).toHaveAttribute("aria-selected", "true");
    await expect(page.getByTestId("docs-tab-method")).toHaveAttribute("aria-selected", "false");
    const rows = page.getByTestId("sources-row");
    // The fixture serves three rows; the table and the cards each draw them, one set visible at a time.
    await expect(rows.filter({ visible: true })).toHaveCount(3);
    await expect(page.getByTestId("sources-scope")).toBeVisible();
    await expect(page.getByTestId("sources-terms-note")).toBeVisible();
    const first = rows.filter({ visible: true }).first();
    await expect(first).toContainText(lang === "en" ? "Utility A" : "事業者A"); // cjk-ok: ja-ui
    // A source with two addresses links both, to a new tab, without handing the opener over.
    const links = first.getByRole("link");
    await expect(links).toHaveCount(2);
    await expect(links.first()).toHaveAttribute("target", "_blank");
    await expect(links.first()).toHaveAttribute("rel", /noopener/);
    // A source that is not public names itself and its own words, and carries no link.
    const third = rows.filter({ visible: true }).nth(2);
    await expect(third.getByRole("link")).toHaveCount(0);
    await expect(third).toContainText(lang === "en" ? "Not public" : "公開されていません"); // cjk-ok: ja-ui
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
    if (info.project.name === "phone") await expect(page.getByTestId("sources-cards")).toBeVisible();
    else await expect(page.getByTestId("sources-table")).toBeVisible();
  });

test("a caller the route gives no rows sees no Sources tab, no Overview chip and no pointer to it", async ({
  page,
}) => {
  // The tab is drawn where the route answers with rows; here it answers with none (the development build plays that caller).
  await page.goto("/docs/method?lang=en&registerSources=none");
  await expect(page.getByTestId("method-page")).toBeVisible();
  await expect(page.getByTestId("docs-tabs")).toBeVisible();
  await expect(page.getByTestId("docs-tab-sources")).toHaveCount(0);
  await expect(page.getByTestId("method-page")).not.toContainText(
    SERVED_COPY["workbench"]!["en"]!["Method, inputs, sources"]!.slice(0, 20),
  );
  // The Overview has no chip for it, and About draws no sources paragraph.
  await page.goto("/?lang=en&registerSources=none");
  await expect(page.getByTestId("overview-group-about")).toBeVisible();
  await expect(page.getByTestId("overview-group-about").getByTestId("overview-chip")).not.toContainText([
    "Sources and terms",
  ]);
  await expect(page.getByTestId("overview-group-about").getByRole("link", { name: "Sources and terms" })).toHaveCount(
    0,
  );
  await page.goto("/docs/about?lang=en&registerSources=none");
  await expect(page.getByTestId("about-page")).not.toContainText(
    SERVED_COPY["shell"]!["en"]!["About, sources, intro"]!,
  );
  // Played with rows (no flag) the same pages do draw all three.
  await page.goto("/docs/method?lang=en");
  await expect(page.getByTestId("docs-tab-sources")).toBeVisible();
  await expect(page.getByTestId("method-page")).toContainText(
    SERVED_COPY["workbench"]!["en"]!["Method, inputs, sources"]!.slice(0, 20),
  );
});
