import { expect, test } from "./base";
import { open, show } from "./helpers";

// The headroom map's own file (GET /v1/headroom/export): a refused or failed click says so on the page instead of failing silently. The words are the PM's existing rows.
const FAILED = "The file could not be made.";

for (const [flag, words] of [
  ["403", FAILED],
  ["503", FAILED],
  ["500", FAILED],
] as const)
  test(`a ${flag} on the map's file is said on the page`, async ({ page }) => {
    await open(page, `/map?layer=headroom&lang=en&headroomExport=${flag}`);
    await show(page, "function");
    await expect(page.getByTestId("export-state")).toHaveText("");
    await page.getByTestId("export").click();
    await expect(page.getByTestId("export-state")).toContainText(words);
  });

test("a served file saves and leaves no line", async ({ page }) => {
  await open(page, "/map?layer=headroom&lang=en");
  await show(page, "function");
  const saved = page.waitForEvent("download");
  await page.getByTestId("export").click();
  expect((await saved).suggestedFilename()).toMatch(/^headroom-.*\.csv$/);
  await expect(page.getByTestId("export-state")).toHaveText("");
});

test("a refusal offers no retry; a failure offers one", async ({ page }) => {
  await open(page, "/map?layer=headroom&lang=en&headroomExport=403");
  await show(page, "function");
  await page.getByTestId("export").click();
  await expect(page.getByTestId("export-state")).toHaveText(FAILED);
  await expect(page.getByTestId("export-retry")).toHaveCount(0);
  await open(page, "/map?layer=headroom&lang=en&headroomExport=500");
  await show(page, "function");
  await page.getByTestId("export").click();
  await expect(page.getByTestId("export-retry")).toBeVisible();
});
