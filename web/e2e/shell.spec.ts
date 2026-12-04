import { expect, test } from "./base";
import { goByRail, open, show } from "./helpers";
import { createFixtureData } from "../src/data/fixture";
import { longDate } from "../src/lib/time";

// Acceptance criteria for the shell and the first screen, on synthetic fixtures.

test("there is no internal-preview banner, and the status bar carries no screening statement", async ({ page }) => {
  await open(page);
  await expect(page.getByTestId("banner")).toHaveCount(0);
  // The screening caveat belongs to the headroom page's strip (docs/design/spec-one-fact-one-place.md, section 1); the status bar carries the claim and the Method link only. The inspector's own
  // key-figure block still shows it until the inspector slice removes the block.
  if ((await page.getByTestId("frame-status-bar").count()) > 0)
    await expect(page.getByTestId("frame-status-bar")).not.toContainText("screening value");
});

test("no duplicate ids", async ({ page }) => {
  await open(page);
  const dupes = await page.evaluate(() => {
    const seen = new Map<string, number>();
    document.querySelectorAll("[id]").forEach((e) => seen.set(e.id, (seen.get(e.id) ?? 0) + 1));
    return [...seen].filter(([, n]) => n > 1).map(([id]) => id);
  });
  expect(dupes).toEqual([]);
});

test("every visible control is at least 44 px on a phone and 24 px (WCAG 2.5.8) from a tablet up, in every region", async ({
  page,
}) => {
  await open(page);
  const small: string[] = [];
  for (const region of ["map", "time", "function", "display"] as const) {
    await show(page, region);
    small.push(
      ...(await page.evaluate(() => {
        const out: string[] = [];
        document.querySelectorAll<HTMLElement>("button, a[href], select, input").forEach((e) => {
          // A checkbox's hit area is its label.
          const hit = e instanceof HTMLInputElement && e.type === "checkbox" ? (e.closest("label") ?? e) : e;
          const r = hit.getBoundingClientRect();
          if (r.width === 0 || r.height === 0) return;
          // A control drawn smaller than 44 px declares a 44 px tap area (data-hit); it has to answer a tap 22 px above and below its centre.
          if (e.dataset.hit === "44") {
            const x = r.x + r.width / 2;
            // A control another region covers (the tablet's drawer over the map) is not one a person can tap.
            const top = document.elementFromPoint(x, r.y + r.height / 2);
            if (!top || !e.contains(top)) return;
            const answers = [-21.5, 21.5].every((d) => {
              const at = document.elementFromPoint(x, r.y + r.height / 2 + d);
              return at !== null && e.contains(at);
            });
            if (!answers) out.push(`${e.tagName} ${e.textContent?.trim()} has no 44 px tap area`);
            return;
          }
          // The frame sets touch targets at 44 px under 768 px; above, the Designer's denser 36 px controls stand and the floor is the WCAG 2.2 minimum of 24 px.
          // The phone's one search field is 36 px high with 16 px text (spec section 8); every other control keeps 44.
          const min = window.innerWidth < 768 ? (e.matches("input[type=search]") ? 35.5 : 43.5) : 23.5;
          if (r.height < min || r.width < min)
            out.push(
              `${e.tagName} ${e.getAttribute("aria-label") ?? e.textContent?.trim()} ${Math.round(r.width)}x${Math.round(r.height)}`,
            );
        });
        return out;
      })),
    );
  }
  expect([...new Set(small)]).toEqual([]);
});

test("the left navigation lists the entries that have content and the language is forwarded across them", async ({
  page,
}) => {
  await page.goto("/?lang=en");
  // Every entry's link, those a phone shows in the More sheet instead of the bar included.
  const links = page.getByTestId("rail").locator("a");
  await expect(links).toHaveCount(6);
  // On a phone Monitoring and Docs are rows of the More sheet (Designer, Zetrach-Solution/power-grid-dt-history#1542); each entry is followed where it is drawn.
  const paths = await links.evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")!.replace(/^rail-/, "")));
  for (const path of paths) {
    await goByRail(page, path);
    expect(new URL(page.url()).searchParams.get("lang")).toBe("en");
  }
  await page.getByTestId("lang-switch").click();
  expect(new URL(page.url()).searchParams.get("lang")).toBe("ja");
  await page.getByTestId("rail").getByRole("link").first().click();
  expect(new URL(page.url()).searchParams.get("lang")).toBe("ja");
});

test("the overview lists tasks, each leading to a module", async ({ page }) => {
  await page.goto("/?lang=en");
  const cards = page.getByTestId("task-card");
  await expect(cards).toHaveCount(4);
  // Each card leads to a module that is built (no card leads to the planned-module page); the first is the demo's subject, indicative headroom.
  const hrefs = await cards.evaluateAll((els) => els.map((e) => new URL((e as HTMLAnchorElement).href).pathname));
  expect(hrefs).toEqual(["/map", "/map", "/map", "/map"]);
  await cards.first().click();
  await expect(page).toHaveURL(/\/map\?layer=headroom&lang=en/);
  await expect(page.getByTestId("map-region")).toBeVisible();
  for (const href of new Set(hrefs)) {
    await page.goto(`${href}?lang=en`);
    await expect(page.getByTestId("stub")).toHaveCount(0);
  }
});

