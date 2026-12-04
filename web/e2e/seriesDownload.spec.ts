import { readFileSync } from "node:fs";
import { expect, test, type Page } from "./base";
import { SERVED_COPY } from "../src/data/strings.served";
import { pickArea, projectStable, show } from "./helpers";

// The series download (GET /v1/export/series): the button on the station card and in the area view, and a line for each state. Every word is a served row of workbench-controls.
// A development build plays the route's refusals with ?seriesExport= (503, 413, 403, 500, 500-once).

const row = (lang: "en" | "ja", key: string) => SERVED_COPY["workbench-controls"]![lang][key]!;
const [CR, LF] = [String.fromCharCode(13), String.fromCharCode(10)];

const selectStation = async (page: Page, query = "") => {
  await page.goto(`/map?layer=headroom&lang=en${query}`);
  await expect(page.getByTestId("map-region")).toBeVisible();
  const px = await projectStable(page, [135.3, 34]);
  await page.mouse.click(px[0], px[1]);
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "AREA_A/S02");
  await show(page, "display");
};

for (const lang of ["en", "ja"] as const)
  test(`the station card offers the hourly series, and the file is the data side's, saved as it is: ${lang}`, async ({
    page,
  }) => {
    await page.goto(`/map?layer=headroom&lang=${lang}`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    const px = await projectStable(page, [135.3, 34]);
    await page.mouse.click(px[0], px[1]);
    await show(page, "display");
    const button = page.getByTestId("series-download-station").getByTestId("series-download");
    await expect(button).toHaveText(row(lang, "Series download, button, substation"));
    await expect(page.getByTestId("series-download-hint")).toHaveText(row(lang, "Series download, hint"));
    const [download] = await Promise.all([page.waitForEvent("download"), button.click()]);
    // The name carries the scope and the build date, and never a run id or a version.
    expect(download.suggestedFilename()).toMatch(/^series_AREA_A_S02_\d{4}-\d{2}-\d{2}\.csv$/);
    const csv = readFileSync((await download.path())!, "utf-8");
    expect(csv.charCodeAt(0)).toBe(0xfeff);
    expect(csv.trim().split(CR + LF).length).toBe(1 + 8760);
  });

test("the area view offers the area's series when one area is chosen, and not before", async ({ page }) => {
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await show(page, "function");
  await expect(page.getByTestId("series-download-area")).toHaveCount(0);
  await pickArea(page, "AREA_A");
  // On a tablet choosing an area closes the drawer; it is opened again to read what the area offers.
  await show(page, "function");
  await expect(page.getByTestId("series-download-area").getByTestId("series-download")).toHaveText(
    row("en", "Series download, button, area"),
  );
  await page.getByTestId("area-AREA_B").click();
  await show(page, "function");
  await expect(page.getByTestId("series-download-area")).toHaveCount(0);
});

for (const [mode, key] of [
  ["503", "Series download, not available"],
  ["403", "Series download, not available"],
  ["500", "Series download, failed"],
] as const)
  test(`a ${mode} gives a line in the page's words, no file and no station named`, async ({ page }) => {
    await selectStation(page, `&seriesExport=${mode}`);
    await page.getByTestId("series-download").click();
    await expect(page.getByTestId("series-download-state")).toContainText(row("en", key));
    await expect(page.getByTestId("series-download-state")).not.toContainText("S02");
    await expect(page.getByTestId("series-download")).toBeEnabled();
  });

test("a 413 says the route's own limit", async ({ page }) => {
  await selectStation(page, "&seriesExport=413");
  await page.getByTestId("series-download").click();
  await expect(page.getByTestId("series-download-state")).toContainText(
    row("en", "Series download, too large").replace("{limit}", "40"),
  );
});

test("a failure offers one retry, and the retry makes the file", async ({ page }) => {
  await selectStation(page, "&seriesExport=500-once");
  await page.getByTestId("series-download").click();
  await expect(page.getByTestId("series-download-retry")).toHaveText(row("en", "Series download, retry"));
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByTestId("series-download-retry").click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/^series_/);
  await expect(page.getByTestId("series-download-retry")).toHaveCount(0);
});

test("the action is off while the file is prepared, with the preparing line, and works again after", async ({
  page,
}) => {
  await selectStation(page, "&seriesExport=slow");
  const button = page.getByTestId("series-download");
  const download = page.waitForEvent("download");
  await button.click();
  await expect(button).toBeDisabled();
  await expect(page.getByTestId("series-download-state")).toHaveText(row("en", "Series download, preparing"));
  await (await download).path();
  await expect(button).toBeEnabled();
  await expect(page.getByTestId("series-download-state")).toHaveText("");
});

test("a station with no series of its own gets no download button", async ({ page }) => {
  await page.goto("/map?layer=headroom&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const px = await projectStable(page, [135.9, 34.3]);
  await page.mouse.click(px[0], px[1]);
  await expect(page.getByTestId("map-region")).toHaveAttribute("data-selected", "AREA_A/S08");
  await show(page, "display");
  await expect(page.getByTestId("series-download-station")).toHaveCount(0);
});
