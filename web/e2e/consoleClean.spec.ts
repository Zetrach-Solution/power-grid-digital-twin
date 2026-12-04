import { expect, test } from "./base";
import { collectProblems } from "./consoleProblems";

// Every route loads with no console error (React's key warning among them) and no failed request, in both languages.
for (const lang of ["en", "ja"])
  for (const route of ["/", "/map?layer=headroom", "/map", "/docs/method"])
    test(`${route} loads with no console error and no failed request: ${lang}`, async ({ page }) => {
      const problems = collectProblems(page);
      await page.goto(`${route}${route.includes("?") ? "&" : "?"}lang=${lang}`);
      // The top bar always carries the product mark; the page's name is in it only on the pages that are not the map.
      await expect(page.getByTestId("top-mark")).toBeVisible();
      await page.waitForTimeout(1500);
      expect(problems).toEqual([]);
    });
