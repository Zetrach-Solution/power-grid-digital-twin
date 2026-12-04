import { expect, test } from "./base";
import { SERVED_COPY } from "../src/data/strings.served";

// The About tab (the PM's member rows in shell.md): the first Documentation tab and the landing one, in the order of the rows, with no sentence that points at a page that is not there.

for (const lang of ["en", "ja"] as const)
  test(`Documentation opens on About, with the member rows in order and none of the data team's: ${lang}`, async ({
    page,
  }) => {
    const rows = SERVED_COPY["shell"]![lang]!;
    await page.goto(`/docs?lang=${lang}`);
    await expect(page).toHaveURL(new RegExp(`/docs/about[?]lang=${lang}`));
    // The tab row: About, Method, then Sources and terms (all served by the fixture). The Validation account is Monitoring's view now.
    await expect(page.getByTestId("docs-tabs").getByRole("tab")).toHaveText([
      rows["Shell, navigation, about"]!,
      SERVED_COPY["workbench"]![lang]!["Documentation, tab, method"]!,
      SERVED_COPY["workbench"]![lang]!["Documentation, tab, sources and terms"]!,
    ]);
    await expect(page.getByTestId("docs-tab-about")).toHaveAttribute("aria-selected", "true");
    const about = page.getByTestId("about-page");
    await expect(about).toContainText(rows["About, heading"]!);
    await expect(about).toContainText(rows["About, what this is, text, member"]!);
    await expect(about).toContainText(rows["About, basemap and borders, heading"]!);
    for (const k of ["language", "open", "time", "register"])
      await expect(about).toContainText(rows[`About, how to use, ${k}`]!);
    // The method paragraph is drawn where the Validation tab is, the sources paragraph where the Sources and terms tab is: each points only at a tab that exists.
    await expect(about).toContainText(rows["About, method, intro"]!);
    await expect(about).toContainText(rows["About, sources, intro"]!);
    // Not the data team's console, nor the glossary, nor the internal wording.
    await expect(about).not.toContainText(rows["About, data console, heading"]!);
    await expect(about).not.toContainText(rows["About, glossary, heading"]!);
    await expect(about).not.toContainText(rows["About, what this is, text"]!);
    await expect(page.locator("body")).not.toContainText("[missing copy");
  });

test("on a phone the Documentation tab row holds its tabs in one row without scrolling, in Japanese", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "phone", "the 390 px width is the phone's");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/docs/about?lang=ja");
  const row = page.getByTestId("docs-tabs");
  expect(await row.evaluate((e) => e.scrollWidth <= e.clientWidth + 1)).toBe(true);
  for (const tab of await row.getByRole("tab").all()) expect((await tab.boundingBox())!.height).toBe(36);
});