test("Japanese is the default", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("lang", "ja");
});

test("the map is reachable and steps between substations by keyboard", async ({ page }) => {
  await open(page);
  const before = await page.getByTestId("map-region").getAttribute("data-selected");
  await page.getByRole("application").focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("map-region")).not.toHaveAttribute("data-selected", before!);
});

test("the legend is one pill; it starts closed on every canvas and opens on a click", async ({ page }) => {
  await open(page);
  const body = page.getByTestId("legend-body");
  await expect(page.getByTestId("legend-toggle")).toBeVisible();
  await expect(body).toBeHidden();
  await page.getByTestId("legend-toggle").click();
  await expect(body).toBeVisible();
  await expect(page.getByTestId("legend-ends")).toBeVisible();
  await page.getByTestId("legend-toggle").click();
  await expect(body).toBeHidden();
});

test("a member build never shows the run label or the period in the top bar; an internal build names the release", async ({
  page,
}) => {
  await open(page, "/map?lang=en");
  const html = await page.content();
  // The run label names the estimate release; a member never gets it, whatever the build holds (for example an unreleased tag).
  expect(html).not.toMatch(/Estimate estimate-|FY2024, hourly|unreleased|estimate-fixture/);
  // The period is the time card's date, not the header's (docs/design/spec-one-fact-one-place.md, section 1); a member's top bar names no release or run.
  await expect(page.getByTestId("period")).toHaveCount(0);
  await expect(page.getByTestId("frame-top-bar")).not.toContainText(/Period|FY2024/);
  await expect(page.getByTestId("release")).toHaveCount(0);
  await expect(page.getByTestId("frame-top-bar")).not.toContainText(/release|estimate/i);
  await open(page, "/map?lang=en&audience=internal");
  await expect(page.getByTestId("release")).toHaveText("Estimate release: estimate-fixture");
});

test("the duration curve is one of the derived views with no switch beside it, drawn once, and the Data tab holds no analysis", async ({
  page,
}) => {
  await open(page);
  await show(page, "display");
  // The dock draws the derived views on a desktop of a normal height; below 1100 px the Profile does (Zetrach-Solution/power-grid-dt-history#1805, slice 2).
  await expect(page.getByTestId("analysis-duration-curve")).toBeVisible();
  await expect(page.getByTestId("analysis-duration-curve").getByTestId("analysis-title")).toContainText(
    "Duration curve",
  );
  await expect(page.getByTestId("analysis-duration-curve")).toHaveCount(1);
  // The typical day and the switch between the two are gone (Zetrach-Solution/power-grid-dt-history#1805).
  await expect(page.getByTestId("analysis-typical-day")).toHaveCount(0);
  await expect(page.getByTestId("drawn-controls")).toHaveCount(0);
  await expect(page.getByTestId("display-region").locator("[aria-pressed]")).toHaveCount(0);
  await expect(page.getByTestId("derived-views").locator("[aria-pressed]")).toHaveCount(0);
  await show(page, "function");
  await expect(page.getByTestId("function-region").getByTestId("analysis-duration-curve")).toHaveCount(0);
});

test("the overview cards carry a module cue, share one height per row, and the one-substation card opens the net-flow map", async ({
  page,
}) => {
  await page.goto("/?lang=en");
  const cards = page.getByTestId("task-card");
  await expect(cards).toHaveCount(4);
  // A glyph on every card, and no two cards of a row differ in height.
  for (let i = 0; i < 4; i++) await expect(cards.nth(i).locator("svg")).toHaveCount(1);
  const boxes = await cards.evaluateAll((els) => els.map((e) => e.getBoundingClientRect()));
  for (const r of boxes) expect(r.height).toBeCloseTo(boxes.find((b) => Math.abs(b.top - r.top) < 2)!.height, 0);
  // Card 2 (one substation) opens the net-flow map, where a click on a substation shows its year in the time dock.
  await cards.nth(2).click();
  await expect(page).toHaveURL(/\/map/);
  await expect(page.getByTestId("map-region")).toBeVisible();
});

test("the overview carries the orientation strip: what this is, and when the estimate was built", async ({ page }) => {
  await page.goto("/?lang=en");
  await expect(page.getByTestId("orientation")).toContainText("Hourly estimates of net flow, total demand and PV");
  const builtAt = (await createFixtureData("member").getBuild()).builtAt;
  // The date is written as the strip and the card write it (the long form), not as the ISO date.
  await expect(page.getByTestId("orientation-built")).toContainText(longDate(builtAt.slice(0, 10), "en"));
  await page.goto("/?lang=ja");
  await expect(page.getByTestId("orientation-built")).toBeVisible();
  expect(await page.getByTestId("orientation").innerText()).not.toMatch(/estimate-|run-/i);
});

test("the build date is never alone on a line: the dot, the label and the date wrap together", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?lang=en");
  await expect(page.getByTestId("orientation-built")).toBeVisible();
  const tops = await page
    .getByTestId("orientation-built")
    .evaluate((e) => [...e.getClientRects()].map((r) => Math.round(r.y)));
  expect(new Set(tops).size).toBe(1);
});
